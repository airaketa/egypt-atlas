#!/usr/bin/env python3
"""Generate and verify all 118 Istanbul narrations with the accepted local voice.
Inputs are the pinned, reviewed Istanbul queue. No external TTS service or keys.
Every section is synthesized, concatenated and normalized exactly as the pilot.
The media overlay is publication-ready only when all 118 tracks are verified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import time
import zipfile

import imageio_ffmpeg
from mutagen.mp3 import MP3
import numpy as np
import soundfile as sf
from tiny_voca_ru import Synthesizer

ROOT = Path(__file__).resolve().parents[1]
MODEL = "egnch/tiny-voca-ru"
VOICE = "tiny-voca-ru/F"
SETTINGS = {
    "engine": "tiny-voca-ru",
    "engine_version": "0.2.3",
    "model": MODEL,
    "backend": "onnx",
    "voice": "F",
    "stress": "full",
    "speed": 1.0,
    "pitch_range": 1.2,
    "sample_rate_hz": 24000,
    "section_gap_seconds": 0.5,
    "loudnorm": "I=-20:TP=-1.5:LRA=7",
    "mp3_bitrate_kbps": 96,
    "pronunciation_substitutions": {"Cité de Pera": "Сит+э де Пер+а"},
}
EXPECTED = 118
EXPECTED_SECTIONS = 462
EXPECTED_WORDS = 16805
EXPECTED_ACCENTS = 844
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
VOWELS = "АЕЁИОУЫЭЮЯаеёиоуыэюя"
ACUTE = "\u0301"


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode_json(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def atomic_write(path, data):
    temporary = path.with_name(path.name + ".part")
    temporary.write_bytes(data)
    temporary.replace(path)


def safe_rel(name, suffix):
    p = PurePosixPath(name)
    check(p.as_posix() == name and not p.is_absolute() and "\\" not in name
          and ".." not in p.parts and p.parts[:3] == ("content", "countries", "turkey")
          and p.suffix == suffix, f"Unsafe path {name!r}")
    return p


def stress_text(text):
    text = re.sub(r"([" + VOWELS + r"])\u0301", r"+\1", text)
    check(ACUTE not in text, "Unconverted acute")
    for raw, spoken in SETTINGS["pronunciation_substitutions"].items():
        text = text.replace(raw, spoken)
    check(not re.search(r"[A-Za-zÀ-ÿ]", text), "Unconverted Latin words")
    return text


def verify_queue(queue):
    check(queue.get("format") == "atlas-sound-queue-v1", "Unexpected queue format")
    tracks = queue["tracks"]
    check(len(tracks) == EXPECTED, "Wrong track count")
    check(len({t["track_id"] for t in tracks}) == EXPECTED, "Duplicate track id")
    check(len({t["audio"] for t in tracks}) == EXPECTED, "Duplicate audio path")
    check(sum(len(t["sections"]) for t in tracks) == EXPECTED_SECTIONS, "Wrong section count")
    check(sum(t["words"] for t in tracks) == EXPECTED_WORDS, "Wrong source words")
    check(sum(t["marked_accents"] for t in tracks) == EXPECTED_ACCENTS, "Wrong accent count")
    for t in tracks:
        safe_rel(t["source"], ".txt")
        safe_rel(t["audio"], ".mp3")
        text = (ROOT / t["source"]).read_text(encoding="utf-8").strip()
        check(digest(text.encode()) == t["source_sha256"], f"Text hash mismatch {t['track_id']}")
        sections = t["sections"]
        marked = " ".join(s["transcript"][0]["text"] for s in sections)
        unmark = lambda x: re.sub(r"\s+"," ",x.replace(ACUTE,"").replace("ё","е").replace("Ё","Е").strip())
        check(unmark(marked) == unmark(text), f"Section coverage mismatch {t['track_id']}")
        check(all(len(s["transcript"])==1 and s["section"]==i for i,s in enumerate(sections,1)),
              f"Section numbering/coverage mismatch {t['track_id']}")
        check(marked.count(ACUTE) == t["marked_accents"], f"Accent count mismatch {t['track_id']}")
        check(sum(len(s["transcript"][0]["text"].split()) for s in sections) == t["words"],
              f"Word count mismatch {t['track_id']}")


def audio_stats(samples, label):
    check(samples.ndim == 1 and len(samples) > 0 and np.isfinite(samples).all(),
          f"Non-finite or invalid mono audio {label}")
    peak = float(np.max(np.abs(samples)))
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    check(peak >= 0.005 and rms >= 0.0001, f"Silent/low-level audio {label}")
    return {"peak": round(peak, 6), "rms": round(rms, 6)}


def synthesize_track(synth, t, directory):
    track_id = t["track_id"]
    rate = SETTINGS["sample_rate_hz"]
    section_gap = np.zeros(round(rate * SETTINGS["section_gap_seconds"]), dtype=np.float32)
    pieces, timings = [], []
    cursor = 0
    for s in t["sections"]:
        i = s["section"]
        marked = s["transcript"][0]["text"]
        text = stress_text(marked)
        extra_stresses = sum(marked.count(raw)*(spoken.count("+")-raw.count("+"))
                             for raw,spoken in SETTINGS["pronunciation_substitutions"].items())
        check(text.count("+") == marked.count(ACUTE) + marked.count("+") + extra_stresses,
              f"Explicit stress count changed {track_id}/{i}")
        name = directory / f"section-{i}.wav"
        synth.save_wav(text, str(name), voice=SETTINGS["voice"], stress=SETTINGS["stress"],
                       speed=SETTINGS["speed"], pitch_range=SETTINGS["pitch_range"])
        arr, sr = sf.read(name, dtype="float32", always_2d=False)
        name.unlink()
        if arr.ndim == 2:
            arr = arr.mean(axis=1)
        check(sr == rate, f"Unexpected sample rate {track_id}/{i}: {sr}")
        stats = audio_stats(arr, f"{track_id}/{i}")
        nwords = len(marked.split())
        sec = len(arr)/rate
        wpm = nwords*60/sec
        check(1 <= sec <= 120 and 60 <= wpm <= 260,
              f"Unexpected section duration {track_id}/{i}: {sec:.2f}s ({wpm:.1f} wpm)")
        if pieces:
            pieces.append(section_gap)
            cursor += len(section_gap)
        timings.append({
            "section": i, "start_sec": round(cursor/rate, 6),
            "end_sec": round((cursor+len(arr))/rate, 6), "duration_sec": round(sec, 6),
            "words": nwords, "marked_section_sha256": digest(marked.encode("utf-8")),
            "synthesized_text_sha256": digest(text.encode("utf-8")), "signal": stats,
        })
        pieces.append(arr)
        cursor += len(arr)
    audio = np.concatenate(pieces)
    check(len(audio) == cursor, f"Concatenated samples mismatch {track_id}")
    duration = len(audio)/rate
    check(8 <= duration <= 900, f"Track length outside contract {track_id}: {duration:.3f}")
    clipped_fraction = float(np.mean(np.abs(audio)>1))
    check(clipped_fraction <= 0.002, f"Source audio clipping {track_id}: {clipped_fraction:.2%}")
    wav = directory / "track.wav"
    mp3 = directory / "track.mp3"
    sf.write(wav, np.clip(audio,-1,1), rate, subtype="PCM_16")
    subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-y", "-i", str(wav), "-af", "loudnorm=" + SETTINGS["loudnorm"],
                    "-ar", str(rate), "-ac", "1", "-b:a", f"{SETTINGS['mp3_bitrate_kbps']}k",
                    str(mp3)], check=True, timeout=120)
    info = MP3(mp3).info
    check(8<=info.length<=900 and info.bitrate > 0 and info.sample_rate == rate
          and info.channels == 1 and math.isfinite(info.length), f"Invalid MP3 {track_id}")
    check(abs(info.length-duration) <= 0.15, f"Encoded track length mismatch {track_id}")
    raw = subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
                          "-i", str(mp3), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
                         check=True, stdout=subprocess.PIPE, timeout=120).stdout
    decoded = np.frombuffer(raw,dtype="<f4")
    final_stats = audio_stats(decoded, track_id)
    check(abs(len(decoded)/rate-duration) <= 0.15, f"Decoded length mismatch {track_id}")
    check(final_stats["peak"] < 1.01, f"Decoded clipping {track_id}")
    data = mp3.read_bytes()
    check(len(data) >= 2500, f"Audio size too small {track_id}")
    return {
        "id": track_id, "path": t["audio"], "text_sha256":t["source_sha256"],
        "marked_text_sha256":t["marked_text_sha256"], "voice": VOICE,
        "duration_sec": round(info.length,6), "bytes": len(data),
        "audio_sha256": digest(data), "synthesized_duration_sec": round(duration,6),
        "source_words": t["words"], "explicit_accents": t["marked_accents"],
        "pronunciation_substitutions": {raw: spoken for raw, spoken in
            SETTINGS["pronunciation_substitutions"].items() if raw in t["source"] or
            any(raw in s["transcript"][0]["text"] for s in t["sections"])},
        "section_count": len(timings), "sections":timings,
        "signal": final_stats, "source_clipped_fraction":round(clipped_fraction,8),
    }, data


def generate(queue, out):
    verify_queue(queue)
    started = time.monotonic()
    out.mkdir(parents=True, exist_ok=True)
    summary = out / "summary.json"
    archive_temp = out / "audio-overlay.zip.part"
    synth = Synthesizer.from_pretrained(MODEL, backend=SETTINGS["backend"])
    print("Local model ready; synthesis only (no remote TTS).", flush=True)
    records, errors = [], []
    try:
        with tempfile.TemporaryDirectory(prefix="tiny-voca-") as tmp, zipfile.ZipFile(
            archive_temp, "w", compression=zipfile.ZIP_STORED
        ) as archive:
            directory = Path(tmp)
            for t in queue["tracks"]:
                i = len(records)+len(errors)+1
                track_id=t["track_id"]
                try:
                    record, data = synthesize_track(synth, t, directory)
                    audio_path=t["audio"]
                    archive.writestr(audio_path,data)
                    archive.writestr(str(PurePosixPath(audio_path).with_suffix(".sha256")),
                                     t["source_sha256"]+"\n")
                    records.append(record)
                    print(f"{i:3}/{EXPECTED} OK {track_id}: {record['duration_sec']:.2f}s, "
                          f"{record['section_count']} sections",flush=True)
                except Exception as e:
                    errors.append({"id":track_id,"error":f"{type(e).__name__}: {e}"})
                    print(f"{i:3}/{EXPECTED} FAIL {track_id}: {type(e).__name__}: {e}",flush=True)
                atomic_write(summary, encode_json({"expected_count":EXPECTED,"ready_count":len(records),
                                                   "failed_count":len(errors),"missing":errors,
                                                   "elapsed_sec":round(time.monotonic()-started,1)}))
            complete=len(records)==EXPECTED and not errors
            manifest = {
                "format":"atlas-audio-overlay-v1","voice":VOICE,
                "content_revision":queue["content_revision"],
                "pronunciation_revision":queue["pronunciation_revision"],
                "synthesis":SETTINGS, "expected_count":EXPECTED,"ready_count":len(records),
                "complete":complete,"missing":errors,"tracks":records,
                "total_duration_sec":round(sum(r["duration_sec"] for r in records),3),
                "total_sections":sum(r["section_count"] for r in records),
                "total_words":sum(r["source_words"] for r in records),
                "total_accents":sum(r["explicit_accents"] for r in records),
            }
            archive.writestr("atlas-audio-overlay.json",encode_json(manifest))
        with zipfile.ZipFile(archive_temp) as archive:
            names = archive.namelist()
            check(len(names)==len(set(names))==len(records)*2+1,"Duplicate or missing ZIP entries")
            check(archive.testzip() is None, "Archive CRC failure")
            for r in records:
                check(digest(archive.read(r["path"]))==r["audio_sha256"],f"Archive hash mismatch {r['id']}")
        name = ("egypt-atlas-turkey-audio-118.zip" if complete else
                f"egypt-atlas-turkey-audio-PARTIAL-{len(records)}-of-118.zip")
        target = out / name
        archive_temp.replace(target)
        atomic_write(summary,encode_json(manifest))
        print(f"Verified {len(records)}/{EXPECTED}; {manifest['total_sections']} sections; "
              f"{manifest['total_duration_sec']/60:.2f} minutes; {target.stat().st_size/1048576:.2f} MiB; "
              f"took {time.monotonic()-started:.1f}s", flush=True)
        return 0 if complete else 1
    finally:
        archive_temp.unlink(missing_ok=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    queue=json.loads(args.queue.read_text(encoding="utf-8"))
    return generate(queue,args.out)


if __name__ == "__main__":
    raise SystemExit(main())
