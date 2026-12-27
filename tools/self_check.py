#!/usr/bin/env python3
"""Validate the generic Atlas content model and app integration."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys

from content_model import ContentTree, ROOT


HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
APP_THEME_KEYS = {"ink", "muted", "paper", "surface", "line", "primary", "primary_alt", "soft", "accent", "sand"}
MAP_THEME_KEYS = {
    "background", "earth", "landcover", "landuse", "sand", "barren", "urban", "farmland",
    "forest", "grass", "scrub", "park", "wetland", "glacier", "aerodrome",
    "water", "building", "building_outline",
    "road_casing", "road", "boundary", "poi", "marker", "marker_approximate", "marker_secondary", "route",
}


def fail(message: str) -> None:
    raise AssertionError(message)


def main() -> int:
    tree = ContentTree()
    summary = tree.summary()
    # Content grows by adding country/city packages. Validate the declared counts
    # instead of assuming the original Egypt-only migration is the whole catalog.
    if not all(summary[key] > 0 for key in ("countries", "cities", "attractions", "points", "audio")):
        fail(f"Empty Atlas content: {summary}")
    for country in tree.countries:
        catalog_cities = {item["id"] for item in country.catalog.get("cities", [])}
        manifest_cities = {city.manifest["city_id"] for city in tree.cities if city.country.path == country.path}
        if catalog_cities != manifest_cities:
            fail(f"Country city index mismatch: {country.manifest['country_id']}")
    for city in tree.cities:
        attractions = [item for item in tree.attractions if item.city.path == city.path]
        episodes = tree.city_stories(city)[0].get("episodes", [])
        if city.catalog.get("attraction_count") != len(attractions) or city.catalog.get("story_count") != len(episodes):
            fail(f"Catalog counts differ from source: {city.manifest['id']}")

    point_ids = {point.meta["id"] for point in tree.points}
    for country in tree.countries:
        theme = country.manifest.get("theme", {})
        if not isinstance(theme, dict):
            fail(f"Country theme must be an object: {country.manifest['country_id']}")
        for key in APP_THEME_KEYS & theme.keys():
            if not isinstance(theme[key], str) or not HEX_COLOR.fullmatch(theme[key]):
                fail(f"Invalid country theme color: {country.manifest['country_id']} theme.{key}")
        map_theme = theme.get("map", {})
        if not isinstance(map_theme, dict):
            fail(f"Country map theme must be an object: {country.manifest['country_id']}")
        for key in MAP_THEME_KEYS & map_theme.keys():
            if not isinstance(map_theme[key], str) or not HEX_COLOR.fullmatch(map_theme[key]):
                fail(f"Invalid country map color: {country.manifest['country_id']} theme.map.{key}")
        country_map = country.manifest.get("map", {})
        center = country_map.get("center", [])
        bounds = country_map.get("navBounds", [])
        if len(center) != 2 or not all(isinstance(value, (int, float)) for value in center):
            fail(f"Country lacks a usable map center: {country.manifest['country_id']}")
        if len(bounds) != 2 or any(len(corner) != 2 for corner in bounds):
            fail(f"Country lacks usable map bounds: {country.manifest['country_id']}")
        if not country_map.get("archive"):
            fail(f"Country lacks an offline map archive path: {country.manifest['country_id']}")
    for point in tree.points:
        for name, narration in point.meta["narrations"].items():
            text = (point.path / narration["text"]).read_text(encoding="utf-8").strip()
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if digest != narration["text_sha256"]:
                fail(f"Text checksum drift: {point.meta['id']}:{name}")
    for attraction in tree.attractions:
        local_ids = {item["id"] for item in attraction.manifest["points"]}
        map_data = attraction.manifest.get("map", {})
        center = map_data.get("center", [])
        if len(center) != 2 or not all(isinstance(value, (int, float)) for value in center):
            fail(f"Attraction lacks a usable city-map center: {attraction.manifest['id']}")
        geo_ids = set(map_data.get("geoPoints", {}))
        located_ids = {
            point.meta["id"] for point in tree.points
            if point.attraction.path == attraction.path and point.meta.get("location")
        }
        foreign_map_points = (geo_ids | located_ids) - local_ids
        if foreign_map_points:
            fail(f"Attraction map references foreign points: {attraction.manifest['id']} {sorted(foreign_map_points)}")
        for filename in (attraction.manifest["full_program"], attraction.manifest["must_see_program"]):
            program = json.loads((attraction.path / filename).read_text(encoding="utf-8"))
            referenced = set(program.get("ordered_point_ids", [])) | set(program.get("optional_point_ids", []))
            if not referenced <= local_ids:
                fail(f"Program references foreign points: {attraction.manifest['id']} {sorted(referenced-local_ids)}")
    if len(point_ids) != summary["points"]:
        fail("Point IDs are not globally unique")

    required = (
        "index.html", "styles.css", "app.js", "map-logic.js", "sw.js", "manifest.webmanifest",
        "generate_all.py", "download_commons_photos.py", "download_offline_maps.py",
        "tools/content_model.py", "tools/build_content.py", "tools/build_site.py", "tools/pack_media.py",
        "GENERATE_ALL_WINDOWS.bat", "DOWNLOAD_PHOTOS_WINDOWS.bat", "DOWNLOAD_ALL_MAPS_WINDOWS.bat",
        "PACK_MEDIA_WINDOWS.bat", "docs/CONTENT_ARCHITECTURE.md",
    )
    for name in required:
        if not (ROOT / name).is_file():
            fail(f"Missing required file: {name}")
    if (ROOT / "Atlas_Content_Pack_v2").exists():
        fail("Atlas_Content_Pack_v2 must be empty/removed after migration")
    app_source = (ROOT / "app.js").read_text(encoding="utf-8")
    map_source = (ROOT / "map-logic.js").read_text(encoding="utf-8")
    if "EgyptAtlasCatalog" in app_source or "catalog.js" in (ROOT / "index.html").read_text(encoding="utf-8"):
        fail("Legacy hard-coded catalog is still wired into the app")
    workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    for expected in ("media-v", "atlas-media.zip", "ATLAS_MEDIA_RELEASE", "--require-complete"):
        if expected not in workflow:
            fail(f"Pages workflow lacks {expected}")
    service_worker = (ROOT / "sw.js").read_text(encoding="utf-8")
    for expected in ("__ATLAS_BUILD_ID__", "build-info.json"):
        if expected not in service_worker:
            fail(f"Service worker lacks generated-version support: {expected}")
    if "BUILD_INFO_URL" not in app_source:
        fail("App does not display generated build metadata")
    if "type:'fill',source,'source-layer':'water',filter:['==',['geometry-type'],'Polygon']" not in map_source:
        fail("Local map water fill must exclude line features")
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for expected in ("/content/**/audio/*.mp3", "/content/**/photo.jpg", "/content/**/map.pmtiles", "/atlas-media.zip"):
        if expected not in ignored:
            fail(f"Missing generated-media ignore rule: {expected}")
    print(
        "PASS: generic Atlas content tree; "
        f"{summary['countries']} country, {summary['cities']} cities, "
        f"{summary['attractions']} attractions, {summary['points']} points, {summary['audio']} audio tracks"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, ValueError, OSError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        raise SystemExit(1)
