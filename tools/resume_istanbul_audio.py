#!/usr/bin/env python3
"""Resume Turkey-only Atlas Edge speech with validation and conservative pacing.

Seed paths must be unpacked inner overlay ZIPs from trusted Atlas workflow
artifacts. A successful partial batch is normal (exit 0). A service stop
is exit 1 and still writes a verified partial overlay for artifact upload.
No rotation, custom headers, concurrent synthesis or automatic retry on 1006.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path
import sys
import time
import zipfile

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
VOICE = "ru-RU-SvetlanaNeural"
EXPECTED = 118
TEXT_LENGTH = 129086
MIN_INTERVAL = 60
TIMEOUT_SECONDS = 180
COOLDOWN_SECONDS = 180
PILOT_ID = "IST-HAGIA-SOPHIA-01--main"
PILOT_TEXT_SHA = "c7120ed4fc33985f87a1c7c18500590796b1c6122f4899e8b56b5a090e9d6477"
PILOT_MP3_SHA = "4172e4666e40d70913781459139edc7482270bee3cd0ce2cd45e42d880fc4415"
PILOT_BYTES = 352224
PILOT_RUN_ID = 52163594003
PILOT_COMMIT = "22f26c670f3398fa82044aec628b361b48d9f64e"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def strict_int(n):
    return isinstance(n, int) and not isinstance(n, bool)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_json(raw: bytes):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, value):
    atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


class Resume:
    def __init__(self, source_root: Path, artifact_dir: Path | None):
        self.root = source_root.resolve()
        sys.path.insert(0, str(self.root))
        import generate_all as generator

        require(generator.ROOT.resolve() == self.root, "Source module came from another checkout")
        self.generator = generator
        self.tree = generator.ContentTree()
        self.tracks = [t for t in self.tree.audio_tracks() if t.package_id.startswith("turkey-")]
        require(len(self.tracks) == EXPECTED, f"Expected {EXPECTED} Turkey tracks")
        require({t.voice for t in self.tracks} == {VOICE}, "Voice mismatch")
        require(sum(len(t.text) for t in self.tracks) == TEXT_LENGTH, "Source text length changed")
        self.by_id = {t.id: t for t in self.tracks}
        require(len(self.by_id) == EXPECTED, "Duplicate track ID")
        outputs = [t.output.resolve() for t in self.tracks]
        require(len(set(outputs)) == EXPECTED, "Duplicate output path")
        require(
            all(self.root in p.parents and "/countries/turkey/" in
                p.relative_to(self.root).as_posix() and "/audio/" in
                p.relative_to(self.root).as_posix() for p in outputs),
            "Unsafe or non-Turkey audio path",
        )
        self.out = artifact_dir.resolve() if artifact_dir else self.root / "tts-artifacts"
        self.out.mkdir(parents=True, exist_ok=True)
        self.revision = self.tree.catalog["content_revision"]
        self.generated = []
        self.seeded = []
        self.errors = {}
        self.stop_reason = None
        self.started = time.time()
        self.timing_path = self.out / "request-timing.json"
        self.last_finished = None
        if self.timing_path.is_file():
            saved = parse_json(self.timing_path.read_bytes()).get("last_request_finished_epoch")
            require(isinstance(saved, (int, float)) and not isinstance(saved, bool)
                    and math.isfinite(saved) and saved <= time.time()+5,
                    "Invalid persisted request timing")
            self.last_finished = float(saved)

    def path_for(self, track):
        return track.output.relative_to(self.root).as_posix()

    def hash_path(self, track):
        return self.generator.sidecar(track)

    def valid(self, track):
        try:
            duration = self.generator.verify_mp3(track.output)
            require(self.hash_path(track).read_text(encoding="ascii").strip() == track.text_sha256,
                    "Text SHA-256 mismatch")
            return duration
        except (Exception, OSError):
            return None

    def install(self, track, data: bytes, declared_duration: float | None = None):
        """Verify audio in an adjacent temp file before replacing the real file."""
        track.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = track.output.with_suffix(".seed-part.mp3")
        require(not tmp.exists(), f"Unexpected seed temp file: {tmp}")
        try:
            tmp.write_bytes(data)
            duration = self.generator.verify_mp3(tmp)
            if declared_duration is not None:
                require(abs(duration - declared_duration) <= 0.11,
                        f"MP3 duration mismatch: {track.id}")
            if self.valid(track) is not None:
                print(f"  Seed already present: {track.id}", flush=True)
                return
            tmp.replace(track.output)
            atomic_write(self.hash_path(track), (track.text_sha256 + "\n").encode("ascii"))
            self.seeded.append(track.id)
            print(f"  Imported {track.id}: {duration}s", flush=True)
        finally:
            tmp.unlink(missing_ok=True)

    def seed_overlay(self, path: Path):
        print(f"Validating seed overlay {path}", flush=True)
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            require(len(names) == len(set(names)), "Duplicate ZIP entries")
            require(len(names) <= (EXPECTED * 2 + 1), "Too many ZIP entries")
            require("atlas-audio-overlay.json" in names, "Missing audio manifest")
            require(archive.getinfo("atlas-audio-overlay.json").file_size < 4_000_000,
                    "Oversized manifest")
            m = parse_json(archive.read("atlas-audio-overlay.json"))
            require(isinstance(m, dict), "Manifest must be an object")
            require(m.get("format") == "atlas-audio-overlay-v1", "Unsupported overlay format")
            require(m.get("voice") == VOICE, "Seed voice mismatch")
            require(m.get("content_revision") in (self.revision, "evergreen-atlas-2026-12-27-turkey-v2-qa"),
                    "Unknown source revision; verify seed manually")
            require(strict_int(m.get("expected_count")) and m["expected_count"] == EXPECTED,
                    "Invalid expected_count")
            records = m.get("tracks")
            require(isinstance(records, list) and 0 < len(records) <= EXPECTED, "Invalid seed tracks")
            require(strict_int(m.get("ready_count")) and m["ready_count"] == len(records),
                    "Inconsistent ready_count")
            require(m.get("complete") is (len(records) == EXPECTED), "Inconsistent complete flag")
            expected_names = {"atlas-audio-overlay.json"}
            payloads = []
            seen = set()
            for record in records:
                require(isinstance(record, dict), "Invalid track record")
                identifier = record.get("id")
                require(isinstance(identifier, str) and identifier in self.by_id and identifier not in seen,
                        f"Unknown or duplicate track ID: {identifier!r}")
                seen.add(identifier)
                t = self.by_id[identifier]
                mp3_path = self.path_for(t)
                side_path = self.hash_path(t).relative_to(self.root).as_posix()
                require(record.get("path") == mp3_path, f"Seed path mismatch: {identifier}")
                require(record.get("text_sha256") == t.text_sha256, f"Seed text hash mismatch: {identifier}")
                require(record.get("voice") == t.voice, f"Seed voice mismatch: {identifier}")
                size = record.get("bytes")
                duration = record.get("duration_sec")
                require(strict_int(size) and 2500 <= size <= 12_000_000,
                        f"Invalid declared audio size: {identifier}")
                require(isinstance(duration, (float, int)) and not isinstance(duration, bool)
                        and math.isfinite(duration) and 8 <= duration <= 900,
                        f"Invalid declared duration: {identifier}")
                require(mp3_path in names and side_path in names, f"Missing seed members: {identifier}")
                expected_names.update((mp3_path, side_path))
                require(archive.getinfo(side_path).file_size <= 256, f"Oversized text hash: {identifier}")
                require(archive.read(side_path).decode("ascii").strip() == t.text_sha256,
                        f"Seed sidecar mismatch: {identifier}")
                require(archive.getinfo(mp3_path).file_size == size, f"Seed ZIP size mismatch: {identifier}")
                data = archive.read(mp3_path)
                require(len(data) == size and sha256(data) == record.get("audio_sha256"),
                        f"Seed audio SHA-256 mismatch: {identifier}")
                payloads.append((t, data, float(duration)))
            missing = m.get("missing")
            require(isinstance(missing, list) and len(missing) == EXPECTED-len(records), "Invalid missing list")
            missing_ids = [x.get("id") for x in missing if isinstance(x, dict)]
            require(len(missing_ids) == len(missing) and len(set(missing_ids)) == len(missing) and
                    set(missing_ids) == set(self.by_id)-seen, "Seed missing IDs disagree with requested tracks")
            require(expected_names == set(names), "Unmanifested or unsafe ZIP entry")
            require(archive.testzip() is None, "Corrupt seed ZIP")
            # All records and member names checked before importing any payload.
            for track, data, duration in payloads:
                self.install(track, data, duration)

    def seed_pilot(self, path: Path):
        t = self.by_id[PILOT_ID]
        require(t.text_sha256 == PILOT_TEXT_SHA and t.voice == VOICE, "Pilot source/voice changed")
        data = path.read_bytes()
        require(len(data) == PILOT_BYTES and sha256(data) == PILOT_MP3_SHA, "Pilot MP3 does not match pin")
        print(f"Verified pilot from run {PILOT_RUN_ID} (commit {PILOT_COMMIT})", flush=True)
        self.install(t, data, 58.704)

    def scan(self):
        ready, missing = [], []
        for t in self.tracks:
            duration = self.valid(t)
            if duration is None:
                missing.append({"id": t.id, "error": self.errors.get(t.id, "Not generated or verified")})
            else:
                ready.append((t, duration))
        return ready, missing

    def checkpoint(self):
        ready, _ = self.scan()
        report = {
            "ready_count": len(ready),
            "expected_count": EXPECTED,
            "seeded": self.seeded,
            "generated": self.generated,
            "stop_reason": self.stop_reason,
            "complete": len(ready) == EXPECTED,
            "next_batch_allowed": self.stop_reason is None and len(ready) < EXPECTED,
            "elapsed_seconds": round(time.time()-self.started, 1),
        }
        write_json(self.out / "session.json", report)
        print(f"Verified {len(ready)}/{EXPECTED}; new this batch {len(self.generated)}",
              flush=True)
        return report

    def pack(self):
        ready, missing = self.scan()
        complete = not missing
        name = ("egypt-atlas-turkey-audio-118.zip" if complete else
                f"egypt-atlas-turkey-audio-PARTIAL-{len(ready)}-of-118.zip")
        target = self.out / name
        temp = target.with_suffix(".zip.part")
        manifest = {
            "format": "atlas-audio-overlay-v1",
            "voice": VOICE,
            "content_revision": self.revision,
            "expected_count": EXPECTED,
            "ready_count": len(ready),
            "complete": complete,
            "tracks": [],
            "missing": missing,
        }
        try:
            with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
                for t, duration in ready:
                    path = self.path_for(t)
                    side = self.hash_path(t).relative_to(self.root).as_posix()
                    data = t.output.read_bytes()
                    archive.writestr(path, data)
                    archive.write(self.hash_path(t), side)
                    manifest["tracks"].append({
                        "id": t.id,
                        "path": path,
                        "text_sha256": t.text_sha256,
                        "voice": t.voice,
                        "duration_sec": duration,
                        "bytes": len(data),
                        "audio_sha256": sha256(data),
                    })
                archive.writestr("atlas-audio-overlay.json",
                                  json.dumps(manifest, ensure_ascii=False, indent=2))
            with zipfile.ZipFile(temp) as archive:
                require(archive.testzip() is None, "Corrupt output ZIP")
                require(len(archive.namelist()) == len(ready)*2+1, "Wrong output member count")
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
        # Keep only latest overlay (local audio remains checkpointed in content paths).
        for other in self.out.glob("egypt-atlas-turkey-audio-*.zip"):
            if other != target:
                other.unlink()
        write_json(self.out / "summary.json", manifest)
        self.checkpoint()
        print(f"Created {target} ({target.stat().st_size / 1024**2:.1f} MB)", flush=True)

    @staticmethod
    def classify(error: Exception) -> str:
        message = f"{type(error).__name__}: {error}".casefold()
        try:
            code = getattr(error, "status", None) or getattr(error, "code", None)
        except Exception:
            code = None
        stop_markers = ("1006", "429", "403", "401", "noaudioreceived",
                        "no audio was received", "throttl", "rate limit", "too many requests",
                        "forbidden", "unauthorized", "connectionclosedbeforeaudio")
        if code in (401, 403, 429, 1006) or any(x in message for x in stop_markers):
            return "service-stop"
        if isinstance(error, TimeoutError) or any(x in message for x in
                ("timed out", "timeout", "connection reset", "connection refused",
                 "connection aborted", "server disconnected", "temporarily unavailable")):
            return "temporary-transport"
        return "other"

    async def wait_interval(self, interval: int):
        if self.last_finished is not None:
            wait = interval - (time.time() - self.last_finished)
            if wait > 0:
                print(f"  Respecting request interval: {wait:.1f}s", flush=True)
                await asyncio.sleep(wait)

    def record_request_finished(self):
        self.last_finished = time.time()
        write_json(self.timing_path, {"last_request_finished_epoch": self.last_finished})

    async def synthesize(self, batch_size: int, interval: int):
        import edge_tts

        pending = [t for t in self.tracks if self.valid(t) is None]
        for i, t in enumerate(pending[:batch_size], 1):
            print(f"Batch {i}/{min(batch_size, len(pending))}: {t.id}", flush=True)
            for attempt in range(2):
                await self.wait_interval(interval)
                try:
                    try:
                        duration = await asyncio.wait_for(
                            self.generator.render(edge_tts, t), timeout=TIMEOUT_SECONDS)
                    finally:
                        self.record_request_finished()
                    require(self.valid(t) is not None, f"New audio failed verification: {t.id}")
                    self.generated.append(t.id)
                    print(f"  OK {t.id}: {duration}s", flush=True)
                    self.checkpoint()
                    break
                except Exception as error:
                    note = f"{type(error).__name__}: {error}"
                    category = self.classify(error)
                    self.errors[t.id] = note
                    print(f"  {category}: {note}", flush=True)
                    if category == "temporary-transport" and attempt == 0:
                        print(f"  One cooldown retry in {COOLDOWN_SECONDS}s", flush=True)
                        await asyncio.sleep(COOLDOWN_SECONDS)
                        continue
                    self.stop_reason = f"{category} at {t.id}: {note}"
                    self.checkpoint()
                    return 1
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--artifact-dir", type=Path)
    parser.add_argument("--seed-overlay", type=Path, action="append", default=[])
    parser.add_argument("--pilot-file", type=Path)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--interval", type=int, default=MIN_INTERVAL)
    parser.add_argument("--pack-only", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.batch_size <= EXPECTED or args.interval < MIN_INTERVAL:
        parser.error(f"Batch must be 1–{EXPECTED}; minimum interval {MIN_INTERVAL}s")
    session = Resume(args.source_root, args.artifact_dir)
    for seed in args.seed_overlay:
        session.seed_overlay(seed)
    if args.pilot_file:
        session.seed_pilot(args.pilot_file)
    session.pack()  # Preserve imported files before the first network request.
    if args.pack_only:
        return 0
    try:
        result = asyncio.run(session.synthesize(args.batch_size, args.interval))
    except KeyboardInterrupt:
        session.stop_reason = "Interrupted"
        result = 130
    finally:
        session.pack()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
