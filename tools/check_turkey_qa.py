#!/usr/bin/env python3
"""Strict reproducible source QA for the Turkey/Istanbul package (no network/media needed).

Checks consistency, scope, editorial metadata and map arithmetic; geographic and
historical truth still require independent editorial verification.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, unquote
from xml.etree import ElementTree as ET

from content_model import ContentTree, ROOT

COUNTRY = "turkey"
CITY = "istanbul"
VOICE = "tiny-voca-ru/F"
EXPECTED_COUNTS = {"attractions": 14, "points": 55, "stories": 8, "audio": 118}
WPM = 130
PRICE = re.compile(
    r"(?:\d[\d .,_]*\s*|(?:полторы?|один|два|две|три|четыре|пять|шесть|семь|"
    r"восемь|девять|десять|\w+дцать|\w+десят|\w+сот|\w+ста|тысяч\w*)\s+)"
    r"(?:₺|€|\$|TL\b|TRY\b|EUR\b|USD\b|лир\w*\b|евро\b|доллар\w*\b|рубл\w*\b)",
    re.IGNORECASE,
)
CLOCK = re.compile(
    r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d\b|\b(?:откры\w*|закры\w*|"
    r"работа\w*|ежедневно|касс\w*)[^.!?\n]{0,35}\b(?:с|до|в)\s*"
    r"(?:(?:[01]?\d|2[0-3])\b|(?:шести|семи|восьми|девяти|десяти|"
    r"одиннадцати|двенадцати)\s+час\w*)",
    re.IGNORECASE,
)
errors: list[str] = []
warnings: list[str] = []


def check(ok: bool, label: str) -> bool:
    if not ok:
        errors.append(label)
    return ok


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data
    except (OSError, ValueError) as exc:
        errors.append(f"{path}: invalid/missing JSON: {exc}")
        return {}


def unique(values, label: str) -> None:
    duplicates = [value for value, count in Counter(values).items() if count > 1]
    check(not duplicates, f"{label}: duplicates: {duplicates}")


def valid_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def valid_url(value) -> bool:
    if not valid_text(value):
        return False
    parsed = urlsplit(value)
    return parsed.scheme == "https" and bool(parsed.netloc)


def finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid_pair(value) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(map(finite, value))


def inside(point, bounds) -> bool:
    return (
        valid_pair(point) and isinstance(bounds, list) and len(bounds) == 2
        and all(map(valid_pair, bounds))
        and all(bounds[0][i] <= point[i] <= bounds[1][i] for i in (0, 1))
    )


def validate_map(map_data: dict, label: str, parent_bounds=None) -> list:
    center = map_data.get("center", [])
    bounds = map_data.get("navBounds", [])
    good = (
        isinstance(bounds, list) and len(bounds) == 2 and all(map(valid_pair, bounds))
        and -180 <= bounds[0][0] < bounds[1][0] <= 180
        and -90 <= bounds[0][1] < bounds[1][1] <= 90
    )
    check(good, f"{label}: invalid map navBounds: {bounds}")
    check(inside(center, bounds), f"{label}: map center outside navBounds: {center}")
    check(valid_text(map_data.get("archive")), f"{label}: missing map archive declaration")
    if parent_bounds is not None and good:
        check(
            all(inside(corner, parent_bounds) for corner in bounds),
            f"{label}: navBounds outside parent navBounds",
        )
    return bounds


def validate_text(path: Path, meta: dict, dur_field: str, label: str) -> int:
    try:
        txt = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as exc:
        errors.append(f"{label}: unable to read UTF-8 text: {exc}")
        return 0
    if not check(bool(txt), f"{label}: empty text"):
        return 0
    words = len(txt.split())
    digest = hashlib.sha256(txt.encode("utf-8")).hexdigest()
    check(meta.get("text_sha256") == digest, f"{label}: text_sha256 drift")
    check(type(meta.get("words")) is int and meta.get("words") == words,
          f"{label}: wordcount {meta.get('words')} != actual {words}")
    minutes = round(words / WPM, 1)
    check(meta.get(dur_field) == minutes, f"{label}: {dur_field} {meta.get(dur_field)} != {minutes}")
    for tag, pattern in (("possible current price", PRICE), ("possible operating hours", CLOCK)):
        for match in pattern.finditer(txt):
            warnings.append(f"{label}: {tag}: {match.group(0)!r}")
    return words


def path_in(base: Path, value, label: str) -> Path | None:
    if not check(valid_text(value), f"{label}: missing path"):
        return None
    result = (base / value).resolve()
    if not check(result.is_relative_to(base.resolve()), f"{label}: path escapes package: {value}"):
        return None
    return result


def main() -> int:
    errors.clear()
    warnings.clear()
    tree = ContentTree()
    countries = [c for c in tree.countries if c.manifest.get("country_id") == COUNTRY]
    if not check(len(countries) == 1, f"Expected one Turkey country, got {len(countries)}"):
        raise AssertionError(errors[-1])
    country = countries[0]
    cities = [c for c in tree.cities if c.country.path == country.path]
    if not check(len(cities) == 1 and cities[0].manifest.get("city_id") == CITY,
                 "Turkey must contain exactly the Istanbul city package"):
        raise AssertionError(errors[-1])
    city = cities[0]
    check(country.manifest.get("scope") == "country" and country.manifest.get("content_type") == "country",
          "Turkey: wrong scope/content_type")
    check(country.manifest.get("language") == "ru", "Turkey: wrong language")
    check(country.manifest.get("tts_profile") == VOICE, "Turkey: narrator profile mismatch")
    check(country.manifest.get("id") == "turkey-common", "Turkey: wrong package ID")
    check(city.manifest.get("scope") == "city" and city.manifest.get("country_id") == COUNTRY,
          "Istanbul: wrong city scope")
    check(city.manifest.get("id") == "turkey-istanbul", "Istanbul: wrong package ID")
    check(city.manifest.get("language") == "ru", "Istanbul: wrong language")
    check(city.manifest.get("requires") == [{"package_id": "turkey-common", "once": True}],
          "Istanbul: wrong shared-country dependency")
    check({item.get("id") for item in country.catalog.get("cities", [])} == {CITY},
          "Turkey: wrong catalog city index")
    check({item.get("id") for item in country.manifest.get("cities", [])} == {CITY},
          "Turkey: wrong manifest city index")
    check(country.manifest.get("editorial_policy") == "evergreen_audio_only"
          and city.manifest.get("editorial_policy") == "evergreen_audio_only",
          "Turkey/Istanbul: missing evergreen editorial policy")

    country_bounds = validate_map(country.manifest.get("map", {}), "Turkey")
    city_bounds = validate_map(city.manifest.get("map", {}), "Istanbul", country_bounds)

    attractions = [attraction for attraction in tree.attractions if attraction.city.path == city.path]
    points = [point for point in tree.points if point.attraction.city.path == city.path]
    tracks = [track for track in tree.audio_tracks() if track.package_id in
              {country.manifest["id"], city.manifest["id"]}]
    counts = {"attractions": len(attractions), "points": len(points), "audio": len(tracks)}
    for key, total in counts.items():
        check(total == EXPECTED_COUNTS[key], f"Turkey: {key} {total} != {EXPECTED_COUNTS[key]}")
    check(city.catalog.get("attraction_count") == counts["attractions"], "Istanbul: catalog attraction_count drift")
    unique([a.manifest["id"] for a in attractions], "attraction IDs")
    unique([p.meta["id"] for p in points], "point IDs")
    unique([t.id for t in tracks], "audio track IDs")
    unique([t.output.resolve() for t in tracks], "audio output paths")
    unique([t.source.resolve() for t in tracks], "audio text paths")
    check(all(track.voice == VOICE for track in tracks), f"Turkey: unexpected TTS voice (expected {VOICE})")

    indexed_meta_paths = {p.path.resolve() / "meta.json" for p in points}
    actual_meta_paths = set((city.path / "attractions").glob("*/points/*/meta.json"))
    check(indexed_meta_paths == actual_meta_paths,
          f"Istanbul: unindexed/incorrect point paths: {sorted(indexed_meta_paths ^ actual_meta_paths)}")
    indexed_attractions = {a.path.resolve() / "manifest.json" for a in attractions}
    check(indexed_attractions == set((city.path / "attractions").glob("*/manifest.json")),
          "Istanbul: orphan or missing attraction manifest")
    check({a.manifest["id"] for a in attractions} ==
          {a.get("id") for a in city.manifest.get("attractions", [])},
          "Istanbul: attraction index mismatch")

    photo_sources, photo_downloads, photo_paths, all_program_ids = [], [], [], []
    all_story_ids = []
    main_words: dict[str, int] = {}
    track_by_id = {t.id: t for t in tracks}
    total_words, total_chars = 0, 0
    for point in points:
        pid = point.meta["id"]
        check(pid.startswith("IST-"), f"{pid}: wrong point ID prefix")
        check(point.reference.get("title") == point.meta.get("title"), f"{pid}: title drift")
        check(valid_text(point.meta.get("where_to_listen")), f"{pid}: where_to_listen absent")
        check(valid_text(point.meta.get("summary")), f"{pid}: summary absent")
        narr = point.meta.get("narrations", {})
        check(set(narr) == {"main", "learn_more"}, f"{pid}: expected main and learn_more only")
        for kind in ("main", "learn_more"):
            row = narr.get(kind, {})
            label = f"{pid}:{kind}"
            text_path = path_in(point.path, row.get("text"), label)
            audio_path = path_in(point.path, row.get("audio"), f"{label}:audio")
            check(text_path == point.path / f"{kind}.txt", f"{label}: unexpected text filename")
            check(audio_path == point.path / "audio" / f"{kind}.mp3", f"{label}: unexpected audio path")
            if text_path is not None:
                actual_words = validate_text(text_path, row, "estimated_minutes", label)
                total_words += actual_words
                if text_path.is_file():
                    total_chars += len(text_path.read_text(encoding="utf-8").strip())
                if kind == "main":
                    main_words[pid] = actual_words
            track = track_by_id.get(f"{pid}--{kind.replace('_', '-')}")
            check(track is not None and track.source == text_path and track.output == audio_path,
                  f"{label}: ContentTree track mismatch")

        photo = point.meta.get("media", {}).get("photo", {})
        for field in (
            "path", "source_url", "download_url", "source_filename", "author",
            "license", "license_url", "credit", "accuracy_note", "review_status",
        ):
            check(valid_text(photo.get(field)), f"{pid}: missing photo.{field}")
        for field in ("source_url", "download_url", "license_url"):
            check(valid_url(photo.get(field)), f"{pid}: invalid photo.{field}")
        src, dl = photo.get("source_url", ""), photo.get("download_url", "")
        check(src.startswith("https://commons.wikimedia.org/wiki/File:"), f"{pid}: non-Commons photo source")
        check(dl.startswith("https://commons.wikimedia.org/wiki/Special:FilePath/"), f"{pid}: wrong photo download URL")
        # Canonicalize encodings so aliases with spaces/underscores do not hide reuse.
        src_key = unquote(urlsplit(src).path).replace(" ", "_")
        dl_key = unquote(urlsplit(dl).path).replace(" ", "_")
        src_name = src_key.removeprefix("/wiki/File:")
        dl_name = dl_key.removeprefix("/wiki/Special:FilePath/")
        check(src_name == dl_name == photo.get("source_filename", "").replace(" ", "_"),
              f"{pid}: Commons photo source/download/filename mismatch")
        photo_sources.append(src_key)
        photo_downloads.append(dl_key)
        photo_paths.append(photo.get("path"))
        check((ROOT / photo.get("path", "")).resolve() == point.path / "photo.jpg",
              f"{pid}: photo path not point-scoped")

    unique(photo_sources, "Commons photo source URLs")
    unique(photo_downloads, "Commons photo download URLs")
    unique(photo_paths, "photo output paths")

    for attraction in attractions:
        aid = attraction.manifest["id"]
        local_points = [p for p in points if p.attraction.path == attraction.path]
        local_ids = {p.meta["id"] for p in local_points}
        check(attraction.manifest.get("country_id") == COUNTRY
              and attraction.manifest.get("city_id") == CITY
              and attraction.manifest.get("content_type") == "attraction",
              f"{aid}: attraction scope mismatch")
        check(attraction.reference.get("id") == aid, f"{aid}: manifest reference ID drift")
        check(attraction.reference.get("title") == attraction.manifest.get("title"),
              f"{aid}: manifest reference title drift")
        check(attraction.manifest.get("main_points") + attraction.manifest.get("optional_continuation_points")
              == len(local_points), f"{aid}: declared point counts mismatch")
        check({p["id"] for p in attraction.manifest.get("points", [])} == local_ids,
              f"{aid}: point index mismatch")
        map_data = attraction.manifest.get("map", {})
        bounds = validate_map(map_data, aid, city_bounds)
        geo = map_data.get("geoPoints", {})
        check(set(geo) == local_ids, f"{aid}: geoPoints set differs from local point IDs")
        check(map_data.get("geoCount") == len(geo), f"{aid}: geoCount drift")
        plan = map_data.get("points", {})
        check(set(plan) == local_ids, f"{aid}: map.points set differs from local point IDs")
        for p in local_points:
            pid = p.meta["id"]
            loc = p.meta.get("location", {})
            check(geo.get(pid) == loc, f"{pid}: map.geoPoints != point.location")
            coords = [loc.get("lng"), loc.get("lat")]
            check(inside(coords, bounds), f"{pid}: coordinate outside attraction navBounds")
            check(inside(coords, city_bounds), f"{pid}: coordinate outside city navBounds")
            check(inside(coords, country_bounds), f"{pid}: coordinate outside country navBounds")
            check(valid_text(loc.get("precision")) and valid_text(loc.get("note")) and valid_url(loc.get("source")),
                  f"{pid}: missing precision/source/note")
            note = p.meta.get("map_note", {})
            check(note.get("description") == loc.get("note") and note.get("source") == loc.get("source"),
                  f"{pid}: map_note/location mismatch")
            xy = plan.get(pid, {})
            check(all(finite(xy.get(k)) and 0 <= xy[k] <= 100 for k in ("x", "y")),
                  f"{pid}: invalid plan point coordinates: {xy}")
        image = map_data.get("image")
        if check(valid_text(image), f"{aid}: missing map plan path"):
            check((ROOT / image).resolve() == attraction.path / "map-plan.svg" and (ROOT / image).is_file(),
                  f"{aid}: invalid map-plan.svg reference")
        full_set = set()
        full_ordered = set()
        for kind, field in (("full", "full_program"), ("must-see", "must_see_program")):
            path = path_in(attraction.path, attraction.manifest.get(field), f"{aid}/{kind}")
            program = load(path) if path else {}
            prog_id = program.get("id", "")
            all_program_ids.append(prog_id)
            check(prog_id == f"{aid}-{kind}", f"{aid}/{kind}: wrong program ID")
            order = program.get("ordered_point_ids", [])
            optional = program.get("optional_point_ids", [])
            unique(order + optional, f"{aid}/{kind} point references")
            referenced = set(order) | set(optional)
            check(bool(order) and referenced <= local_ids, f"{aid}/{kind}: empty/foreign point refs")
            if kind == "full":
                full_set = referenced
                full_ordered = set(order)
                check(full_set == local_ids, f"{aid}/full: missing point IDs {sorted(local_ids - full_set)}")
            else:
                check(referenced <= full_set and set(order) <= full_ordered,
                      f"{aid}/must-see: not a subset of full")
            minutes = round(sum(main_words.get(pid, 0) for pid in order) / WPM, 1)
            check(program.get("estimated_narration_minutes") == minutes,
                  f"{aid}/{kind}: estimated_narration_minutes {program.get('estimated_narration_minutes')} != {minutes}")
    unique(all_program_ids, "program IDs")

    for node, reader, scope, count in (
        (country, tree.country_stories, COUNTRY, 4),
        (city, tree.city_stories, f"{COUNTRY}/{CITY}", 4),
    ):
        stories, scope_path = reader(node)
        episodes = stories.get("episodes", [])
        check(stories.get("scope") == scope and stories.get("country") == COUNTRY,
              f"{scope}: story manifest scope mismatch")
        check(stories.get("geo_trigger") is False, f"{scope}: unexpected story GPS trigger")
        check(len(episodes) == count, f"{scope}: {len(episodes)} stories != {count}")
        episode_ids = [e.get("id") for e in episodes]
        all_story_ids.extend(episode_ids)
        unique(episode_ids, f"{scope} episode IDs")
        section_ids = [episode_id for section in stories.get("sections", []) for episode_id in section.get("episode_ids", [])]
        unique(section_ids, f"{scope} section episode refs")
        unique([section.get("id") for section in stories.get("sections", [])], f"{scope} section IDs")
        check(set(section_ids) == set(episode_ids), f"{scope}: section / episodes mismatch")
        for episode in episodes:
            sid = episode.get("id", "")
            check(sid.startswith("TUR-" if scope == COUNTRY else "IST-"), f"{sid}: wrong story prefix")
            check(episode.get("scope") == scope and episode.get("tts_profile") == VOICE,
                  f"{sid}: episode scope/voice mismatch")
            check(episode.get("dynamic_information") is False and episode.get("gps_trigger") is False
                  and episode.get("background_autoplay") is False,
                  f"{sid}: unexpected dynamic information / GPS / autoplay")
            path = path_in(scope_path, episode.get("audio_text_path"), sid)
            audio = path_in(scope_path, episode.get("audio_path"), f"{sid}: audio")
            if path:
                total_words += validate_text(path, episode, "estimated_min_at_130_wpm", sid)
                if path.is_file():
                    total_chars += len(path.read_text(encoding="utf-8").strip())
            track = track_by_id.get(sid)
            check(track is not None and track.source == path and track.output == audio
                  and track.package_id == node.manifest["id"] and track.voice == VOICE,
                  f"{sid}: ContentTree track/scope mismatch")
        if scope != COUNTRY:
            check(city.catalog.get("story_count") == len(episodes), f"{scope}: catalog story_count drift")

    unique(all_story_ids, "story IDs")
    unique(all_story_ids + [p.meta["id"] for p in points] + all_program_ids,
           "story/point/program ID namespace")
    check(len(all_story_ids) == EXPECTED_COUNTS["stories"],
          f"Turkey: stories {len(all_story_ids)} != {EXPECTED_COUNTS['stories']}")
    expected_audio = {
        f"{p.meta['id']}--{kind}" for p in points for kind in ("main", "learn-more")
    } | set(all_story_ids)
    check(set(track_by_id) == expected_audio, "Turkey: ContentTree audio IDs differ from all point and story narrations")

    svg_files = sorted(country.path.rglob("*.svg"))
    check(len(svg_files) == len(attractions) + 1, f"Turkey: unexpected SVG count {len(svg_files)}")
    for f in svg_files:
        try:
            parsed = ET.parse(f)
            check(parsed.getroot().tag == "{http://www.w3.org/2000/svg}svg", f"{f}: not an SVG root")
        except (OSError, ET.ParseError) as exc:
            errors.append(f"{f}: invalid SVG XML: {exc}")

    for warning in warnings:
        print(f"WARNING: {warning}")
    for error in errors:
        print(f"FAIL: {error}", file=sys.stderr)
    if errors:
        print(f"FAILED: {len(errors)} checks; {len(warnings)} evergreen warnings.", file=sys.stderr)
        return 1
    print(
        f"PASS: Turkey/Istanbul {len(attractions)} attractions, {len(points)} points, "
        f"{len(all_story_ids)} stories, {len(tracks)} audio tracks; {total_words} words; "
        f"{total_chars} stripped characters; {len(svg_files)} SVG files; "
        f"{len(warnings)} evergreen warnings. Voice: {VOICE}."
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, ValueError, KeyError, TypeError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
