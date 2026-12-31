"""All-52-provincial-capitals INSPIRE buildings fetch (roadmap direction 4a).

Extends the Andalusian pilot (fetch_cadastre_capitals.py) to every province:
capital CAT code is f"{cc}900" by Catastro convention, with verified overrides
in CAPITAL_CAT_CODES; the INE code is resolved from the pinned SERPAVI
reference by matching the capital's name within the province. Feed and archive
URLs follow the pilot's pattern; the same GML record parser is reused,
municipal grain only (barrio_id NULL, match_status "municipal_only").

Writes data/raw/parquet/cadastre_all_capitals.parquet and prints a coverage
table (records per capital) — the kill-criterion evidence for roadmap 4a:
if more than ~30% of attempted capitals fail, fall back to a bulk national
download. Provinces 01, 20, 31 and 48 are not covered: the Basque foral
diputaciones and Navarra run their own cadastres outside the DGC INSPIRE
service, so they are reported separately and excluded from the kill-criterion
denominator.

Use --offline to rebuild from pinned raw files; --check to verify only.
"""

from __future__ import annotations

import argparse
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_cadastre_capitals as cap  # noqa: E402
from spanish_housing import manifest  # noqa: E402
from spanish_housing.data_paths import RAW, ROOT  # noqa: E402
from spanish_housing.muni_names import muni_key  # noqa: E402

OUT = RAW / "parquet" / "cadastre_all_capitals.parquet"
FEED_DIR = RAW / "cadastre_feeds"
ZIP_DIR = RAW / "cadastre_capitals"

# Foral cadastres outside the national DGC INSPIRE Buildings service.
NOT_COVERED = {
    "01": "País Vasco foral cadastre (Diputación Foral de Álava)",
    "20": "País Vasco foral cadastre (Diputación Foral de Gipuzkoa)",
    "31": "Navarra foral cadastre (Registro de la Riqueza Territorial)",
    "48": "País Vasco foral cadastre (Diputación Foral de Bizkaia)",
}

# Province code -> capital name (official provincial capitals).
PROVINCE_CAPITALS = {
    "01": "Vitoria-Gasteiz",
    "02": "Albacete",
    "03": "Alicante/Alacant",
    "04": "Almería",
    "05": "Ávila",
    "06": "Badajoz",
    "07": "Palma",
    "08": "Barcelona",
    "09": "Burgos",
    "10": "Cáceres",
    "11": "Cádiz",
    "12": "Castellón de la Plana",
    "13": "Ciudad Real",
    "14": "Córdoba",
    "15": "A Coruña",
    "16": "Cuenca",
    "17": "Girona",
    "18": "Granada",
    "19": "Guadalajara",
    "20": "Donostia/San Sebastián",
    "21": "Huelva",
    "22": "Huesca",
    "23": "Jaén",
    "24": "León",
    "25": "Lleida",
    "26": "Logroño",
    "27": "Lugo",
    "28": "Madrid",
    "29": "Málaga",
    "30": "Murcia",
    "31": "Pamplona/Iruña",
    "32": "Ourense",
    "33": "Oviedo",
    "34": "Palencia",
    "35": "Las Palmas de Gran Canaria",
    "36": "Pontevedra",
    "37": "Salamanca",
    "38": "Santa Cruz de Tenerife",
    "39": "Santander",
    "40": "Segovia",
    "41": "Sevilla",
    "42": "Soria",
    "43": "Tarragona",
    "44": "Teruel",
    "45": "Toledo",
    "46": "Valencia",
    "47": "Valladolid",
    "48": "Bilbao",
    "49": "Zamora",
    "50": "Zaragoza",
    "51": "Ceuta",
    "52": "Melilla",
}


def _key(name: str) -> str:
    """muni_key plus INE's single-letter article ("Coruña, A" / "A Coruña")."""
    k = muni_key(name)
    toks = k.split()
    if len(toks) > 1 and toks[-1] == "A":
        toks = toks[:-1]
    if len(toks) > 1 and toks[0] == "A":
        toks = toks[1:]
    return " ".join(toks)


def capital_ine_codes() -> dict[str, str]:
    """province -> capital 5-digit INE code, via the pinned SERPAVI reference."""
    t = pq.read_table(RAW / "parquet" / "serpavi_municipal.parquet")
    by_province: dict[str, dict[str, str]] = {}
    for code, name, cpro in zip(
        t.column("codigo").to_pylist(),
        t.column("municipio").to_pylist(),
        t.column("cpro").to_pylist(),
        strict=True,
    ):
        # Bilingual official names ("Alicante/Alacant") match either part.
        for part in str(name).split("/"):
            by_province.setdefault(cpro, {}).setdefault(_key(part), code)
    out: dict[str, str] = {}
    for cc, cap_name in PROVINCE_CAPITALS.items():
        keys = {_key(p) for p in cap_name.split("/")}
        hits = [c for kk, c in by_province.get(cc, {}).items() if kk in keys]
        if len(set(hits)) != 1:
            raise SystemExit(f"capital {cap_name!r} in province {cc}: {len(set(hits))} matches")
        out[cc] = hits[0]
    return out


def _validate_feed(path: Path) -> None:
    try:
        root = ET.fromstring(path.read_bytes())
    except ET.ParseError as exc:
        raise ValueError(f"{path.name}: not a valid XML feed") from exc
    if root.tag != "{http://www.w3.org/2005/Atom}feed":
        raise ValueError(f"{path.name}: not an Atom feed")


def _validate_zip(path: Path) -> None:
    if not zipfile.is_zipfile(path):
        raise ValueError(f"{path.name}: not a zip archive")
    try:
        with zipfile.ZipFile(path) as zf:
            if zf.testzip() is not None:
                raise ValueError(f"{path.name}: corrupt zip archive")
            if not zf.namelist():
                raise ValueError(f"{path.name}: empty zip archive")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"{path.name}: not a zip archive") from exc


def _valid(path: Path, validator) -> bool:
    if not path.exists():
        return False
    try:
        validator(path)
    except (ValueError, OSError, EOFError):
        return False
    return True


def _pinned_valid(path: Path, validator) -> bool:
    if not _valid(path, validator):
        return False
    rel = str(path.relative_to(ROOT))
    pin = manifest.load().get("sha256", {}).get(rel)
    return pin is not None and manifest.sha256(path) == pin


def download(url: str, dest: Path, validator) -> None:
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=600) as resp, tmp.open("wb") as fh:  # noqa: S310
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
        validator(tmp)
        tmp.replace(dest)
    finally:
        if tmp.exists():
            tmp.unlink()


def feed_entry(feed: Path, cats: str | list[str]) -> tuple[str, str, str]:
    """(snapshot date, enclosure zip URL, matched CAT code) of the capital.

    Candidates cover the usual Catastro capital convention (xx900), the
    single-municipality cities where the capital is the only municipality
    (Ceuta/Melilla: xx001), and the verified overrides in CAPITAL_CAT_CODES.
    """
    import xml.etree.ElementTree as ET

    cands = [cats] if isinstance(cats, str) else list(cats)
    root = ET.fromstring(feed.read_bytes())
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", namespaces=ns) or "").strip()
        if not title.endswith(" buildings"):
            continue
        for cat in cands:
            if not title.startswith(f"{cat}-"):
                continue
            updated = entry.findtext("a:updated", namespaces=ns)
            if not updated:
                raise ValueError(f"{feed.name}: no updated timestamp for {title!r}")
            link = None
            for lnk in entry.findall("a:link", ns):
                if lnk.get("rel") == "enclosure" and lnk.get("href", "").endswith(".zip"):
                    link = lnk.get("href")
                    break
            if not link:
                raise ValueError(f"{feed.name}: no enclosure zip for {title!r}")
            return updated[:10], link, cat
    raise ValueError(f"{feed.name}: no entry for any of {cands}")


# Provinces already pinned by the Andalusian pilot — offline fallback paths.
PILOT_RAW = {
    "41": ("cadastre_sevilla_feed.xml", "cadastre_sevilla_buildings.zip"),
    "29": ("cadastre_malaga_feed.xml", "cadastre_malaga_buildings.zip"),
    "18": ("cadastre_granada_feed.xml", "cadastre_granada_buildings.zip"),
    "14": ("cadastre_cordoba_feed.xml", "cadastre_cordoba_buildings.zip"),
}


# Catastro gives provincial capitals xx900, except the single-municipality
# cities (Ceuta, Melilla), where the capital is the province's only municipality.
SINGLE_MUNICIPALITY_PROVINCES = {"51", "52"}

# Verified capital CAT codes where the provincial feed does not use xx900.
CAPITAL_CAT_CODES = {
    "07": "07040",
    "17": "17085",
    "22": "22901",
    "30": "30030",
    "35": "35017",
}


# UTM zone each capital's archive is published in; EPSG:25830 where not listed.
# An archive in any other zone fails rather than being measured in the wrong one.
CAPITAL_EPSG = {
    **dict.fromkeys(("06", "10", "11", "15", "21", "27", "32", "36"), 25829),
    **dict.fromkeys(("07", "08", "17", "25", "43"), 25831),
    **dict.fromkeys(("35", "38"), 32628),
}
# Madrid's building GML is about 612 MB uncompressed.
MAX_GML_BYTES = 1024 * 1024 * 1024
# The publisher issues a few malformed cadastral references (Madrid, Salamanca).
# They stay in the municipal totals as published; more than this share fails.
MAX_MALFORMED_REFCATS = 0.01


def capital_cat_code(cc: str) -> str:
    if cc in CAPITAL_CAT_CODES:
        return CAPITAL_CAT_CODES[cc]
    if cc in SINGLE_MUNICIPALITY_PROVINCES:
        return f"{cc}001"
    return f"{cc}900"


def fetch_province(cc: str, ine: str, offline: bool) -> tuple[list[dict], str]:
    cat = capital_cat_code(cc)
    cat_candidates = [cat]
    feed = FEED_DIR / f"ES.SDGC.bu.atom_{cc}.xml"
    zip_path = ZIP_DIR / f"{cat}_buildings.zip"
    if offline:
        if cc in PILOT_RAW:
            feed = RAW / PILOT_RAW[cc][0]
            zip_path = RAW / PILOT_RAW[cc][1]
        if not feed.exists():
            raise SystemExit(f"offline: province {cc} feed not pinned")
        _validate_feed(feed)
    elif not _pinned_valid(feed, _validate_feed):
        url = cap.feed_url(cc)
        download(url, feed, _validate_feed)
        manifest.record(
            str(feed.relative_to(ROOT)),
            {
                "url": url,
                "publisher": "Dirección General del Catastro",
                "accessed": date.today().isoformat(),
                "note": f"INSPIRE buildings atom feed, province {cc}",
            },
        )
    snapshot, zip_url, cat = feed_entry(feed, cat_candidates)
    # Enclosure links carry municipality names with raw spaces and accents.
    zip_url = urllib.parse.quote(zip_url, safe=":/%")
    if not offline:
        if not _pinned_valid(zip_path, _validate_zip):
            download(zip_url, zip_path, _validate_zip)
            manifest.record(
                str(zip_path.relative_to(ROOT)),
                {
                    "url": zip_url,
                    "publisher": "Dirección General del Catastro",
                    "accessed": date.today().isoformat(),
                    "note": f"INSPIRE buildings archive, capital {cat}",
                },
            )
    elif not zip_path.exists():
        raise SystemExit(f"offline: province {cc} zip not pinned")
    else:
        _validate_zip(zip_path)
    epsg = CAPITAL_EPSG.get(cc, 25830)
    rows = cap.parse_archive(
        zip_path,
        snapshot,
        cat,
        ine,
        crs=f"urn:ogc:def:crs:EPSG::{epsg}",
        max_gml_bytes=MAX_GML_BYTES,
        strict_refcat=False,
    )
    malformed = sum(not cap.sev.REFCAT.fullmatch(r["refcat"]) for r in rows)
    if malformed > MAX_MALFORMED_REFCATS * len(rows):
        raise ValueError(f"province {cc}: {malformed} of {len(rows)} references malformed")
    if malformed:
        print(f"{cc}: {malformed} malformed references kept as published")
    if epsg != 25830:
        # Footprint areas are comparable across zones; coordinates are not.
        for row in rows:
            row["centroid_x"] = row["centroid_y"] = None
    # A feed whose capital entry is missing would silently hand back another
    # municipality (e.g. the first alphabetical one); refuse that outright.
    wrong = {r["ine_municipality"] for r in rows} - {ine}
    if wrong:
        raise ValueError(
            f"province {cc}: archive for {cat} parsed INE {sorted(wrong)[:3]} != capital {ine}"
        )
    return rows, snapshot


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    FEED_DIR.mkdir(parents=True, exist_ok=True)
    ZIP_DIR.mkdir(parents=True, exist_ok=True)

    codes = capital_ine_codes()
    all_rows: list[dict] = []
    coverage: dict[str, int] = {}
    failures: list[str] = []
    not_covered: list[str] = []
    for cc in sorted(PROVINCE_CAPITALS):
        if cc in NOT_COVERED:
            not_covered.append(cc)
            print(f"{cc} {PROVINCE_CAPITALS[cc]}: NOT COVERED — {NOT_COVERED[cc]}")
            continue
        try:
            rows, snap = fetch_province(cc, codes[cc], args.offline)
            all_rows.extend(rows)
            coverage[cc] = len(rows)
            print(f"{cc} {PROVINCE_CAPITALS[cc]}: {len(rows)} records (snapshot {snap})")
        except SystemExit as exc:
            if args.offline and "not pinned" in str(exc):
                print(f"{cc} skipped (offline, not pinned)")
                continue
            failures.append(f"{cc}: {exc}")
            print(f"{cc} FAILED: {exc}")
        except Exception as exc:  # noqa: BLE001 — coverage table must record failures
            failures.append(f"{cc}: {exc}")
            print(f"{cc} FAILED: {exc}")
    if not all_rows:
        raise SystemExit("no records — run make fetch first")
    attempted = len(coverage) + len(failures)
    fail_rate = len(failures) / attempted if attempted else 1.0
    print(
        f"not covered: {len(not_covered)} provinces "
        f"({', '.join(not_covered)}) — foral cadastres outside DGC INSPIRE"
    )
    print(
        f"coverage: {len(coverage)}/{attempted} attempted capitals OK, failure rate {fail_rate:.0%}"
    )
    if fail_rate > 0.30:
        print("KILL CRITERION MET (>30% failures) — switch to bulk national download")
    if not args.check:
        pq.write_table(pa.Table.from_pylist(all_rows), OUT)
        print(f"wrote {OUT} ({len(all_rows)} records)")


if __name__ == "__main__":
    main()
