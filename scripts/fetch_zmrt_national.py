"""Build the pinned ZMRT estimator snapshot or an expanded scratch register.

The default (also used by ``make fetch``) rebuilds the two Catalonia waves
from XML pinned by ``fetch_catalonia_rent_control.py``. It keeps the existing
five-column estimator schema and checks the codes against the Catalonia table
built by ``fetch_catalonia_rent_control.py``; that wave reference is required
and a missing reference refuses the run before any compare or write.
``--offline`` is equivalent to the default; ``--check`` compares to the
existing estimator snapshot without writing.

For research, place the official XMLs named by ALL_RESOLUTIONS in one local
directory and pass ``--boe-dir DIR --output FILE`` (or ``--boe-dir DIR --check``
to validate without writing). The Catalonia wave cross-check is not performed
in this mode when the reference is missing; the skip is reported explicitly.
This candidate has one row per municipality and
BOE resolution, with the effective date and any submunicipal descriptions.
It does not replace the estimator snapshot or update raw data pins: partial
scope needs an explicit estimator policy before national adoption.

Quarterly resolutions publish the designations under Ley 12/2023 art. 18.
BOE-A-2025-20246 corrects only links in the 2025 Q2 list and is not a separate
designation. Consult the MIVAU consolidated publication for new resolutions.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spanish_housing.data_paths import PROCESSED, RAW  # noqa: E402
from spanish_housing.muni_names import muni_key  # noqa: E402

# Reuse the Catalonia ZMRT name-alias table (official renames/short forms).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_catalonia_rent_control import NAME_ALIASES  # noqa: E402

# Bidirectional alias lookup on muni_key-normalized names.
_EXTRA_ALIASES = {
    "sant carles de la rapita": ["la rapita"],
    "Valle de Elorz/Elortzibar": ["Noáin (Valle de Elorz)/Noain (Elortzibar)"],
    "A Coruña": ["Coruña, A"],
}
_ALIAS_KEYS: dict[str, list[str]] = {}
for _k, _vs in {**NAME_ALIASES, **_EXTRA_ALIASES}.items():
    _nk = muni_key(_k)
    _ALIAS_KEYS.setdefault(_nk, []).extend(muni_key(v) for v in _vs)
    for _v in _vs:
        _ALIAS_KEYS.setdefault(muni_key(_v), []).append(_nk)

# BOE resolutions publishing ZMRT municipality lists, newest known first.
# Quarterly lists describe regional declarations; treatment starts at BOE effect.
# Add new ids here as MIVAU publishes further quarters.
RESOLUTIONS: list[tuple[str, str]] = [
    # (boe_id, url)
    ("BOE-A-2026-23088", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-23088"),
    ("BOE-A-2026-16532", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-16532"),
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
ALL_RESOLUTIONS: list[tuple[str, str]] = [
    *[(bid, f"https://www.boe.es/diario_boe/xml.php?id={bid}") for bid in PINNED_CATALONIA],
    *RESOLUTIONS,
]

OUT_PARQUET = PROCESSED / "zmrt_municipios.parquet"
ESTIMATOR_COLUMNS = ("codigo", "municipio", "ccaa", "trimestre", "boe_id")

# Official names containing internal commas (split protection).
_NAME_COMMA_FIXES = [
    ("Castell d'Aro, Platja d'Aro i S'Agaró", "Castell d'Aro__COMMA__ Platja d'Aro i S'Agaró"),
]

# Known BOE typos: missing separator between two municipality names.
_NAME_TYPO_FIXES = [
    (re.compile(r"\bManresa\s+el\s+Masnou\b"), "Manresa, el Masnou"),
]


def _cell_text(el: ET.Element) -> str:
    return " ".join("".join(el.itertext()).split())


def _resolution(xml_path: Path) -> tuple[date, list[tuple[str, str, str | None]]]:
    root = ET.parse(xml_path).getroot()  # noqa: S314 (official BOE XML)
    texto = root.find("texto")
    publication = root.findtext(".//fecha_publicacion", "").strip()
    if texto is None or not re.fullmatch(r"20\d{6}", publication):
        raise ValueError(f"{xml_path.name}: missing text or publication date")
    if not any("surtirá efectos desde el día siguiente" in _cell_text(p) for p in texto):
        raise ValueError(f"{xml_path.name}: unrecognized effective-date clause")
    effective = datetime.strptime(publication, "%Y%m%d").date() + timedelta(days=1)
    entries = []
    for table in texto.findall(".//table"):
        rows = table.findall(".//tr")
        if not rows or [_cell_text(c) for c in rows[0]][:2] != ["Comunidad autónoma", "Municipios"]:
            continue
        for row in rows[1:]:
            ccaa, raw = (_cell_text(c).rstrip(".") for c in list(row)[:2])
            ccaa = {"Principado de Asturias": "Asturias"}.get(ccaa, ccaa)
            for original, escaped in _NAME_COMMA_FIXES:
                raw = raw.replace(original, escaped)
            for pattern, replacement in _NAME_TYPO_FIXES:
                raw = pattern.sub(replacement, raw)
            # Keep commas within named submunicipal scopes; Vitoria's scope
            # is an unparenthesized exception in the official table.
            raw = raw.replace(", excepto ", "__EXCEPTO__")
            for item in re.split(r",(?![^()]*\))", raw):
                item = re.sub(r"^(?:y|i)\s+", "", item.strip()).replace("__COMMA__", ",")
                name, separator, scope = item.partition("__EXCEPTO__")
                if not separator and " (" in item:
                    name, scope = item.split(" (", 1)
                    scope = scope.removesuffix(")")
                elif separator:
                    scope = f"excepto {scope}"
                if not name or ("(" in name or ")" in name):
                    raise ValueError(f"{xml_path.name}: unrecognized municipality entry {item!r}")
                entries.append((ccaa, name, scope or None))
    if not entries:
        raise ValueError(f"{xml_path.name}: no municipality table rows found")
    return effective, entries


def _quarter(effective: date) -> str:
    return f"{effective.year}Q{(effective.month - 1) // 3 + 1}"


def parse_resolution(xml_path: Path) -> tuple[str, list[str]]:
    """Return effective quarter and municipality names for parser checks."""
    effective, entries = _resolution(xml_path)
    return _quarter(effective), [name for _, name, _ in entries]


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
    """Resolve names within the supplied geographic reference or fail closed."""
    by_key: dict[str, set[str]] = {}
    for code, (name, _ccaa) in ref.items():
        for variant in (name, *name.split("/")):
            by_key.setdefault(muni_key(variant), set()).add(code)
    out: list[tuple[str, str, str]] = []
    unmatched: list[str] = []
    for raw_name in names:
        k = muni_key(raw_name)
        hits = by_key.get(k, set())
        if not hits:
            variants = {*_ALIAS_KEYS.get(k, []), *(muni_key(part) for part in raw_name.split("/"))}
            hits = set().union(*(by_key.get(variant, set()) for variant in variants))
        if len(hits) == 1:
            (code,) = hits
            name, ccaa = ref[code]
            out.append((code, name, ccaa))
        else:
            unmatched.append(f"{raw_name!r} (hits={sorted(hits)})")
    if unmatched:
        raise ValueError(f"{label}: {len(unmatched)} unresolved names: " + "; ".join(unmatched))
    return out


def build(*, boe_dir: Path | None = None) -> pa.Table:
    ref = load_muni_reference()
    regions = {
        region: {c: v for c, v in ref.items() if v[1] == region}
        for region in {v[1] for v in ref.values()}
    }
    rows: dict[tuple[str, str], dict] = {}
    sources = (
        PINNED_CATALONIA
        if boe_dir is None
        else {bid: boe_dir / f"{bid}.xml" for bid, _ in ALL_RESOLUTIONS}
    )
    for boe_id, xml_path in sources.items():
        effective, entries = _resolution(xml_path)
        quarter = _quarter(effective)
        by_region: dict[str, list[tuple[str, str | None]]] = {}
        for region, name, scope in entries:
            by_region.setdefault(region, []).append((name, scope))
        for region, items in by_region.items():
            matches = match_names([name for name, _ in items], regions.get(region, {}), boe_id)
            for (code, name, ccaa), (_, scope) in zip(matches, items, strict=True):
                key = (code, boe_id)
                if key not in rows:
                    rows[key] = {
                        "codigo": code,
                        "municipio": name,
                        "ccaa": ccaa,
                        "trimestre": quarter,
                        "boe_id": boe_id,
                        "effective_date": effective.isoformat(),
                        "partial_scope": [],
                    }
                elif not scope or not rows[key]["partial_scope"]:
                    raise ValueError(f"{boe_id}: duplicate or mixed scope for {code}")
                if scope:
                    rows[key]["partial_scope"].append(scope)
        print(f"{boe_id}: {effective}, {len(entries)} municipality entries")
    if not rows:
        raise SystemExit("no ZMRT rows parsed")
    return pa.Table.from_pylist(
        list(rows.values()),
        schema=pa.schema(
            [(k, pa.string()) for k in (*ESTIMATOR_COLUMNS, "effective_date")]
            + [("partial_scope", pa.list_(pa.string()))]
        ),
    )


def crosscheck_catalonia(table: pa.Table, *, required: bool) -> None:
    """Assert the two Catalonia resolutions reproduce the pinned wave codes.

    With ``required=True`` (default build, ``--offline``, default ``--check``)
    the wave reference produced by ``fetch_catalonia_rent_control.py`` must
    exist; a missing reference refuses the run before any compare or write.
    With ``required=False`` (scratch ``--boe-dir``) a missing reference is
    reported as a skipped cross-check, never as approval.
    """
    cat_path = PROCESSED / "catalonia_rent_control.parquet"
    try:
        cat_path.stat()
    except FileNotFoundError:
        # A dangling symlink also fails stat with FileNotFoundError; lexists
        # distinguishes it from a genuinely absent reference, and it is
        # refused rather than reported as missing.
        if os.path.lexists(cat_path):
            raise SystemExit(
                f"Catalonia wave reference {cat_path} is a dangling symlink; refusing"
            ) from None
        if required:
            raise SystemExit(
                f"Catalonia wave cross-check requires {cat_path}, not built; "
                "run scripts/fetch_catalonia_rent_control.py first"
            ) from None
        print("crosscheck skipped: catalonia_rent_control.parquet not built")
        return
    # Other OS errors (permission, I/O) propagate; exists() would have
    # suppressed them and treated the reference as missing.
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


def _require_whole_municipalities(table: pa.Table) -> None:
    if any(table["partial_scope"].to_pylist()):
        raise SystemExit(
            "Partial-municipality designations need an explicit estimator policy; "
            "use --boe-dir with --output for a scratch register"
        )


def _write_table(table: pa.Table, output: Path) -> None:
    # Replace the directory entry, not the contents of any existing hardlink.
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / output.name
        pq.write_table(table, staged)
        staged.replace(output)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true", help="rebuild from the pinned Catalonia XML")
    ap.add_argument("--check", action="store_true", help="verify without rewriting output")
    ap.add_argument(
        "--boe-dir",
        type=Path,
        help="read all official XML files from a scratch directory; the Catalonia "
        "wave cross-check is then skipped (reported) if its reference is missing",
    )
    ap.add_argument("--output", type=Path, help="write a scratch register")
    args = ap.parse_args()
    if args.output and (
        args.check or not args.boe_dir or args.output.resolve() == OUT_PARQUET.resolve()
    ):
        ap.error(
            "--output requires --boe-dir, no --check, and a path distinct from the pinned register"
        )
    if args.boe_dir and not (args.output or args.check):
        ap.error("--boe-dir requires --output or --check")
    if args.offline and args.boe_dir:
        ap.error("--offline rebuilds the Catalonia snapshot and cannot be used with --boe-dir")

    table = build(boe_dir=args.boe_dir)
    crosscheck_catalonia(table, required=args.boe_dir is None)
    if args.boe_dir is None:
        _require_whole_municipalities(table)
        # For these two pinned waves the resolution and effective quarters
        # agree. Preserve the estimator snapshot's original columns and rows.
        table = table.select(ESTIMATOR_COLUMNS)

    n_muni = len(set(table["codigo"].to_pylist()))
    quarters = sorted(set(table["trimestre"].to_pylist()))
    print(
        f"ZMRT: {table.num_rows} rows, {n_muni} municipios, quarters {quarters[0]}–{quarters[-1]}"
    )
    if args.check:
        if args.boe_dir is None and not table.equals(pq.read_table(OUT_PARQUET)):
            raise SystemExit(f"ZMRT estimator snapshot differs: {OUT_PARQUET}")
    else:
        output = args.output or OUT_PARQUET
        _write_table(table, output)
        print(f"wrote {output}")


if __name__ == "__main__":
    main()
