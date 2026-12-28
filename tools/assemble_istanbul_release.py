#!/usr/bin/env python3
"""Offline assembly of a complete v3 Atlas media release from two verified ZIPs.

No downloads, GitHub mutations, extraction of untrusted paths, or publication.
The source root must be a Git checkout containing the earlier release tag and
the preparatory commit; use a full-history checkout.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile

PREP_INDEX = "media-prep-index.json"
AUDIO_INDEX = "atlas-audio-overlay.json"
RELEASE_INDEX = "media-package.json"
OLD_VOICE = "ru-RU-SvetlanaNeural"
VOICE = "tiny-voca-ru/F"
EXPECTED_COUNTS = {"audio": 335, "photo": 137, "map": 25, "country-map": 2, "city-map": 4}
PREP_COUNT = 385
AUDIO_COUNT = 118
EXPECTED_SECTIONS = 462
EXPECTED_WORDS = 16805
EXPECTED_ACCENTS = 844
SYNTHESIS = {
    "engine": "tiny-voca-ru", "engine_version": "0.2.3", "model": "egnch/tiny-voca-ru",
    "backend": "onnx", "voice": "F", "stress": "full", "speed": 1.0, "pitch_range": 1.2,
    "sample_rate_hz": 24000, "section_gap_seconds": 0.5, "loudnorm": "I=-20:TP=-1.5:LRA=7",
    "mp3_bitrate_kbps": 96, "pronunciation_substitutions": {"Cité de Pera": "Сит+э де Пер+а"},
}
TOTAL_COUNT = 503
HEX = re.compile(r"[0-9a-f]{64}")
GIT_SHA = re.compile(r"[0-9a-f]{40}")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def json_load(raw: bytes) -> dict:
    def object_pairs(pairs):
        obj = {}
        for key, value in pairs:
            check(key not in obj, f"Duplicate key in manifest: {key}")
            obj[key] = value
        return obj
    data = json.loads(raw, object_pairs_hook=object_pairs,
                      parse_constant=lambda s: (_ for _ in ()).throw(ValueError("Invalid JSON number: " + s)))
    check(isinstance(data, dict), "Manifest must be an object")
    return data


def safe_name(name: str) -> bool:
    if not isinstance(name, str) or not name or "\\" in name:
        return False
    p = PurePosixPath(name)
    return (not p.is_absolute() and p.as_posix() == name and
            "." not in p.parts and ".." not in p.parts and
            all(":" not in part and part for part in p.parts) and
            len(p.parts) >= 4 and p.parts[:2] == ("content", "countries") and
            p.parts[2] in ("egypt", "turkey"))


def zip_names(archive: zipfile.ZipFile, manifest_path: str) -> set[str]:
    names = archive.namelist()
    check(len(names) == len(set(names)), "Duplicate ZIP member names")
    check(manifest_path in names, "Missing manifest: " + manifest_path)
    for info in archive.infolist():
        check(not info.is_dir() and (info.filename == manifest_path or safe_name(info.filename)),
              "Unsafe or unexpected ZIP member: " + info.filename)
    return set(names)


def normalized_path(root: Path, path: Path) -> str:
    result = path.resolve().relative_to(root).as_posix()
    check(safe_name(result), "Unsafe content declaration: " + result)
    return result


def expected_entries(tree, source: Path) -> tuple[dict, dict]:
    assets = {}
    tracks = {}
    groups = (
        ("audio", tree.audio_tracks()), ("photo", tree.photos()),
        ("map", tree.maps()), ("country-map", tree.country_maps()),
        ("city-map", tree.city_maps()),
    )
    for kind, collection in groups:
        for item in collection:
            path = normalized_path(source, item.output)
            country = PurePosixPath(path).parts[2]
            check(item.package_id.startswith(country + "-"), "Package scope mismatch: " + path)
            check(path not in assets, "Duplicated expected path: " + path)
            assets[path] = {"path": path, "kind": kind, "package_id": item.package_id}
            if kind == "audio" and country == "turkey":
                check(item.voice == VOICE and item.id not in tracks, "Unexpected Turkish voice or duplicate title: " + item.id)
                tracks[item.id] = item
    check(len(assets) == TOTAL_COUNT, "Unexpected total media declarations")
    check(Counter(e["kind"] for e in assets.values()) == EXPECTED_COUNTS,
          "Unexpected media kind counts")
    check(len(tracks) == AUDIO_COUNT, "Unexpected Turkish audio declaration count")
    return assets, tracks


def git_run(source: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=source, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf-8").stdout


def verify_source_history(source: Path, prep: dict, tree) -> str:
    tag = prep.get("egypt_tag")
    old = prep.get("egypt_tag_commit")
    prep_sha = prep.get("source_sha")
    check(isinstance(tag, str) and re.fullmatch(r"media-v[0-9]+(?:\.[0-9]+)*", tag),
          "Invalid old media release tag")
    check(isinstance(old, str) and GIT_SHA.fullmatch(old) is not None, "Invalid Egypt commit")
    check(isinstance(prep_sha, str) and GIT_SHA.fullmatch(prep_sha) is not None, "Invalid preparation commit")
    check(prep.get("egypt_source_identical") is True, "Prep has not verified Egypt source identity")
    old_digest = prep.get("egypt_archive_sha256")
    check(isinstance(old_digest, str) and HEX.fullmatch(old_digest) is not None, "Invalid original Egypt archive digest")
    check(git_run(source, "rev-parse", f"refs/tags/{tag}^{{commit}}").strip() == old,
          "Old release tag has moved or is not available locally")
    check(git_run(source, "status", "--porcelain", "--untracked-files=no", "--", "content").strip() == "",
          "Content source checkout has uncommitted modifications")
    git_run(source, "diff", "--exit-code", old, "HEAD", "--", "content/countries/egypt")
    # Voice declaration is the only content-source difference permitted after media prep.
    root = "content/countries/turkey/"
    country_path = root + "manifest.json"
    story_paths = (root + "stories/manifest.json", root + "cities/istanbul/stories/manifest.json")
    allowed = {country_path, *story_paths}
    changed = set(git_run(source, "diff", "--name-only", prep_sha, "HEAD", "--", "content").splitlines())
    check(changed == allowed, f"Unexpected post-prep content changes: {changed ^ allowed}")
    for path in sorted(allowed):
        planned = json_load(git_run(source, "show", f"{prep_sha}:{path}").encode("utf-8"))
        actual = json_load(git_run(source, "show", f"HEAD:{path}").encode("utf-8"))
        if path == country_path:
            check("tts_profile" not in planned and actual.pop("tts_profile", None) == VOICE,
                  "Country narrator declaration mismatch")
        else:
            episodes = actual.get("episodes")
            check(isinstance(episodes, list) and len(episodes) == 4, "Story manifest count drift")
            for episode in episodes:
                check(episode.get("tts_profile") == VOICE, "Story narrator declaration mismatch")
                episode["tts_profile"] = OLD_VOICE
        check(actual == planned, "Unexpected non-voice manifest change: " + path)
    old_catalog = json_load(git_run(source, "show", f"{old}:content/catalog.json").encode("utf-8"))
    select = lambda doc: [r for r in doc["countries"] if r["id"] == "egypt"]
    check(select(old_catalog) == select(tree.catalog), "Old Egypt catalog entry differs")
    return git_run(source, "rev-parse", "HEAD").strip()


def require_hash(value, label: str) -> str:
    check(isinstance(value, str) and HEX.fullmatch(value) is not None, "Invalid " + label)
    return value


def validate_entry(raw: dict, expected: dict, digest_key: str = "sha256") -> dict:
    check(isinstance(raw, dict), "File manifest row must be an object")
    for key, value in expected.items():
        check(raw.get(key) == value, f"File manifest {key} mismatch for {expected['path']}")
    length = raw.get("bytes")
    check(type(length) is int and length >= 130, "Invalid byte length: " + expected["path"])
    return {**expected, "bytes": length, "sha256": require_hash(raw.get(digest_key), "SHA-256: " + expected["path"])}


def prep_index(archive: zipfile.ZipFile, expected: dict, revision: str) -> tuple[dict, dict]:
    names = zip_names(archive, PREP_INDEX)
    prep = json_load(archive.read(PREP_INDEX))
    check(prep.get("format") == "atlas-media-prep-v1", "Invalid prep manifest format")
    check(prep.get("content_revision") == revision, "Preparation content revision mismatch")
    check(prep.get("ready_count") == PREP_COUNT, "Preparation is incomplete")
    rows = prep.get("files")
    check(isinstance(rows, list) and len(rows) == PREP_COUNT, "Incorrect prep manifest file count")
    by_path = {}
    for raw in rows:
        check(isinstance(raw, dict), "Invalid prep row")
        path = raw.get("path")
        check(isinstance(path, str) and path in expected and path not in by_path,
              "Unexpected or duplicate prep path: " + str(path))
        by_path[path] = validate_entry(raw, expected[path])
    check(set(by_path) == set(expected), "Prep paths do not exactly match declared Egypt + Turkish photos/maps")
    check(names == set(by_path) | {PREP_INDEX}, "Prep archive contains unindexed or missing member(s)")
    return prep, by_path


def signal_ok(signal: dict, label: str, require_unclipped: bool = False):
    check(isinstance(signal, dict) and set(signal) == {"peak", "rms"},
          "Invalid signal metadata: " + label)
    for key in signal:
        value = signal[key]
        check(type(value) in (int, float) and math.isfinite(value) and value >= 0,
              "Invalid signal value: " + label)
    check(signal["peak"] >= 0.005 and signal["rms"] >= 0.0001,
          "Silent signal: " + label)
    if require_unclipped:
        check(signal["peak"] < 1.01, "Clipped normalized signal: " + label)


def validate_track_provenance(raw: dict, track, pronunciation: dict) -> tuple[int, int, int]:
    from prepare_turkey_sound_queue import mark_text, split_text
    label = track.id
    marked, accents = mark_text(track, pronunciation)
    parts = split_text(marked)
    words = len(track.text.split())
    check(raw.get("marked_text_sha256") == hashlib.sha256(marked.encode()).hexdigest(),
          "Pronunciation hash mismatch: " + label)
    check(raw.get("source_words") == words and raw.get("explicit_accents") == accents
          and raw.get("section_count") == len(parts), "Coverage count mismatch: " + label)
    substitutions = {k:v for k,v in SYNTHESIS["pronunciation_substitutions"].items() if any(k in p for p in parts)}
    check(raw.get("pronunciation_substitutions") == substitutions, "Unexpected pronunciation adaptation: " + label)
    sections = raw.get("sections")
    check(isinstance(sections, list) and len(sections) == len(parts), "Incomplete sections: " + label)
    end = 0.0
    for i, (section, text) in enumerate(zip(sections, parts), 1):
        check(isinstance(section, dict) and section.get("section") == i, "Out of order section: " + label)
        spoken = re.sub(r"([АЕЁИОУЫЭЮЯаеёиоуыэюя])\u0301", r"+\1", text)
        for pattern, replacement in substitutions.items():
            spoken = spoken.replace(pattern, replacement)
        check(section.get("marked_section_sha256") == hashlib.sha256(text.encode()).hexdigest()
              and section.get("synthesized_text_sha256") == hashlib.sha256(spoken.encode()).hexdigest(),
              "Section input hash mismatch: " + label)
        n = len(text.split())
        check(section.get("words") == n, "Sections lost words: " + label)
        for field in ("start_sec", "end_sec", "duration_sec"):
            value = section.get(field)
            check(type(value) in (int, float) and math.isfinite(value) and value >= 0,
                  "Invalid section timing: " + label)
        start, duration = section["start_sec"], section["duration_sec"]
        check(1 <= duration <= 120 and 60 <= 60*n/duration <= 260,
              "Implausible narration pacing: " + label)
        check(abs(start - (end + (0.5 if i>1 else 0))) <= 0.00001 and
              abs(section["end_sec"] - start - duration) <= 0.00001,
              "Broken section stitching: " + label)
        end = section["end_sec"]
        signal_ok(section.get("signal"), label + "/" + str(i))
    check(type(raw.get("synthesized_duration_sec")) in (int, float)
          and abs(raw["synthesized_duration_sec"] - end) <= 0.00001,
          "Missing tail: " + label)
    check(abs(raw["duration_sec"] - end) <= 0.15, "Unexpected MP3 duration: " + label)
    clipped = raw.get("source_clipped_fraction")
    check(type(clipped) in (int, float) and 0 <= clipped <= 0.002, "Clipped synthesized track: " + label)
    signal_ok(raw.get("signal"), label, require_unclipped=True)
    return len(parts), words, accents


def audio_index(archive: zipfile.ZipFile, expected: dict, tracks: dict, source: Path,
                revision: str) -> tuple[dict, dict]:
    names = zip_names(archive, AUDIO_INDEX)
    manifest = json_load(archive.read(AUDIO_INDEX))
    check(manifest.get("format") == "atlas-audio-overlay-v1", "Invalid audio overlay format")
    check(manifest.get("content_revision") == revision, "Audio overlay content revision mismatch")
    check(manifest.get("voice") == VOICE and manifest.get("complete") is True and manifest.get("missing") == [],
          "Audio overlay is incomplete or uses the wrong voice")
    check(manifest.get("expected_count") == AUDIO_COUNT and manifest.get("ready_count") == AUDIO_COUNT,
          "Audio overlay count mismatch")
    check(manifest.get("synthesis") == SYNTHESIS, "Unexpected synthesis configuration")
    pronunciation = json_load((source / "docs/content/TURKEY_ISTANBUL_SOUND_PRONUNCIATION.json").read_bytes())
    check(manifest.get("pronunciation_revision") == pronunciation.get("revision"),
          "Wrong pronunciation dictionary")
    check(manifest.get("total_sections") == EXPECTED_SECTIONS
          and manifest.get("total_words") == EXPECTED_WORDS and manifest.get("total_accents") == EXPECTED_ACCENTS,
          "Wrong audio coverage totals")
    coverage = [0, 0, 0]
    total_duration = 0.0
    rows = manifest.get("tracks")
    check(isinstance(rows, list) and len(rows) == AUDIO_COUNT, "Wrong audio track row count")
    by_path = {}
    seen_ids = set()
    sidecars = set()
    for raw in rows:
        check(isinstance(raw, dict), "Audio track row must be an object")
        track_id = raw.get("id")
        check(isinstance(track_id, str) and track_id in tracks and track_id not in seen_ids,
              "Unknown or duplicate audio ID: " + str(track_id))
        seen_ids.add(track_id)
        track = tracks[track_id]
        path = normalized_path(source, track.output)
        check(raw.get("path") == path and path in expected and path not in by_path,
              "Wrong audio path: " + track_id)
        check(raw.get("voice") == track.voice == VOICE, "Wrong audio voice: " + track_id)
        check(raw.get("text_sha256") == track.text_sha256 and HEX.fullmatch(track.text_sha256) is not None,
              "Narration text SHA-256 mismatch: " + track_id)
        sidecar = str(PurePosixPath(path).with_suffix(".sha256"))
        check(sidecar in names and sidecar not in sidecars, "Missing or duplicate text-hash sidecar: " + track_id)
        raw_sidecar = archive.read(sidecar)
        check(raw_sidecar in (track.text_sha256.encode("ascii"), (track.text_sha256 + "\n").encode("ascii"),
                             (track.text_sha256 + "\r\n").encode("ascii")),
              "Wrong text-hash sidecar: " + track_id)
        sidecars.add(sidecar)
        duration = raw.get("duration_sec")
        check(type(duration) in (int, float) and math.isfinite(duration) and 8 <= duration <= 900,
              "Invalid duration: " + track_id)
        coverage = [a+b for a,b in zip(coverage, validate_track_provenance(raw, track, pronunciation))]
        total_duration += duration
        entry = validate_entry({"path": raw["path"], "package_id": track.package_id, "kind": "audio",
                                "bytes": raw.get("bytes"), "audio_sha256": raw.get("audio_sha256")},
                               expected[path], "audio_sha256")
        by_path[path] = {"entry": entry, "duration_sec": duration}
    check(seen_ids == set(tracks) and set(by_path) == set(expected), "Incomplete Turkey narration set")
    check(coverage == [EXPECTED_SECTIONS, EXPECTED_WORDS, EXPECTED_ACCENTS], "Audio coverage verification failed")
    check(type(manifest.get("total_duration_sec")) in (int, float)
          and abs(manifest["total_duration_sec"] - total_duration) <= 0.001,
          "Narration duration total mismatch")
    check(names == set(by_path) | sidecars | {AUDIO_INDEX}, "Audio overlay contains unindexed or missing member(s)")
    return manifest, by_path


def verify_bytes(data: bytes, entry: dict, duration: float | None = None) -> None:
    path = entry["path"]
    check(len(data) == entry["bytes"], "Size mismatch: " + path)
    check(hashlib.sha256(data).hexdigest() == entry["sha256"], "SHA-256 mismatch: " + path)
    kind = entry["kind"]
    if kind == "audio":
        check(len(data) >= 2500, "Audio too small: " + path)
        from mutagen.mp3 import MP3
        info = MP3(io.BytesIO(data)).info
        check(8 <= info.length <= 900 and info.bitrate > 0, "Invalid MP3: " + path)
        if duration is not None:
            check(abs(info.length - duration) <= 0.05, "MP3 duration differs from overlay manifest: " + path)
    elif kind == "photo":
        ext = PurePosixPath(path).suffix.lower()
        header_ok = (
            ext in (".jpg", ".jpeg") and data.startswith(b"\xff\xd8")
            or ext == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n")
            or ext == ".webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP"
        )
        check(len(data) >= 2500 and header_ok, "Invalid photo: " + path)
    else:
        check(len(data) >= 130 and data[:7] == b"PMTiles", "Invalid PMTiles: " + path)


def sha256_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def assemble(source: Path, prep_path: Path, audio_path: Path, out: Path, summary_path: Path) -> None:
    source = source.resolve()
    prep_path, audio_path, out, summary_path = (p.resolve() for p in (prep_path, audio_path, out, summary_path))
    check(len({prep_path, audio_path, out, summary_path}) == 4, "Input/output paths must be distinct")
    check((source / "tools" / "content_model.py").is_file(), "Source root is not an Atlas checkout")
    # ContentTree resolves declared assets from its repository root.
    sys.path.insert(0, str(source / "tools"))
    from content_model import ContentTree
    tree = ContentTree()
    assets, tracks = expected_entries(tree, source)
    revision = tree.catalog["content_revision"]
    expected_audio = {
        path: entry for path, entry in assets.items()
        if entry["kind"] == "audio" and entry["package_id"].startswith("turkey-")
    }
    expected_prep = {path: entry for path, entry in assets.items() if path not in expected_audio}
    check(len(expected_prep) == PREP_COUNT and len(expected_audio) == AUDIO_COUNT, "Incorrect split")
    out.parent.mkdir(parents=True, exist_ok=True)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_name(out.name + ".part")
    check(temporary not in (prep_path, audio_path, summary_path), "Output temp file conflicts with other paths")
    temporary.unlink(missing_ok=True)
    try:
        with zipfile.ZipFile(prep_path) as old_zip, zipfile.ZipFile(audio_path) as narrations:
            prep, old_entries = prep_index(old_zip, expected_prep, revision)
            source_sha = verify_source_history(source, prep, tree)
            audio_manifest, new_audio = audio_index(narrations, expected_audio, tracks, source, revision)
            check(not set(old_entries) & set(new_audio), "Media overlays overlap")
            files = []
            # All source files are already compressed; ZIP_STORED saves runner
            # time and preserves the old payload bytes exactly.
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as assembled:
                for path in sorted(assets):
                    if path in old_entries:
                        entry = old_entries[path]
                        data = old_zip.read(path)
                        verify_bytes(data, entry)
                    else:
                        record = new_audio[path]
                        entry = record["entry"]
                        data = narrations.read(path)
                        verify_bytes(data, entry, record["duration_sec"])
                    assembled.writestr(path, data)
                    files.append(entry)
                    if len(files) % 50 == 0:
                        print(f"Verified and packed {len(files)}/{TOTAL_COUNT} media files", flush=True)
                release_index = {"format": 3, "project": "Atlas", "content_revision": revision,
                                 "narration_profiles": {"egypt": OLD_VOICE, "turkey": VOICE},
                                 "turkey_synthesis": SYNTHESIS,
                                 "files": files, "missing": []}
                assembled.writestr(RELEASE_INDEX, json.dumps(release_index, ensure_ascii=False, indent=2) + "\n")
            check(len(files) == TOTAL_COUNT, "Final release file count mismatch")
            with zipfile.ZipFile(temporary) as assembled:
                check(zip_names(assembled, RELEASE_INDEX) == set(assets) | {RELEASE_INDEX},
                      "Final release member set mismatch")
                check(assembled.testzip() is None, "Final release ZIP CRC failure")
                check(json_load(assembled.read(RELEASE_INDEX)) == release_index, "Final release index mismatch")
        temporary.replace(out)
    finally:
        temporary.unlink(missing_ok=True)
    counts = Counter(item["kind"] for item in files)
    egypt = [item for item in files if item["package_id"].startswith("egypt-")]
    turkey = [item for item in files if item["package_id"].startswith("turkey-")]
    check(len(egypt) == 314 and len(turkey) == 189, "Final country media count mismatch")
    summary = {
        "status": "complete_verified_release", "format": 3,
        "source_sha": source_sha, "content_revision": revision,
        "prep_source_sha": prep["source_sha"], "voice": VOICE,
        "egypt_tag": prep["egypt_tag"], "egypt_tag_commit": prep["egypt_tag_commit"],
        "egypt_archive_sha256": prep["egypt_archive_sha256"], "egypt_files_preserved": len(egypt),
        "egypt_source_identical": True, "turkey_media_files": len(turkey),
        "turkey_audio_count": AUDIO_COUNT,
        "turkey_audio_sections": audio_manifest["total_sections"], "turkey_words": audio_manifest["total_words"],
        "turkey_manual_accents": audio_manifest["total_accents"], "turkey_duration_sec": audio_manifest["total_duration_sec"],
        "synthesis": SYNTHESIS,
        "media_files": len(files), "counts": dict(sorted(counts.items())),
        "missing": [], "archive_name": out.name, "archive_bytes": out.stat().st_size,
        "archive_sha256": sha256_file(out), "prep_archive_sha256": sha256_file(prep_path),
        "audio_archive_sha256": sha256_file(audio_path),
    }
    summary_temp = summary_path.with_name(summary_path.name + ".part")
    summary_temp.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary_temp.replace(summary_path)
    print(f"Complete {out.name}: {len(files)} media files, {out.stat().st_size / 1048576:.1f} MiB, SHA-256 {summary['archive_sha256']}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True, help="Atlas Git checkout with full history and tags")
    parser.add_argument("--prep", type=Path, required=True, help="Inner atlas-media-prep.zip")
    parser.add_argument("--audio", type=Path, required=True, help="Inner Istanbul audio overlay ZIP")
    parser.add_argument("--out", type=Path, required=True, help="New atlas-media.zip")
    parser.add_argument("--summary", type=Path, help="Optional separate release verification summary")
    args = parser.parse_args()
    summary = args.summary or args.out.with_name(args.out.stem + "-summary.json")
    assemble(args.source_root, args.prep, args.audio, args.out, summary)


if __name__ == "__main__":
    main()
