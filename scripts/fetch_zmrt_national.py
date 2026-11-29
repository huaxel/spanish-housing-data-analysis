"""Fetch the national ZMRT (zonas de mercado residencial tensionado) register.

Under art. 18 of Ley 12/2023 each declaring CCAA's zones are published by a
Ministerial resolution in the BOE, one per quarter (1T2024 onward). This
fetch downloads every known resolution's machine-readable XML, parses the
municipality lists, crosswalks names to 5-digit INE codes, and writes a single
pinned table: one row per (municipio, trimestre) with the BOE reference.

The two Catalonia resolutions (BOE-A-2024-5214 / -20576) are already pinned by
fetch_catalonia_rent_control.py and are reused, not re-downloaded; their parsed
codes are asserted equal to the Catalonia table's wave assignment.

Completeness: the MIVAU consolidated publication "Zonas de mercado residencial
tensionado. 1T2024 – latest" (publicaciones.transportes.gob.es) enumerates every
resolution; when a new quarter appears, add its BOE id to RESOLUTIONS below.
The quarter is parsed from the document text, not trusted from this table.

Writes data/processed/zmrt_municipios.parquet:
  codigo (5-digit INE), municipio, ccaa, trimestre ("2024Q1"…), boe_id

Use --offline to rebuild from pinned raw files; use --check to verify without
rewriting.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spanish_housing import manifest  # noqa: E402
from spanish_housing.data_paths import PROCESSED, RAW  # noqa: E402
from spanish_housing.muni_names import muni_key  # noqa: E402

# Reuse the Catalonia ZMRT name-alias table (official renames/short forms).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_catalonia_rent_control import NAME_ALIASES  # noqa: E402

# Bidirectional alias lookup on muni_key-normalized names.
_EXTRA_ALIASES = {"sant carles de la rapita": ["la rapita"]}
_ALIAS_KEYS: dict[str, list[str]] = {}
for _k, _vs in {**NAME_ALIASES, **_EXTRA_ALIASES}.items():
    _nk = muni_key(_k)
    _ALIAS_KEYS.setdefault(_nk, []).extend(muni_key(v) for v in _vs)
    for _v in _vs:
        _ALIAS_KEYS.setdefault(muni_key(_v), []).append(_nk)

# BOE resolutions publishing ZMRT municipality lists, newest known first.
# The quarter each covers is parsed from the document text (see QUARTER_RE).
# Add new ids here as MIVAU publishes further quarters.
RESOLUTIONS: list[tuple[str, str]] = [
    # (boe_id, url)
    ("BOE-A-2026-21951", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-21951"),
    ("BOE-A-2026-9175", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-9175"),
    ("BOE-A-2026-2448", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-2448"),
    ("BOE-A-2025-21901", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2025-21901"),
    ("BOE-A-2025-15728", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2025-15728"),
    ("BOE-A-2025-8636", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2025-8636"),
    ("BOE-A-2025-1721", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2025-1721"),
]

# Already pinned by fetch_catalonia_rent_control.py — reuse the raw XML.
PINNED_CATALONIA = {
    "BOE-A-2024-5214": RAW / "boe_zmrt_cat_wave1.xml",
    "BOE-A-2024-20576": RAW / "boe_zmrt_cat_wave2.xml",
}
ALL_RESOLUTIONS: list[tuple[str, str | None]] = [
    *[(bid, f"https://www.boe.es/diario_boe/xml.php?id={bid}") for bid in PINNED_CATALONIA],
    *RESOLUTIONS,
]

OUT_PARQUET = PROCESSED / "zmrt_municipios.parquet"
ZMRT_RAW_DIR = RAW / "zmrt"

# Official names containing internal commas (split protection).
_NAME_COMMA_FIXES = [
    ("Castell d'Aro, Platja d'Aro i S'Agaró", "Castell d'Aro__COMMA__ Platja d'Aro i S'Agaró"),
]

# Known BOE typos: missing separator between two municipality names.
_NAME_TYPO_FIXES = [
    (re.compile(r"\bManresa\s+el\s+Masnou\b"), "Manresa, el Masnou"),
]


def fetch(boe_id: str, url: str) -> Path:
    ZMRT_RAW_DIR.mkdir(parents=True, exist_ok=True)
    dest = ZMRT_RAW_DIR / f"{boe_id}.xml"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    manifest.pin(
        dest,
        url=url,
        publisher="Ministerio de Vivienda y Agenda Urbana (BOE)",
        accessed=date.today().isoformat(),
        note=f"{boe_id}: national ZMRT municipality list (Ley 12/2023 art. 18)",
    )
    print(f"fetched {dest.name}")
    return dest


def parse_resolution(xml_path: Path) -> tuple[str, list[str]]:
    """Return (trimestre label like '2024Q1', list of raw municipality names)."""
    root = ET.parse(xml_path).getroot()  # noqa: S314 (pinned local BOE XML)
    texto_el = root.find("texto")
    if texto_el is None:
        raise ValueError(f"{xml_path.name}: missing <texto>")
    # Effective quarter = quarter of the resolution date (fecha_disposicion),
    # matching the repo convention for the Catalonia waves (wave 2 declared in
    # 3T2024 but effective on BOE publication 2024-10-09 -> 2024Q4).
    disp = root.find(".//fecha_disposicion")
    if disp is None or not re.fullmatch(r"20\d{6}", (disp.text or "").strip()):
        raise ValueError(f"{xml_path.name}: missing/invalid fecha_disposicion")
    ymd = disp.text.strip()
    year, month = int(ymd[:4]), int(ymd[4:6])
    trimestre = f"{year}Q{(month - 1) // 3 + 1}"

    names: list[str] = []
    for td in texto_el.findall(".//td"):
        txt = " ".join("".join(td.itertext()).split())
        # Municipality lists are long comma-separated cells (>= 10 commas);
        # shorter comma cells are prose ("...", enumeration of CCAA).
        if txt.count(",") < 10:
            continue
        raw = txt.rstrip(".")
        for a, b in _NAME_COMMA_FIXES:
            raw = raw.replace(a, b)
        for pat, repl in _NAME_TYPO_FIXES:
            raw = pat.sub(repl, raw)
        # Trailing conjunction before the final name: ", y X" / ", i X".
        raw = re.sub(r",\s+(?:y|i)\s+(?=[^,]+$)", ", ", raw)
        for part in raw.split(","):
            part = part.strip().replace("__COMMA__", ",")
            if part and len(part) > 2:
                names.append(part)
    if not names:
        raise ValueError(f"{xml_path.name}: no municipality list cells found")
    return trimestre, names


def load_muni_reference() -> dict[str, tuple[str, str]]:
    """code -> (name, ccaa) from the pinned SERPAVI raw (national code↔name)."""
    import pyarrow.parquet as pq

    t = pq.read_table(RAW / "parquet" / "serpavi_municipal.parquet")
    ref: dict[str, tuple[str, str]] = {}
    codes = t.column("codigo").to_pylist()
    names = t.column("municipio").to_pylist()
    cpros = t.column("cpro").to_pylist()
    # Verified against the pinned SERPAVI raw (province code -> province name).
    ccaa_of_cpro = {
        "01": "País Vasco",
        "02": "Castilla-La Mancha",
        "03": "Comunidad Valenciana",
        "04": "Andalucía",
        "05": "Castilla y León",
        "06": "Extremadura",
        "07": "Baleares",
        "08": "Cataluña",
        "09": "Castilla y León",
        "10": "Extremadura",
        "11": "Andalucía",
        "12": "Comunidad Valenciana",
        "13": "Castilla-La Mancha",
        "14": "Andalucía",
        "15": "Galicia",
        "16": "Castilla-La Mancha",
        "17": "Cataluña",
        "18": "Andalucía",
        "19": "Castilla-La Mancha",
        "20": "País Vasco",
        "21": "Andalucía",
        "22": "Aragón",
        "23": "Andalucía",
        "24": "Castilla y León",
        "25": "Cataluña",
        "26": "La Rioja",
        "27": "Galicia",
        "28": "Madrid",
        "29": "Andalucía",
        "30": "Región de Murcia",
        "31": "Navarra",
        "32": "Galicia",
        "33": "Asturias",
        "34": "Castilla y León",
        "35": "Canarias",
        "36": "Galicia",
        "37": "Castilla y León",
        "38": "Canarias",
        "39": "Cantabria",
        "40": "Castilla y León",
        "41": "Andalucía",
        "42": "Castilla y León",
        "43": "Cataluña",
        "44": "Aragón",
        "45": "Castilla-La Mancha",
        "46": "Comunidad Valenciana",
        "47": "Castilla y León",
        "48": "País Vasco",
        "49": "Castilla y León",
        "50": "Aragón",
        "51": "Ceuta",
        "52": "Melilla",
    }
    seen: set[str] = set()
    for code, name, cpro in zip(codes, names, cpros, strict=True):
        if code in seen:
            continue
        seen.add(code)
        ref[code] = (name, ccaa_of_cpro.get(cpro, cpro))
    return ref


def match_names(
    names: list[str], ref: dict[str, tuple[str, str]], label: str
) -> list[tuple[str, str, str]]:
    """Match raw BOE names to codes via muni_key; return (code, name, ccaa)."""
    by_key: dict[str, list[str]] = {}
    for code, (name, _ccaa) in ref.items():
        by_key.setdefault(muni_key(name), []).append(code)
    out: list[tuple[str, str, str]] = []
    unmatched: list[str] = []
    for raw_name in names:
        k = muni_key(raw_name)
        hits = by_key.get(k)
        if not hits:
            for alt in _ALIAS_KEYS.get(k, []):
                hits = by_key.get(alt)
                if hits:
                    break
        if hits and len(set(hits)) == 1:
            code = hits[0]
            name, ccaa = ref[code]
            out.append((code, name, ccaa))
        else:
            unmatched.append(f"{raw_name!r} (hits={hits})")
    if unmatched:
        raise ValueError(f"{label}: {len(unmatched)} unmatched names: " + "; ".join(unmatched[:15]))
    return out


def build(offline: bool = False) -> pa.Table:
    ref = load_muni_reference()
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for boe_id, url in ALL_RESOLUTIONS:
        if boe_id in PINNED_CATALONIA:
            xml_path = PINNED_CATALONIA[boe_id]
            if not xml_path.exists():
                raise SystemExit(
                    f"pinned Catalonia XML missing: {xml_path} "
                    "(run fetch_catalonia_rent_control.py)"
                )
        elif offline:
            xml_path = ZMRT_RAW_DIR / f"{boe_id}.xml"
            if not xml_path.exists():
                print(f"offline: {boe_id} not pinned yet — skipping (run make fetch first)")
                continue
        else:
            xml_path = fetch(boe_id, url or f"https://www.boe.es/diario_boe/xml.php?id={boe_id}")
        trimestre, names = parse_resolution(xml_path)
        for code, name, ccaa in match_names(names, ref, boe_id):
            key = (code, trimestre)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "codigo": code,
                    "municipio": name,
                    "ccaa": ccaa,
                    "trimestre": trimestre,
                    "boe_id": boe_id,
                }
            )
        print(f"{boe_id}: {trimestre}, {len(names)} municipalities")
    if not rows:
        raise SystemExit("no ZMRT rows parsed")
    return pa.Table.from_pylist(rows)


def crosscheck_catalonia(table: pa.Table) -> None:
    """Assert the two Catalonia resolutions reproduce the pinned wave codes."""
    cat_path = PROCESSED / "catalonia_rent_control.parquet"
    if not cat_path.exists():
        print("crosscheck skipped: catalonia_rent_control.parquet not built")
        return
    cat = pq.read_table(cat_path)
    pinned_w1 = {r["codi"] for r in cat.to_pylist() if r["wave"] == 1}
    pinned_w2 = {r["codi"] for r in cat.to_pylist() if r["wave"] == 2}
    df = table.to_pylist()
    cat_rows = [r for r in df if r["boe_id"] in ("BOE-A-2024-5214", "BOE-A-2024-20576")]
    assert cat_rows, "Catalonia resolutions missing from national table"
    wave1 = {r["codigo"] for r in cat_rows if r["boe_id"] == "BOE-A-2024-5214"}
    wave2 = {r["codigo"] for r in cat_rows if r["boe_id"] == "BOE-A-2024-20576"}
    if wave1 != pinned_w1 or wave2 != pinned_w2:
        raise SystemExit(
            "Catalonia wave codes differ from pinned catalonia_rent_control: "
            f"wave1 diff={sorted(wave1 ^ pinned_w1)[:10]}, "
            f"wave2 diff={sorted(wave2 ^ pinned_w2)[:10]}"
        )
    print(f"crosscheck OK: wave1={len(wave1)}, wave2={len(wave2)} match pinned table")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="rebuild from pinned raw files")
    ap.add_argument("--check", action="store_true", help="verify without rewriting output")
    args = ap.parse_args()

    table = build(offline=args.offline)
    crosscheck_catalonia(table)
    n_muni = len({r["codigo"] for r in table.to_pylist()})
    quarters = sorted({r["trimestre"] for r in table.to_pylist()})
    print(
        f"zmrt_municipios: {table.num_rows} rows, {n_muni} municipios, "
        f"quarters {quarters[0]}–{quarters[-1]}"
    )
    if not args.check:
        pq.write_table(table, OUT_PARQUET)
        print(f"wrote {OUT_PARQUET}")


if __name__ == "__main__":
    main()
