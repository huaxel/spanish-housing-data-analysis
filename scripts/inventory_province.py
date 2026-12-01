"""Inventory the Sevilla-province INSPIRE Buildings feed (assessment only).

Reads the province-41 ATOM feed, captures one HEAD length per archive,
and writes artifacts/province_inventory.json. Use --offline to derive the
same inventory from the pinned feed and size capture without networking.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spanish_housing import manifest, ols  # noqa: E402

FEED = ROOT / "data/raw/cadastre_sevilla_feed.xml"
CAPTURE = ROOT / "data/raw/cadastre_sevilla_archive_sizes.json"
ARTIFACT = ROOT / "artifacts/province_inventory.json"
CAPTURE_VERSION = 1


def feed_entries(data: bytes) -> list[dict]:
    root = ET.fromstring(data)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entries = []
    seen = set()
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", namespaces=ns) or "").strip()
        link = entry.find("a:link", ns)
        href = link.get("href") if link is not None else None
        if not href or not href.strip():
            raise SystemExit(f"inventory: missing archive URL for {title}")
        if href in seen:
            raise SystemExit(f"inventory: duplicate archive URL {href}")
        seen.add(href)
        updated = entry.findtext("a:updated", namespaces=ns)
        entries.append(
            {"title": title, "archive_url": href, "feed_updated": updated[:10] if updated else None}
        )
    if not entries:
        raise SystemExit("inventory: no archive entries in province feed")
    return entries


def observe_sizes(entries: list[dict]) -> dict[str, int]:
    sizes = {}
    for entry in entries:
        link = entry["archive_url"]
        url = urllib.parse.quote(link, safe=":/?=&%+")
        req = urllib.request.Request(
            url, headers={"User-Agent": "housing-data-analysis/1.0"}, method="HEAD"
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as response:  # noqa: S310
                sizes[link] = int(response.headers["Content-Length"])
        except Exception as error:
            raise SystemExit(f"inventory: HEAD failed for {entry['title']}: {error}") from error
        time.sleep(0.3)
    return sizes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    keys = [p.relative_to(ROOT).as_posix() for p in (FEED, CAPTURE)]
    if args.offline:
        pins = manifest.load()["sha256"]
        missing, changed = manifest.check({k: pins.get(k, "") for k in keys})
        if missing or changed:
            raise SystemExit(f"inventory: missing or changed pins: {missing + changed}")
    elif not FEED.is_file():
        raise SystemExit("Missing province feed; run make fetch first")

    feed = FEED.read_bytes()
    feed_sha = hashlib.sha256(feed).hexdigest()
    entries = feed_entries(feed)
    if args.offline:
        capture = json.loads(CAPTURE.read_text(encoding="utf-8"))
        if (
            not isinstance(capture, dict)
            or type(capture.get("schema_version")) is not int
            or capture["schema_version"] != CAPTURE_VERSION
        ):
            raise SystemExit("inventory: unsupported archive size capture schema version")
        if capture.get("feed_sha256") != feed_sha:
            raise SystemExit("inventory: size capture does not match the province feed SHA-256")
        sizes = capture.get("archive_bytes")
    else:
        sizes = observe_sizes(entries)

    if not isinstance(sizes, dict) or sizes.keys() != {e["archive_url"] for e in entries}:
        raise SystemExit("inventory: archive size capture URL coverage differs from province feed")
    for link, size in sizes.items():
        if type(size) is not int or size <= 0:
            raise SystemExit(f"inventory: archive size for {link} must be a positive integer")

    if not args.offline:
        capture = {
            "schema_version": CAPTURE_VERSION,
            "feed_sha256": feed_sha,
            "archive_bytes": sizes,
        }
        tmp = CAPTURE.with_suffix(".tmp")
        tmp.write_text(json.dumps(capture, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(CAPTURE)
        manifest.record(
            keys[1],
            {
                "publisher": "DGC INSPIRE",
                "accessed": date.today().isoformat(),
                "note": "HEAD Content-Length observations for the Sevilla province ATOM feed",
            },
        )

    for entry in entries:
        entry["archive_bytes"] = sizes[entry["archive_url"]]
    entries.sort(key=lambda e: -e["archive_bytes"])
    total = sum(e["archive_bytes"] for e in entries)
    results = {
        "method": "ATOM feed titles plus one HEAD per archive; sizes only, no downloads",
        "n_municipalities": len(entries),
        "total_archive_bytes": total,
        "municipalities": entries,
        "_meta": ols.model_meta(str(Path(__file__).resolve()), keys),
    }
    ARTIFACT.parent.mkdir(exist_ok=True)
    ARTIFACT.write_text(
        json.dumps(results, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"wrote {ARTIFACT.relative_to(ROOT)}: {len(entries)} municipalities, "
        f"{total / 1e6:.1f} MB total"
    )


if __name__ == "__main__":
    main()
