#!/usr/bin/env python3
"""Stage media without modifying source, releases, or Pages.

Modes:
  egypt: obtain the newest published numeric media-v* release and verify all
         declared bytes, exact Egyptian asset paths and source identity.
  photos: verify current Commons metadata and download only Turkey photos.
  maps: extract only Turkey country/city/attraction PMTiles using existing CLI.
  pack: require all existing Egyptian media and all Turkey photos/maps and
        produce a hash-indexed intermediate (not a release).
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from content_model import ContentTree, sha256_file
from pack_media import valid_map, valid_photo
from generate_all import verify_mp3
from download_commons_photos import (
    USER_AGENT, open_with_retries, MIN_IMAGE_BYTES, MAX_IMAGE_BYTES,
)
from download_offline_maps import discover_recent_source, auto_install_cli

STAGING = ROOT / "media-prep"
WORK = ROOT / ".downloads"
EGYPT_COUNTS = {"audio": 217, "photo": 82, "map": 11, "country-map": 1, "city-map": 3}
TURKEY_COUNTS = {"photo": 55, "map": 14, "country-map": 1, "city-map": 1}


def run(*args: str, capture=True) -> str:
    completed = subprocess.run(args, cwd=ROOT, check=True,
                               stdout=subprocess.PIPE if capture else None,
                               encoding="utf-8" if capture else None)
    return completed.stdout if capture else ""


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def assets(tree: ContentTree, country: str, include_audio: bool) -> dict:
    asset_lists = [
        ("photo", tree.photos()), ("map", tree.maps()),
        ("country-map", tree.country_maps()), ("city-map", tree.city_maps()),
    ]
    if include_audio:
        asset_lists.insert(0, ("audio", tree.audio_tracks()))
    entries = {}
    for kind, collection in asset_lists:
        for item in collection:
            if not item.package_id.startswith(country + "-"):
                continue
            path = rel(item.output)
            if not path.startswith("content/countries/" + country + "/") or path in entries:
                raise ValueError("Invalid or duplicate asset path: " + path)
            entries[path] = {"path": path, "kind": kind, "package_id": item.package_id}
    expected = EGYPT_COUNTS if country == "egypt" else TURKEY_COUNTS
    actual = Counter(entry["kind"] for entry in entries.values())
    if actual != expected:
        raise ValueError(f"Unexpected {country} media declarations: {actual}, expected {expected}")
    return entries


def safe_path(name: str, country: str | None = None) -> Path:
    p = PurePosixPath(name)
    if (p.is_absolute() or ".." in p.parts or "\\" in name or
            any(":" in part for part in p.parts) or
            tuple(p.parts[:2]) != ("content", "countries") or
            (country and (len(p.parts) < 4 or p.parts[2] != country))):
        raise ValueError("Unsafe media member: " + name)
    target = ROOT.joinpath(*p.parts).resolve()
    if ROOT not in target.parents:
        raise ValueError("Media target escapes repository")
    return target


def verify_file(path: Path, kind: str) -> None:
    if kind == "audio":
        verify_mp3(path)
    elif kind == "photo":
        if not valid_photo(path):
            raise ValueError(f"Invalid photo: {path}")
    elif not valid_map(path):
        raise ValueError(f"Invalid PMTiles: {path}")


def prepare_egypt() -> None:
    tree = ContentTree()
    expected = assets(tree, "egypt", True)
    repo = os.environ["GITHUB_REPOSITORY"]
    if not os.environ.get("GH_TOKEN"):
        raise ValueError("GH_TOKEN is required for the official GitHub CLI")
    result = json.loads(run("gh", "api", "--paginate", "--slurp",
                            f"repos/{repo}/releases?per_page=100"))
    releases = [r for page in result for r in page
                if not r["draft"] and not r["prerelease"] and
                re.fullmatch(r"media-v[0-9]+(?:\.[0-9]+)*", r["tag_name"])]
    if not releases:
        raise ValueError("No previously published media-v* release; refusing to replace Egypt")
    release = max(releases, key=lambda r: r["published_at"])
    tag = release["tag_name"]
    matches = [a for a in release["assets"] if a["name"] == "atlas-media.zip"]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one atlas-media.zip in {tag}")
    asset = matches[0]
    tag_commit = run("git", "rev-parse", f"refs/tags/{tag}^{{commit}}").strip()
    # Require byte-identical source trees and the same Egyptian catalog entry.
    run("git", "diff", "--exit-code", tag_commit, "HEAD", "--", "content/countries/egypt")
    old_catalog = json.loads(run("git", "show", f"{tag_commit}:content/catalog.json"))
    egypt_catalog = lambda c: [row for row in c["countries"] if row["id"] == "egypt"]
    if egypt_catalog(old_catalog) != egypt_catalog(tree.catalog):
        raise ValueError("Egypt country catalog differs from the original release tag")
    WORK.mkdir(exist_ok=True)
    archive = WORK / "atlas-media.zip"
    if archive.exists():
        archive.unlink()
    run("gh", "release", "download", tag, "--repo", repo,
        "--pattern", "atlas-media.zip", "--dir", str(WORK), capture=False)
    if archive.stat().st_size != asset["size"]:
        raise ValueError("Release download size differs from asset metadata")
    digest = sha256_file(archive)
    if asset.get("digest") and asset["digest"] != "sha256:" + digest:
        raise ValueError("Release asset SHA-256 differs from GitHub asset metadata")
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or "media-package.json" not in names:
            raise ValueError("Duplicate names or missing media-package.json")
        index = json.loads(z.read("media-package.json"))
        if index.get("format") != 3 or index.get("content_revision") != old_catalog["content_revision"]:
            raise ValueError("Old media index does not match its release tag")
        if index.get("missing"):
            raise ValueError("Previous media release was incomplete")
        entries = index["files"]
        by_path = {e["path"]: e for e in entries}
        if len(by_path) != len(entries) or set(by_path) != set(names) - {"media-package.json"}:
            raise ValueError("Old media ZIP file list does not match index")
        if set(by_path) != set(expected):
            raise ValueError(f"Old media does not exactly cover Egypt: missing={set(expected)-set(by_path)}, extra={set(by_path)-set(expected)}")
        for name in sorted(by_path):
            old = by_path[name]
            if any(old[k] != expected[name][k] for k in ("kind", "package_id")):
                raise ValueError("Asset kind or package mismatch: " + name)
            path = safe_path(name, "egypt")
            data = z.read(name)
            if len(data) != old["bytes"] or hashlib.sha256(data).hexdigest() != old["sha256"]:
                raise ValueError("Integrity check failed: " + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            verify_file(path, old["kind"])
    # Preserve old exact hashes; no invented old audio sidecars.
    write_json(STAGING / "egypt-verification.json", {
        "tag": tag, "tag_commit": tag_commit,
        "content_revision": index["content_revision"],
        "asset_id": asset["id"], "archive_sha256": digest,
        "git_egypt_source_identity": True, "files": entries,
    })
    print(f"Verified {len(entries)} exact Egypt assets from {tag} at {tag_commit}", flush=True)


class PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.user_links: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            path = urllib.parse.unquote(urllib.parse.urlsplit(href).path)
            match = re.search(r"/wiki/User:([^/#]+)", path, flags=re.I)
            if match:
                self.user_links.append(match.group(1).replace("_", " "))


def author_text(raw: str) -> tuple[str, list[str]]:
    parser = PlainHTML()
    parser.feed(raw)
    return " ".join(" ".join(parser.parts).split()), parser.user_links


def norm(value: str) -> str:
    value = re.sub(r"https?://\S+", "", html.unescape(value)).strip()
    text = unicodedata.normalize("NFKD", value.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(re.findall(r"\w+", text, flags=re.UNICODE))


def author_match(expected: str, actual_html: str) -> tuple[bool, str, list[str]]:
    actual, links = author_text(actual_html)
    # Exact normalized phrase or a linked Commons account; do not infer
    # similar-looking names or anonymous identities.
    n = norm(expected)
    candidates = [norm(actual)] + [norm(link) for link in links]
    ok = bool(n) and any(n == value or (" " + n + " ") in (" " + value + " ")
                            for value in candidates if value)
    return ok, actual, links


def canonical_cc_url(url: str) -> str | None:
    parsed = urllib.parse.urlsplit(url)
    if (parsed.hostname or "").lower() not in ("creativecommons.org", "www.creativecommons.org"):
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if parts and parts[-1].startswith("deed"):
        parts.pop()
    if parts and parts[-1] == "legalcode":
        parts.pop()
    return "/".join(parts).lower() or None


def license_match(photo: dict, ext: dict) -> tuple[bool, str]:
    expected = photo["license"]
    actual = str(ext.get("LicenseShortName", {}).get("value", ""))
    actual_url = str(ext.get("LicenseUrl", {}).get("value", ""))
    if expected.lower().startswith("public domain"):
        # Public domain can have no LicenseUrl; require an explicit PD label.
        return norm(actual) in ("public domain", "pd"), actual_url
    expected_url = canonical_cc_url(photo.get("license_url", ""))
    actual_cc = canonical_cc_url(actual_url)
    return bool(expected_url) and expected_url == actual_cc, actual_url


# Explicit, file-scoped exceptions independently reviewed on the Commons file
# pages on 2026-12-28. Match every recorded API/credit field, not merely the
# point ID; a change in any datum requires manual review again.
REVIEWED_METADATA = [
    ({
        "id": "IST-HAGIA-SOPHIA-04",
        "source_url": "https://commons.wikimedia.org/wiki/File:Empress_Zoe_mosaic_Hagia_Sophia.jpg",
        "actual_title": "File:Empress Zoe mosaic Hagia Sophia.jpg",
        "expected_author": "Myrabella",
        "actual_author": "Photographer: Myrabella",
        "actual_author_account_links": ["Myrabella"],
        "expected_license": "CC0 1.0",
        "expected_license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "actual_license": "Public domain",
        "actual_license_url": "",
        "actual_copyrighted": "False",
        "attribution_required": "false",
        "author_match": True,
        "license_match": False,
    }, "license_match", "Commons Licensing section identifies the underlying artwork as public domain "
       "and explicitly waives rights in the digital reproduction under CC0 1.0."),
    ({
        "id": "IST-FENER-BALAT-02",
        "source_url": "https://commons.wikimedia.org/wiki/File:Phanar_Greek_Orthodox_College_-_Main_facade.jpg",
        "actual_title": "File:Phanar Greek Orthodox College - Main facade.jpg",
        "expected_author": "Alena Belova / Exhibo (https://exhibo.art)",
        "actual_author": "Alena Belova for Exhibo",
        "actual_author_account_links": [],
        "expected_license": "CC BY-SA 4.0",
        "expected_license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "actual_license": "CC BY-SA 4.0",
        "actual_license_url": "https://creativecommons.org/licenses/by-sa/4.0",
        "actual_copyrighted": "True",
        "attribution_required": "true",
        "author_match": False,
        "license_match": True,
    }, "author_match", "Commons Licensing section explicitly requests the credit "
       "Alena Belova / Exhibo (https://exhibo.art), rather than the API Artist wording."),
    ({
        "id": "IST-GALATA-02",
        "source_url": "https://commons.wikimedia.org/wiki/File:Karak%C3%B6y_-_Beyo%C4%9Flu_T%C3%BCnel.jpg",
        "actual_title": "File:Karaköy - Beyoğlu Tünel.jpg",
        "expected_author": "akk_rus",
        "actual_author": "https://www.flickr.com/photos/akras/",
        "actual_author_account_links": [],
        "expected_license": "CC BY 2.0",
        "expected_license_url": "https://creativecommons.org/licenses/by/2.0/",
        "actual_license": "CC BY 2.0",
        "actual_license_url": "https://creativecommons.org/licenses/by/2.0",
        "actual_copyrighted": "True",
        "attribution_required": "true",
        "author_match": False,
        "license_match": True,
    }, "author_match", "Commons Licensing section identifies the original Flickr uploader as akk_rus "
       "and documents the Flickr CC BY 2.0 license review."),
]


def apply_reviewed_metadata(row: dict) -> None:
    """Accept only a fully matched, reviewed discrepancy and record the evidence."""
    for expected, field, reason in REVIEWED_METADATA:
        if all(row.get(key) == value for key, value in expected.items()):
            row["api_author_match"] = row["author_match"]
            row["api_license_match"] = row["license_match"]
            row[field] = True
            row["manual_metadata_review"] = {
                "source_url": row["source_url"], "reviewed_on": "2026-12-28", "reason": reason,
                "matched_discrepancy": field,
            }
            return


def commons_image_url(url: str) -> bool:
    """Allow only the official Commons originals and thumbnails HTTPS CDN hosts."""
    parsed = urllib.parse.urlsplit(url)
    return (parsed.scheme == "https"
            and parsed.netloc in ("upload.wikimedia.org", "thumb.wikimedia.org")
            and parsed.path.startswith("/wikipedia/commons/"))


def prepare_photos() -> None:
    tree = ContentTree()
    assets(tree, "turkey", False)
    photos = [p for p in tree.photos() if p.package_id.startswith("turkey-")]
    rows = []
    STAGING.mkdir(exist_ok=True)
    try:
        for index, item in enumerate(photos, 1):
            p = item.point.meta["media"]["photo"]
            row = {"id": item.point.meta["id"], "path": rel(item.output),
                   "expected_author": p.get("author"), "expected_license": p.get("license"),
                   "expected_license_url": p.get("license_url"), "source_url": item.source_url}
            try:
                # One Commons query per item. Preserve license information from
                # extmetadata and the precise image response for the report.
                source = urllib.parse.urlsplit(item.source_url)
                if source.hostname != "commons.wikimedia.org" or not source.path.startswith("/wiki/File:"):
                    raise ValueError("Not a Wikimedia Commons file page")
                title = urllib.parse.unquote(source.path[len("/wiki/"):])
                if title.removeprefix("File:").replace("_", " ") != p["source_filename"].replace("_", " "):
                    raise ValueError("File source and attribution filename differ")
                query = urllib.parse.urlencode({
                    "action": "query", "format": "json", "formatversion": "2",
                    "redirects": "1", "prop": "imageinfo", "titles": title,
                    "iiprop": "url|mime|extmetadata",
                    "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|Copyrighted|AttributionRequired",
                    "iiurlwidth": "960", "maxlag": "5",
                })
                req = urllib.request.Request("https://commons.wikimedia.org/w/api.php?" + query,
                            headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
                with open_with_retries(req, timeout=35, retries=4, label="Commons metadata") as response:
                    payload = json.load(response)
                pages = payload.get("query", {}).get("pages", [])
                if len(pages) != 1 or pages[0].get("missing") or not pages[0].get("imageinfo"):
                    raise ValueError(f"Missing Commons file/imageinfo: {payload.get('error', '')}")
                page = pages[0]
                info = page["imageinfo"][0]
                ext = info.get("extmetadata") or {}
                auth_ok, actual_author, links = author_match(p["author"], str(ext.get("Artist", {}).get("value", "")))
                lic_ok, actual_url = license_match(p, ext)
                row.update({"actual_title": page["title"], "actual_author": actual_author,
                            "actual_author_account_links": links,
                            "actual_license": ext.get("LicenseShortName", {}).get("value"),
                            "actual_license_url": actual_url,
                            "actual_copyrighted": ext.get("Copyrighted", {}).get("value"),
                            "attribution_required": ext.get("AttributionRequired", {}).get("value"),
                            "author_match": auth_ok, "license_match": lic_ok, "mime": info.get("mime")})
                apply_reviewed_metadata(row)
                if not row["author_match"] or not row["license_match"]:
                    raise ValueError("Authorship or license mismatch; manual review needed")
                if p.get("attribution_status") != "verified" or not p.get("credit"):
                    raise ValueError("Missing previously reviewed credit in repository")
                url = info.get("thumburl") or info["url"]
                if not commons_image_url(url):
                    raise ValueError("Unexpected Commons image URL: " + url)
                row["image_url"] = url
                # Do not trust a stray existing image: fetch the matched source.
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/jpeg,image/png,image/webp,image/*"})
                with open_with_retries(req, timeout=40, retries=4, label="Commons image") as response:
                    if not commons_image_url(response.geturl()):
                        raise ValueError("Unexpected redirected Commons image URL: " + response.geturl())
                    mime = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                    if not mime.startswith("image/"):
                        raise ValueError("Not an image response: " + mime)
                    data = response.read(MAX_IMAGE_BYTES + 1)
                if not MIN_IMAGE_BYTES < len(data) <= MAX_IMAGE_BYTES:
                    raise ValueError(f"Image size unexpected: {len(data)}")
                item.output.parent.mkdir(parents=True, exist_ok=True)
                temp = item.output.with_name(item.output.stem + ".part" + item.output.suffix)
                temp.write_bytes(data)
                try:
                    if not valid_photo(temp):
                        raise ValueError("Image format/size does not match declared file")
                    # Decode the fetched image (not just check its header).
                    from PIL import Image
                    with Image.open(temp) as image:
                        image.verify()
                    temp.replace(item.output)
                finally:
                    temp.unlink(missing_ok=True)
                row.update({"status": "verified_and_downloaded", "bytes": item.output.stat().st_size,
                            "sha256": sha256_file(item.output)})
            except Exception as error:
                row.update({"status": "FAILED", "error": f"{type(error).__name__}: {error}"})
            finally:
                rows.append(row)
                write_json(STAGING / "photo-verification.json", rows)
                print(f"[{index}/{len(photos)}] {row['id']}: {row['status']} {row.get('error', '')}", flush=True)
                # Courteous sequential requests, including failed entries.
                time.sleep(2)
    finally:
        write_json(STAGING / "photo-verification.json", rows)
    if len(rows) != 55 or any(r["status"] != "verified_and_downloaded" for r in rows):
        raise ValueError("One or more Commons images/credits failed; see photo-verification.json")


def prepare_maps() -> None:
    from download_offline_maps import main as maps_main
    tree = ContentTree()
    expected = assets(tree, "turkey", False)
    cli = auto_install_cli()
    source = discover_recent_source()
    ids = [item.attraction.manifest["id"] for item in tree.maps()
           if item.package_id == "turkey-istanbul"]
    # Common source remains fixed for all 16 Turkey map extracts.
    groups = [["--country", "turkey"], ["--city", "istanbul"],
              [flag for value in ids for flag in ("--attraction", value)]]
    for group in groups:
        if maps_main(group + ["--source", source, "--pmtiles", str(cli)]) != 0:
            raise ValueError("PMTiles extraction failed")
    rows = []
    for path, entry in expected.items():
        if entry["kind"] == "photo":
            continue
        output = safe_path(path, "turkey")
        verify_file(output, entry["kind"])
        run(str(cli), "verify", str(output), capture=False)
        rows.append({**entry, "bytes": output.stat().st_size, "sha256": sha256_file(output)})
    if len(rows) != 16:
        raise ValueError("Unexpected number of Turkey map files")
    write_json(STAGING / "map-verification.json", {"source": source, "files": rows})


def package() -> None:
    tree = ContentTree()
    expected = assets(tree, "egypt", True) | assets(tree, "turkey", False)
    egypt = json.loads((STAGING / "egypt-verification.json").read_text(encoding="utf-8"))
    photos = json.loads((STAGING / "photo-verification.json").read_text(encoding="utf-8"))
    maps = json.loads((STAGING / "map-verification.json").read_text(encoding="utf-8"))
    if not egypt.get("git_egypt_source_identity") or len(photos) != 55 or len(maps["files"]) != 16:
        raise ValueError("Missing earlier verification reports")
    if any(row["status"] != "verified_and_downloaded" for row in photos):
        raise ValueError("Unverified photos present")
    indexed = egypt["files"] + photos + maps["files"]
    saved = {entry["path"]: entry for entry in indexed}
    if len(saved) != len(indexed) or set(saved) != set(expected):
        raise ValueError("Media paths do not equal expected media set")
    entries = []
    for name, entry in sorted(expected.items()):
        file = safe_path(name)
        verify_file(file, entry["kind"])
        length = file.stat().st_size
        sha = sha256_file(file)
        if length != saved[name]["bytes"] or sha != saved[name]["sha256"]:
            raise ValueError("Staged media no longer matches verification report: " + name)
        entries.append({**entry, "bytes": length, "sha256": sha})
    # Standalone indexed artifact: NO Istanbul audio, NO changes to old release.
    manifest = {
        "format": "atlas-media-prep-v1", "content_revision": tree.catalog["content_revision"],
        "source_sha": run("git", "rev-parse", "HEAD").strip(),
        "egypt_tag": egypt["tag"], "egypt_tag_commit": egypt["tag_commit"],
        "egypt_archive_sha256": egypt["archive_sha256"],
        "egypt_source_identical": True,
        "maps_source": maps["source"], "excluded": "Turkey audio (118 tracks)",
        "ready_count": len(entries), "files": entries,
    }
    out = STAGING / "atlas-media-prep.zip"
    temp = out.with_suffix(".zip.part")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_STORED) as z:
        for entry in entries:
            z.write(safe_path(entry["path"]), entry["path"])
        z.writestr("media-prep-index.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(temp) as z:
        if z.testzip() is not None or len(z.namelist()) != len(entries) + 1:
            raise ValueError("Intermediate archive integrity check failed")
    temp.replace(out)
    write_json(STAGING / "media-prep-index.json", manifest)
    print(f"Verified {len(entries)} staged media files; created {out.name} ({out.stat().st_size / 1048576:.1f} MiB)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("egypt", "photos", "maps", "pack"))
    args = parser.parse_args()
    {"egypt": prepare_egypt, "photos": prepare_photos, "maps": prepare_maps, "pack": package}[args.stage]()


if __name__ == "__main__":
    main()
