"""Build analysis marts from pinned raw inputs.

Reads data/input_manifest.json; refuses to build if pinned bytes are
missing/changed (mirrors four-prices verify-data before cross-regime).

Marts (CCAA grain carries prices — INE publishes NO provincial IPV):
  mart_provincia_anual  2001–2021: stock (MIVAU) x población (Padrón)
  mart_ccaa_anual       2007–2021: above aggregated + IPV (general/nueva/segunda)
  dim_territorio        canonical codes/names
Also mirrors each mart as data/processed/<name>.parquet for Evidence.

Join rules (see docs/methods.md):
- counts are summed across provinces (legitimate); IPV index values are
  NEVER summed/averaged across territories — CCAA IPV comes from INE rows.
- Ceuta+Melilla: MIVAU publishes one aggregate; Padrón publishes both
  separately (summed here); IPV publishes both separately (kept separate,
  no aggregate fabricated).
- Base identity: Nacional General 2025 must equal 100.0 (base 2025). If INE
  serves a mixed-vintage series this fails loudly instead of splicing.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import duckdb  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from spanish_housing import ine_api, manifest  # noqa: E402
from spanish_housing.data_paths import MARTS_DB, PROCESSED, RAW  # noqa: E402

N = ine_api.norm_name

# CPRO (zero-padded) -> INE CCAA name. 51/52 aggregate as "Ceuta y Melilla".
CPRO_CCAA = {
    "04": "Andalucía",
    "11": "Andalucía",
    "14": "Andalucía",
    "18": "Andalucía",
    "21": "Andalucía",
    "23": "Andalucía",
    "29": "Andalucía",
    "41": "Andalucía",
    "22": "Aragón",
    "44": "Aragón",
    "50": "Aragón",
    "33": "Asturias, Principado de",
    "07": "Balears, Illes",
    "35": "Canarias",
    "38": "Canarias",
    "39": "Cantabria",
    "05": "Castilla y León",
    "09": "Castilla y León",
    "24": "Castilla y León",
    "34": "Castilla y León",
    "37": "Castilla y León",
    "40": "Castilla y León",
    "42": "Castilla y León",
    "47": "Castilla y León",
    "49": "Castilla y León",
    "02": "Castilla - La Mancha",
    "13": "Castilla - La Mancha",
    "16": "Castilla - La Mancha",
    "19": "Castilla - La Mancha",
    "45": "Castilla - La Mancha",
    "08": "Cataluña",
    "17": "Cataluña",
    "25": "Cataluña",
    "43": "Cataluña",
    "03": "Comunitat Valenciana",
    "12": "Comunitat Valenciana",
    "46": "Comunitat Valenciana",
    "06": "Extremadura",
    "10": "Extremadura",
    "15": "Galicia",
    "27": "Galicia",
    "32": "Galicia",
    "36": "Galicia",
    "28": "Madrid, Comunidad de",
    "30": "Murcia, Región de",
    "31": "Navarra, Comunidad Foral de",
    "01": "País Vasco",
    "20": "País Vasco",
    "48": "País Vasco",
    "26": "Rioja, La",
}

REQUIRED_RAW = [
    "data/raw/parquet/parque_viviendas.parquet",
    "data/raw/parquet/ipv_ccaa_anual.parquet",
    "data/raw/parquet/padron_provincia.parquet",
    "data/raw/parquet/padron_ccaa.parquet",
    "data/raw/parquet/ecp_pob_ccaa.parquet",
    "data/raw/parquet/censo_anual_pob_prov.parquet",
    "data/raw/parquet/ecp_hog_ccaa.parquet",
    "data/raw/parquet/ecp_hog_prov.parquet",
    "data/raw/parquet/valor_tasado.parquet",
    "data/raw/parquet/renta_hogar_ccaa.parquet",
    "data/raw/parquet/ecp_edad_ccaa.parquet",
    "data/raw/parquet/hipotecas_ccaa.parquet",
    "data/raw/parquet/hipotecas_prov.parquet",
    "data/raw/parquet/hipotecas_rates.parquet",
    "data/raw/parquet/turisticas_counts.parquet",
    "data/raw/parquet/valor_municipal_madrid.parquet",
    "data/raw/parquet/barrios_madrid.parquet",
    "data/raw/parquet/barrios_sevilla_ipra.parquet",
    "data/raw/parquet/barrios_sevilla_compra.parquet",
    "data/raw/parquet/sevilla_oferta_zona_2024.parquet",
    "data/raw/parquet/sevilla_sim_pob_hog.parquet",
    "data/raw/parquet/sevilla_sim_vivienda.parquet",
    "data/raw/parquet/sevilla_sim_turismo.parquet",
    "data/raw/parquet/barrios_bcn_lloguer_anual.parquet",
    "data/raw/parquet/barrios_bcn_lloguer_trimestral.parquet",
    "data/raw/parquet/barrios_bcn_compraventes.parquet",
    "data/raw/parquet/serpavi_distritos.parquet",
    "data/raw/parquet/desahucios_provincia.parquet",
    "data/raw/parquet/serpavi_provincial.parquet",
    "data/raw/parquet/ipc_ccaa.parquet",
    "data/raw/parquet/ech_hogares.parquet",
    "data/raw/parquet/censo2021_viviendas.parquet",
    "data/raw/parquet/censo2021_intensidad.parquet",
    "data/raw/parquet/censo_viviendas_2001_2011.parquet",
    "data/raw/parquet/aeat_viviendas_uso.parquet",
    "data/raw/parquet/censo2021_secciones.parquet",
    "data/raw/parquet/rmdvp_inscripciones.parquet",
    "data/raw/parquet/serpavi_municipal.parquet",
    "data/raw/parquet/migracion_flujos.parquet",
    "data/raw/parquet/padron_extranjeros.parquet",
    "data/raw/parquet/padron_extranjeros_origen.parquet",
    "data/raw/parquet/padron_municipios_mad.parquet",
    "data/raw/parquet/censo2011_municipios.parquet",
    "data/raw/parquet/transmisiones.parquet",
    "data/raw/parquet/censo2011_vintage.parquet",
    "data/raw/parquet/censo2011_tenencia.parquet",
    "data/raw/diba_opendata.zip",
    "data/raw/parquet/diba_m19.parquet",
    "data/raw/parquet/diba_m23.parquet",
    "data/raw/parquet/diba_h9a.parquet",
    "data/raw/parquet/diba_h18a.parquet",
    "data/raw/parquet/diba_m11d.parquet",
    "data/raw/parquet/diba_m11e.parquet",
    "data/raw/parquet/diba_m12.parquet",
    "data/raw/parquet/diba_m13.parquet",
    "data/raw/parquet/padron_municipios_bcn.parquet",
    "data/raw/parquet/padron_municipios_vlc.parquet",
    "data/raw/parquet/padron_municipios_sev.parquet",
    "data/raw/parquet/padron_municipios_all.parquet",
]
# Affordability reference dwelling. A single explicit assumption (documented
# in methods §2), not an empirical claim about what households buy.
AFFORD_M2 = 90
# Population splice: Padrón (Revisión) through 2021, ECP from 2022.
# Same reference point (1 January), different methodology — never blended.
POP_SPLICE_YEAR = 2022
# Provinces with no direct valor-tasado rows; filled from their (identical)
# CCAA aggregate and flagged via vt_source.
VT_CCAA_FILL = {
    "28": "Madrid, Comunidad de",
    "30": "Murcia, Región de",
    "31": "Navarra, Comunidad Foral de",
    "33": "Asturias, Principado de",
}


def load_parquet(name: str) -> list[dict]:
    return pq.read_table(str(RAW / "parquet" / name)).to_pylist()


def build_dim(parque: list[dict], padron_prov: list[dict]) -> list[dict]:
    """Canonical provinces from MIVAU codes; names cross-checked vs Padrón."""
    padron_names = {N(r["territorio"]) for r in padron_prov} - {N("Total Nacional")}
    dim, seen = [], set()
    for r in parque:
        if not r["CPRO"]:
            continue
        cpro = r["CPRO"].zfill(2)
        if cpro in seen:
            continue
        seen.add(cpro)
        if N(r["Provincia"]) not in padron_names:
            raise SystemExit(
                f"province name mismatch: MIVAU={r['Provincia']!r} has no Padrón counterpart"
            )
        if cpro not in CPRO_CCAA:
            raise SystemExit(f"CPRO {cpro} missing from CPRO_CCAA map")
        dim.append({"cpro": cpro, "provincia": r["Provincia"], "ccaa": CPRO_CCAA[cpro]})
    if len(dim) != 50:
        raise SystemExit(f"expected 50 provinces, got {len(dim)}")
    dim.append({"cpro": "51+52", "provincia": "Ceuta y Melilla", "ccaa": "Ceuta y Melilla"})
    return dim


def pivot_parque(parque: list[dict]) -> dict[tuple[str, int], dict]:
    out: dict[tuple[str, int], dict] = {}
    for r in parque:
        key = (r["CPRO"].zfill(2) if r["CPRO"] else "51+52", int(r["Año"]))
        cell = out.setdefault(key, {})
        val = int(str(r["Valor"]).replace(".", "").replace(",", ""))
        if r["Tipo_Vivienda"] == "Vivienda_Principal":
            cell["principal"] = val
        elif r["Tipo_Vivienda"] == "Vivienda_No_Principal":
            cell["no_principal"] = val
        elif r["Tipo_Vivienda"] == "Viviendas_Totales":
            cell["total"] = val
        else:
            raise SystemExit(f"unknown Tipo_Vivienda {r['Tipo_Vivienda']!r}")
    for key, cell in out.items():
        if set(cell) != {"principal", "no_principal", "total"}:
            raise SystemExit(f"incomplete parque cell {key}: {cell}")
        if cell["principal"] + cell["no_principal"] != cell["total"]:
            raise SystemExit(f"parque additive check failed {key}: {cell}")
    return out


def padron_by_name(rows: list[dict]) -> dict[tuple[str, int], int]:
    return {(N(r["territorio"]), r["anyo"]): r["poblacion"] for r in rows}


def flat(s: str) -> str:
    """Accent/case/punctuation-insensitive compare for MIVAU name quirks."""
    return "".join(c for c in N(s) if c.isalnum())


def valor_terr_key(r: dict) -> str:
    """Territory key for a MIVAU valor-tasado row (provincial, CCAA or national).

    Shared by the annual and quarterly aggregations so the two cannot key the
    same publisher row differently: P+CPRO for a province, C+name for a CCAA
    total, NACIONAL for the national total, C51+52 for Ceuta y Melilla.
    """
    cpro = (r["CPRO"] or "").strip()
    prov_f, ccaa_f = flat(r["Provincia"]), flat(r["Comunidad_Autónoma"])
    if cpro and cpro != "null":
        return "P" + cpro.zfill(2)
    if (prov_f, ccaa_f) == ("TOTALCCAA", "TOTALNACIONAL"):
        return "NACIONAL"
    if prov_f == "CEUTAYMELILLA":
        return "C51+52"
    if prov_f == "TOTALCCAA":
        return "C" + ccaa_f
    raise SystemExit(f"valor tasado: unclassifiable row {r}")


def annualize_valor(rows: list[dict]) -> dict[tuple[str, int, str], dict]:
    """Mean of published quarters per (territory-key, year, regimen).

    Returns {(key, anyo, regimen): {eur_m2, n_trim}}. Empty Valor =
    unpublished quarter (skipped, counted via n_trim — never zero-filled).
    """
    buckets: dict[tuple[str, int, str], list[float]] = {}
    for r in rows:
        if not (r["Valor"] or "").strip():
            continue
        key = valor_terr_key(r)
        buckets.setdefault((key, int(r["Año"]), r["Régimen"]), []).append(float(r["Valor"]))
    return {k: {"eur_m2": round(sum(v) / len(v), 1), "n_trim": len(v)} for k, v in buckets.items()}


def quarterly_valor(rows: list[dict]) -> list[dict]:
    """One row per published (territory-key, year, quarter, regimen).

    The annual mart averages quarters away; the release the press reports is
    published quarterly, so the claim-audit surface needs the quarter itself.
    Empty Valor = unpublished quarter, kept missing (never zero-filled).
    """
    out: dict[tuple[str, int, int, str], float] = {}
    for r in rows:
        if not (r["Valor"] or "").strip():
            continue
        out[(valor_terr_key(r), int(r["Año"]), int(r["Trimestre"]), r["Régimen"])] = float(
            r["Valor"]
        )
    return [
        {"terr_key": k, "anyo": a, "trimestre": t, "regimen": reg, "eur_m2": v}
        for (k, a, t, reg), v in sorted(out.items())
    ]


def census_0111_anchor_rows(census_rows, cpro_by_prov, cpro_ccaa):
    """Map 2001/2011 census dwelling rows to (cpro, periodo) totals.

    census_rows: raw dicts with 'Provincias', 'Comunidades y Ciudades
    Autónomas', 'Tipo de vivienda', 'Periodo', 'Total' (dot-thousands).
    cpro_by_prov: muni_key(provincia) -> cpro from the mart names.
    cpro_ccaa: cpro -> ccaa (CPRO_CCAA).
    Grain rules: 43 provinces resolve through cpro_by_prov; the 7
    single-province CCAA resolve through their CCAA row; Ceuta + Melilla
    aggregate to '51+52'. Multi-province CCAA rows duplicate their
    provinces and are consistency-checked, never counted.
    Returns [{"cpro", "periodo", "viviendas", "grano"}]. Gaps against
    the mart are computed by the caller. SystemExit on empty/unparsable
    cells, unknown labels, structural drift, or internal inconsistency
    beyond one dwelling (the published file rounds three 2011 CCAA
    aggregates — Aragón, Galicia, País Vasco — by a single dwelling).
    """
    from spanish_housing.muni_names import muni_key as _mk

    def _total(raw, where):
        raw = (raw or "").strip()
        if not re.fullmatch(r"\d{1,3}(\.\d{3})*", raw):
            raise SystemExit(f"censo0111: unparsable Total {raw!r} at {where}")
        return int(raw.replace(".", ""))

    tipos = {r["Tipo de vivienda"] for r in census_rows}
    expected_tipos = {
        "Total viviendas principales (2.1)",
        "Total viviendas no principales (2.2)",
    }
    if tipos != expected_tipos:
        raise SystemExit(f"censo0111: tipo drift {sorted(tipos)}")
    prov_tot, ccaa_tot, nacional = {}, {}, {}
    for r in census_rows:
        try:
            periodo = int(r["Periodo"])
        except (TypeError, ValueError):
            raise SystemExit(f"censo0111: periodo drift {r['Periodo']!r}") from None
        if periodo not in (2001, 2011):
            raise SystemExit(f"censo0111: periodo drift {r['Periodo']!r}")
        where = (r["Provincias"], r["Comunidades y Ciudades Autónomas"], r["Periodo"])
        value = _total(r["Total"], where)
        if r["Provincias"]:
            key = (r["Provincias"], periodo)
            prov_tot[key] = prov_tot.get(key, 0) + value
        elif r["Comunidades y Ciudades Autónomas"]:
            key = (r["Comunidades y Ciudades Autónomas"], periodo)
            ccaa_tot[key] = ccaa_tot.get(key, 0) + value
        else:
            nacional[periodo] = nacional.get(periodo, 0) + value
    if set(nacional) != {2001, 2011}:
        raise SystemExit(f"censo0111: nacional periods {sorted(nacional)}")
    groups: dict[str, list[str]] = {}
    for cpro, ccaa in cpro_ccaa.items():
        groups.setdefault(_mk(ccaa), []).append(cpro)
    singles = {key: cpros[0] for key, cpros in groups.items() if len(cpros) == 1}
    rows = []
    for (label, periodo), value in prov_tot.items():
        cpro = cpro_by_prov.get(_mk(label))
        if cpro is None:
            raise SystemExit(f"censo0111: unmapped provincia {label!r}")
        rows.append({"cpro": cpro, "periodo": periodo, "viviendas": value, "grano": "provincia"})
    covered = {(r["cpro"], r["periodo"]) for r in rows}
    city_tot = {}
    for (label, periodo), value in ccaa_tot.items():
        key = _mk(label)
        if key in singles:
            cpro = singles[key]
            if (cpro, periodo) in covered:
                raise SystemExit(f"censo0111: {label!r} double-counted at both grains")
            covered.add((cpro, periodo))
            rows.append(
                {
                    "cpro": cpro,
                    "periodo": periodo,
                    "viviendas": value,
                    "grano": "ccaa_uniprovincial",
                }
            )
        elif key in ("CEUTA", "MELILLA"):
            city_tot[(key, periodo)] = city_tot.get((key, periodo), 0) + value
        # multi-province CCAA rows: provinces already counted; checked below
    for city in ("CEUTA", "MELILLA"):
        for periodo in (2001, 2011):
            if (city, periodo) not in city_tot:
                raise SystemExit(f"censo0111: missing {city} {periodo}")
    for periodo in (2001, 2011):
        rows.append(
            {
                "cpro": "51+52",
                "periodo": periodo,
                "viviendas": city_tot[("CEUTA", periodo)] + city_tot[("MELILLA", periodo)],
                "grano": "ceuta_melilla",
            }
        )
    valid = set(cpro_by_prov.values()) | {"51+52"}
    for r in rows:
        if r["cpro"] not in valid:
            raise SystemExit(f"censo0111: cpro {r['cpro']} outside the mart")
    prov_ccaa: dict[tuple[str, int], int] = {}
    for r in rows:
        if r["grano"] != "provincia":
            continue
        ccaa = cpro_ccaa.get(r["cpro"])
        if ccaa is None:
            raise SystemExit(f"censo0111: cpro {r['cpro']} has no CCAA")
        key = (_mk(ccaa), r["periodo"])
        prov_ccaa[key] = prov_ccaa.get(key, 0) + r["viviendas"]
    multi = {key for key, cpros in groups.items() if len(cpros) > 1}
    for (label, periodo), value in ccaa_tot.items():
        key = _mk(label)
        if key in singles or key in ("CEUTA", "MELILLA"):
            continue
        if key not in multi:
            raise SystemExit(f"censo0111: unknown CCAA grain {label!r}")
        if abs(value - prov_ccaa.get((key, periodo), 0)) > 1:
            raise SystemExit(f"censo0111: {label!r} {periodo} disagrees with its provinces")
    for periodo in (2001, 2011):
        parts = sum(r["viviendas"] for r in rows if r["periodo"] == periodo)
        if parts != nacional.get(periodo):
            raise SystemExit(
                f"censo0111: nacional mismatch {periodo}: parts={parts} row={nacional.get(periodo)}"
            )
    return rows


# Worst census-vs-parque provincial gap that still builds. Catches
# unit/mapping corruption (orders of magnitude) while tolerating
# census-vs-modelled-series definitional differences (observed worst
# 1.28% Málaga 2001, 0.51% Cáceres 2011). Residual blind spot: a same-CCAA
# swap of two similarly-sized provinces (or a uniform <=2% level bias)
# preserves the CCAA sums and nacional reconciliations and slips under this
# threshold — narrow, since most same-CCAA pairs differ greatly in size.
CENSO_0111_MAX_GAP_PCT = 2.0


def section_ratios(row):
    """Occupancy ratios for one usable census-section row.

    Precondition: validated inputs (counts present, t18_1/t19_1 positive) —
    enforced by the fetch parser and re-asserted by the build block.
    personas/hogares per dwelling are occupancy composition at 2021-01-01,
    never availability; alquiler_share is tenure mix of principal dwellings
    (tenure splits can fall short of principales: unimputed, not missing).
    """
    return {
        "personas_por_vivienda": row["t1_1"] / row["t18_1"],
        "hogares_por_vivienda": row["t21_1"] / row["t18_1"],
        "alquiler_share": row["t20_2"] / row["t19_1"],
    }


def main() -> None:
    man = manifest.load()
    missing, mismatched = manifest.check(man.get("sha256", {}))
    required_missing = [m for m in missing if m in REQUIRED_RAW]
    if required_missing or mismatched:
        raise SystemExit(
            f"refusing to build: missing={required_missing} "
            f"mismatched={mismatched}. Run make fetch first; "
            "never edit data/raw by hand."
        )
    for req in REQUIRED_RAW:
        if req not in man.get("sha256", {}):
            raise SystemExit(f"{req} not pinned in manifest — run make fetch.")

    parque = load_parquet("parque_viviendas.parquet")
    ipv = load_parquet("ipv_ccaa_anual.parquet")
    pad_prov = load_parquet("padron_provincia.parquet")
    censo_anual = {
        (N(r["territorio"]), r["anyo"]): r["poblacion"]
        for r in load_parquet("censo_anual_pob_prov.parquet")
        if r["granularity"] == "provincia"
    }
    censo_anual_ceuta = {
        a: censo_anual.get((N("Ceuta"), a), 0) + censo_anual.get((N("Melilla"), a), 0)
        for a in range(2021, 2026)
    }

    # Base identity: Nacional/General/2025 == 100 (base 2025, full-history rebase).
    base = [
        r
        for r in ipv
        if r["territorio"] == "Nacional" and r["tipo_vivienda"] == "General" and r["anyo"] == 2025
    ]
    if not base or base[0]["indice"] != 100.0:
        raise SystemExit(f"IPV base identity broken: {base} — check methods.md §1")

    dim = build_dim(parque, pad_prov)
    stock = pivot_parque(parque)
    # Census-2011 household totals by provincia (exact; tenencia Total×Total).
    # Uniprovincial CCAA appear as CCAA rows; Ceuta/Melilla separately.
    ten11 = [
        r
        for r in load_parquet("censo2011_tenencia.parquet")
        if r["tamano"] == "Total (tamaño del hogar)"
        and r["tenencia"] == "Total (régimen de tenencia)"
    ]
    mart_prov_by_norm = {N(d["provincia"]): d["provincia"] for d in dim}
    # ECH annual households 2014-2020 (survey, thousands->units at fetch).
    ech: dict[tuple[str, int], int] = {}
    for r in load_parquet("ech_hogares.parquet"):
        key = mart_prov_by_norm.get(N(r["provincia"]))
        if key is None:
            if N(r["provincia"]) not in (N("Ceuta"), N("Melilla")):
                raise SystemExit(f"ECH unknown provincia: {r['provincia']!r}")
            key = r["provincia"]  # aggregated to 51+52 at use, like ECP
        ech[(key, r["anyo"])] = r["hogares"]
    ech_years = sorted({a for (_p, a) in ech})
    print(f"ECH hogares: {len(ech)} cells, {ech_years[0]}-{ech_years[-1]}")
    sole_prov = {}
    for d in dim:
        sole_prov.setdefault(d["ccaa"], []).append(d["provincia"])
    sole_prov = {c: ps[0] for c, ps in sole_prov.items() if len(ps) == 1}
    hog2011: dict[str, int] = {}
    for r in ten11:
        if r["provincia"] not in ("", "Total Nacional"):
            key = mart_prov_by_norm.get(N(r["provincia"]))
            if key is None:
                raise SystemExit(f"censo2011 hogares unknown provincia: {r['provincia']!r}")
            hog2011[key] = r["hogares"]
        elif r["ccaa"] in ("Ceuta", "Melilla"):
            hog2011["Ceuta y Melilla"] = hog2011.get("Ceuta y Melilla", 0) + r["hogares"]
        elif r["ccaa"]:
            # CCAA aggregate row: keep only for uniprovincial CCAA
            # (multi-province aggregates would double-count provincias).
            match = [c for c in sole_prov if N(c) == N(r["ccaa"])]
            if match:
                hog2011[sole_prov[match[0]]] = r["hogares"]
    need_hog = {d["provincia"] for d in dim}
    if set(hog2011) != need_hog:
        raise SystemExit(f"censo2011 hogares coverage gap: {need_hog - set(hog2011)}")
    # Proxy validation: principales-as-households, worst 2011 disagreement.
    gaps = [
        abs(hog2011[d["provincia"]] - stock[(d["cpro"], 2011)]["principal"])
        / stock[(d["cpro"], 2011)]["principal"]
        for d in dim
    ]
    proxy_tol = round(max(gaps) * 100, 2)
    print(f"censo2011 hogares: 51 provincias exact; principales-proxy worst gap {proxy_tol}%")
    pob = padron_by_name(pad_prov)
    ceuta = {
        a: pob.get((N("Ceuta"), a), 0) + pob.get((N("Melilla"), a), 0) for a in range(1996, 2022)
    }
    pad_ccaa = padron_by_name(load_parquet("padron_ccaa.parquet"))
    ecp_pob = {
        (N(r["territorio"]), r["anyo"]): r["poblacion"]
        for r in load_parquet("ecp_pob_ccaa.parquet")
    }

    # Household sizes 1/2/3/4+ must sum to Total (additive guard, like parque).
    def pivot_hog(fname: str) -> tuple[dict, dict]:
        cells: dict[tuple[str, int], dict] = {}
        for r in load_parquet(fname):
            cells.setdefault((N(r["territorio"]), r["anyo"]), {})[r["tamano"]] = r["hogares"]
        bad = {
            k: v
            for k, v in cells.items()
            if set(v) != {"Total", "1", "2", "3", "4 y más"}
            or v["1"] + v["2"] + v["3"] + v["4 y más"] != v["Total"]
        }
        if bad:
            raise SystemExit(f"hogares size additive check failed: {dict(list(bad.items())[:3])}")
        totals = {k: v["Total"] for k, v in cells.items()}
        sizes = {
            k: {"1": v["1"], "2": v["2"], "3": v["3"], "4p": v["4 y más"]} for k, v in cells.items()
        }
        return totals, sizes

    hog_ccaa, hog_ccaa_sz = pivot_hog("ecp_hog_ccaa.parquet")
    hog_prov, hog_prov_sz = pivot_hog("ecp_hog_prov.parquet")
    edad_2034 = {
        (N(r["territorio"]), r["anyo"]): r["poblacion"]
        for r in load_parquet("ecp_edad_ccaa.parquet")
        if r["banda"] == "20-34"
    }
    for ccaa in {d["ccaa"] for d in dim} - {"Ceuta y Melilla"}:
        if (N(ccaa), 2025) not in edad_2034:
            raise SystemExit(f"edad 20-34 missing for {ccaa}")
    if (N("Total Nacional"), 2025) not in edad_2034:
        raise SystemExit("edad 20-34 missing for Total Nacional")
    # ECP names must cover every CCAA (+ Ceuta/Melilla separately) and province.
    ecp_ccaa_names = {t for (t, _a) in ecp_pob} - {N("Total Nacional")}
    need_ccaa = {N(c) for c in {d["ccaa"] for d in dim} - {"Ceuta y Melilla"}}
    need_ccaa |= {N("Ceuta"), N("Melilla")}
    if need_ccaa - ecp_ccaa_names:
        raise SystemExit(f"ECP missing CCAA: {need_ccaa - ecp_ccaa_names}")
    need_prov = {N(d["provincia"]) for d in dim if d["cpro"] != "51+52"}
    need_prov |= {N("Ceuta"), N("Melilla")}
    if need_prov - {t for (t, _a) in hog_prov}:
        raise SystemExit(
            f"ECP hogares missing provinces: {need_prov - {t for (t, _a) in hog_prov}}"
        )
    # Overlap diagnostic: ECP Jan-2021 vs Padrón 2021 (same reference point).
    overlap = {}
    for (terr, anyo), v_ecp in ecp_pob.items():
        if anyo != 2021:
            continue
        v_pad = pad_ccaa.get((terr, anyo))
        if v_pad:
            overlap[terr] = round((v_ecp - v_pad) / v_pad * 100, 3)
    print(f"pop seam 2021, ECP-vs-Padrón % (ccaa): {overlap}")
    # Overlap diagnostic: Censo Anual 2021 vs Padrón 2021, per province.
    # Guards the provincia-mart 2021 seam (added 2026-10-06 after
    # independent review asked for build-time per-province seam evidence).
    prov_overlap = {}
    for (terr, anyo), v_ca in censo_anual.items():
        if anyo != 2021:
            continue
        v_pad = pob.get((terr, anyo))
        if v_pad:
            prov_overlap[terr] = round((v_ca - v_pad) / v_pad * 100, 3)
    worst_prov = (
        max(prov_overlap.items(), key=lambda kv: abs(kv[1])) if prov_overlap else (None, None)
    )
    print(f"pop seam 2021, censo-anual-vs-padrón % (prov): n={len(prov_overlap)}")
    print(f"  worst={worst_prov}")

    def ccaa_pop(ccaa: str, anyo: int) -> tuple[int | None, str]:
        if anyo < POP_SPLICE_YEAR:
            return pad_ccaa.get((N(ccaa), anyo)), "padron"
        if ccaa == "Ceuta y Melilla":
            v = ecp_pob.get((N("Ceuta"), anyo), 0) + ecp_pob.get((N("Melilla"), anyo), 0)
            return (v or None), "ecp"
        if ccaa == "Nacional":
            return ecp_pob.get((N("Total Nacional"), anyo)), "ecp"
        return ecp_pob.get((N(ccaa), anyo)), "ecp"

    def ccaa_hog(ccaa: str, anyo: int) -> int | None:
        if ccaa == "Ceuta y Melilla":
            v = hog_ccaa.get((N("Ceuta"), anyo), 0) + hog_ccaa.get((N("Melilla"), anyo), 0)
            return v or None
        if ccaa == "Nacional":
            return hog_ccaa.get((N("Total Nacional"), anyo))
        return hog_ccaa.get((N(ccaa), anyo))

    def ccaa_hog1(ccaa: str, anyo: int) -> int | None:
        if ccaa == "Ceuta y Melilla":
            v = hog_ccaa_sz.get((N("Ceuta"), anyo), {}).get("1", 0) + hog_ccaa_sz.get(
                (N("Melilla"), anyo), {}
            ).get("1", 0)
            return v or None
        if ccaa == "Nacional":
            return hog_ccaa_sz.get((N("Total Nacional"), anyo), {}).get("1")
        return hog_ccaa_sz.get((N(ccaa), anyo), {}).get("1")

    vt = annualize_valor(load_parquet("valor_tasado.parquet"))
    vt_quarterly = quarterly_valor(load_parquet("valor_tasado.parquet"))
    renta = {
        (N(r["territorio"]), r["renta_anyo"]): r["renta_eur"]
        for r in load_parquet("renta_hogar_ccaa.parquet")
        if r["indicador"] == "neta"
    }
    # ECV names 'Total Nacional' where marts say 'Nacional'.
    renta_terrs = {t for (t, _a) in renta}
    need_renta = {N(d["ccaa"]) for d in dim} - {N("Ceuta y Melilla")} | {N("Total Nacional")}
    if need_renta - renta_terrs:
        raise SystemExit(f"renta missing CCAA: {need_renta - renta_terrs}")

    # Transactions (registrars, 2007-). Additive guard: nueva + usada == total.
    trx: dict[tuple[str, int], dict] = {}
    for r in load_parquet("transmisiones.parquet"):
        trx.setdefault((N(r["territorio"]), r["grain"], r["anyo"]), {})[r["categoria"]] = r[
            "transacciones"
        ]
    trx_bad = {
        k: v
        for k, v in trx.items()
        if set(v) != {"total", "nueva", "usada", "libre", "protegida"}
        or v["nueva"] + v["usada"] != v["total"]
    }
    if trx_bad:
        raise SystemExit(f"transmisiones additive check failed: {dict(list(trx_bad.items())[:3])}")

    def trx_triple(grain: str, terr: str, anyo: int) -> tuple[float | None, float | None]:
        cell = trx.get((N(terr), grain, anyo), {})
        tot, nue = cell.get("total"), cell.get("nueva")
        if not tot or nue is None:
            return None, None
        return tot, round(nue / tot, 4)

    def ccaa_renta(ccaa: str, anyo: int) -> float | None:
        key = N("Total Nacional") if ccaa == "Nacional" else N(ccaa)
        return renta.get((key, anyo))

    # Tourist dwellings (VTE, December snapshot). Uniprovincial names already
    # deduped at fetch (identical values asserted).
    tur = {
        (N(r["territorio"]), r["anyo"]): r["viv_turisticas"]
        for r in load_parquet("turisticas_counts.parquet")
    }

    def tur_share(
        no_princ: int | None, terr_key: str, anyo: int
    ) -> tuple[int | None, float | None]:
        v = tur.get((N(terr_key), anyo))
        if v is None or not no_princ:
            return None, None
        return v, round(v / no_princ, 4)

    # Mortgages on dwellings (HPT). Complete (12-month) years only; importe
    # unit is thousands of euros (ticket 2006 ~= EUR 140k — sanity-checked).
    hip_ccaa: dict[tuple[str, int], dict] = {}
    for r in load_parquet("hipotecas_ccaa.parquet"):
        if r["n_months"] != 12:
            continue
        cell = hip_ccaa.setdefault((N(r["territorio"]), r["anyo"]), {})
        cell[r["medida"]] = r["valor"]
    hip_prov: dict[tuple[str, int], dict] = {}
    for r in load_parquet("hipotecas_prov.parquet"):
        if r["n_months"] != 12:
            continue
        cell = hip_prov.setdefault((N(r["territorio"]), r["anyo"]), {})
        cell[r["medida"]] = r["valor"]

    def hip_pair(
        store: dict[tuple[str, int], dict], terr: str, anyo: int
    ) -> tuple[float | None, float | None]:
        cell = store.get((N(terr), anyo), {})
        num = cell.get("Número de hipotecas")
        imp = cell.get("Importe de hipotecas")
        if not num or not imp:
            return None, None
        return num, round(imp / num, 1)

    def ccaa_hip(ccaa: str, anyo: int) -> tuple[float | None, float | None]:
        terr = "Total Nacional" if ccaa == "Nacional" else ccaa
        return hip_pair(hip_ccaa, terr, anyo)

    def prov_valor(cpro: str, anyo: int) -> tuple[float | None, int | None, str | None]:
        cell = vt.get(("P" + cpro, anyo, "Libre"))
        if cell:
            return cell["eur_m2"], cell["n_trim"], "prov_direct"
        if cpro == "51+52":
            cell = vt.get(("C51+52", anyo, "Libre"))
            if cell:
                return cell["eur_m2"], cell["n_trim"], "ccaa_direct"
            return None, None, None
        fill_ccaa = VT_CCAA_FILL.get(cpro)
        if fill_ccaa:
            cell = vt.get(("C" + flat(fill_ccaa), anyo, "Libre"))
            if cell:
                return cell["eur_m2"], cell["n_trim"], "ccaa_fill"
        return None, None, None

    def ccaa_valor(
        ccaa: str, anyo: int, provs: list[dict]
    ) -> tuple[float | None, int | None, str | None]:
        if ccaa == "Nacional":
            cell = vt.get(("NACIONAL", anyo, "Libre"))
            return (cell["eur_m2"], cell["n_trim"], "ccaa_direct") if cell else (None, None, None)
        cell = vt.get(("C" + flat(ccaa), anyo, "Libre"))
        if cell:
            return cell["eur_m2"], cell["n_trim"], "ccaa_direct"
        # Single-province CCAA without an aggregate row: identical geography.
        if len(provs) == 1:
            cell = vt.get(("P" + provs[0]["cpro"], anyo, "Libre"))
            if cell:
                return cell["eur_m2"], cell["n_trim"], "prov_fill"
        return None, None, None

    prov_rows = []
    for d in dim:
        for anyo in range(2001, 2026):  # parque ∩ (padrón → censo anual provincial)
            if anyo < POP_SPLICE_YEAR:
                pop = ceuta[anyo] if d["cpro"] == "51+52" else pob.get((N(d["provincia"]), anyo))
                pop_src = "padron"
            else:
                pop = (
                    censo_anual_ceuta[anyo]
                    if d["cpro"] == "51+52"
                    else censo_anual.get((N(d["provincia"]), anyo))
                )
                pop_src = "censo_anual"
            cell = stock.get((d["cpro"], anyo))
            if pop is None or cell is None:
                continue  # recorded in coverage report, not silently zero
            if d["cpro"] == "51+52":
                hogar = (hog_prov.get((N("Ceuta"), anyo), 0) or 0) + (
                    hog_prov.get((N("Melilla"), anyo), 0) or 0
                ) or None
            else:
                hogar = hog_prov.get((N(d["provincia"]), anyo))
            if anyo == 2011:
                # Exact census households (tenencia totals); ECP starts 2021.
                hogar = hog2011[d["provincia"]]
            elif 2014 <= anyo <= 2020:
                # ECH annual survey; Ceuta y Melilla aggregated like ECP.
                if d["cpro"] == "51+52":
                    hogar = (ech.get(("Ceuta", anyo), 0) or 0) + (
                        ech.get(("Melilla", anyo), 0) or 0
                    ) or None
                else:
                    hogar = ech.get((d["provincia"], anyo))
            eur_m2, eur_trim, vt_src = prov_valor(d["cpro"], anyo)
            if d["cpro"] == "51+52":
                _t1 = trx.get((N("Ceuta"), "provincia", anyo), {})
                _t2 = trx.get((N("Melilla"), "provincia", anyo), {})
                if _t1.get("total") and _t2.get("total"):
                    _tt = _t1["total"] + _t2["total"]
                    trx_p = (_tt, round((_t1["nueva"] + _t2["nueva"]) / _tt, 4))
                else:
                    trx_p = (None, None)
            else:
                trx_p = trx_triple("provincia", d["provincia"], anyo)
            if d["cpro"] == "51+52":
                t1 = tur.get((N("Ceuta"), anyo), 0) or 0
                t2 = tur.get((N("Melilla"), anyo), 0) or 0
                tur_v = t1 + t2 or None
                tur_s = round((t1 + t2) / cell["no_principal"], 4) if tur_v else None
            else:
                tur_v, tur_s = tur_share(cell["no_principal"], d["provincia"], anyo)
            if d["cpro"] == "51+52":
                n1, t1 = hip_pair(hip_prov, "Ceuta", anyo)
                n2, t2 = hip_pair(hip_prov, "Melilla", anyo)
                if n1 and n2:
                    hip_num = n1 + n2
                    hip_ticket = round((t1 * n1 + t2 * n2) / hip_num, 1)
                else:
                    hip_num, hip_ticket = None, None
            else:
                hip_num, hip_ticket = hip_pair(hip_prov, d["provincia"], anyo)
            prov_rows.append(
                {
                    "cpro": d["cpro"],
                    "provincia": d["provincia"],
                    "ccaa": d["ccaa"],
                    "anyo": anyo,
                    "viviendas_total": cell["total"],
                    "viviendas_principales": cell["principal"],
                    "viviendas_no_principales": cell["no_principal"],
                    "poblacion": pop,
                    "pop_source": pop_src,
                    "hogares": hogar,
                    "hogares_2001_proxy": (cell["principal"] if anyo == 2001 else None),
                    "viv_por_1000_hab": round(cell["total"] / pop * 1000, 2),
                    "share_no_principal": round(cell["no_principal"] / cell["total"], 4),
                    "viv_por_hogar": round(cell["total"] / hogar, 3) if hogar else None,
                    "viv_por_hogar_2001_proxy": (
                        round(cell["total"] / cell["principal"], 3) if anyo == 2001 else None
                    ),
                    "eur_m2_libre": eur_m2,
                    "eur_m2_n_trim": eur_trim,
                    "vt_source": vt_src,
                    "hip_viv_num": hip_num,
                    "hip_ticket_miles": hip_ticket,
                    "trx_total": trx_p[0],
                    "share_nueva": trx_p[1],
                    "viv_turisticas": tur_v,
                    "share_turistica_no_princ": tur_s,
                }
            )
    prov_rows.sort(key=lambda r: (r["cpro"], r["anyo"]))

    # Cross-mart coherence: provincial Censo Anual sums must equal the ECP
    # national total used in the CCAA mart (same register-based series).
    ecp_national = {
        r["anyo"]: r["poblacion"]
        for r in load_parquet("ecp_pob_ccaa.parquet")
        if r["territorio"] == "Total Nacional"
    }
    for anyo in range(POP_SPLICE_YEAR, 2026):
        prov_sum = sum(
            r["poblacion"]
            for r in prov_rows
            if r["anyo"] == anyo and r["pop_source"] == "censo_anual"
        )
        ecp_n = ecp_national.get(anyo)
        if ecp_n and prov_sum != ecp_n:
            raise SystemExit(f"censo-anual sum {prov_sum:,} != ECP national {ecp_n:,} for {anyo}")

    # CCAA mart: aggregate counts, take IPV from INE rows (never averaged).
    ipv_cell = {(r["territorio"], r["anyo"], r["tipo_vivienda"]): r["indice"] for r in ipv}
    ccaa_names = sorted({d["ccaa"] for d in dim} - {"Ceuta y Melilla"})
    ccaa_rows = []
    for ccaa in ccaa_names + ["Nacional"]:
        provs = [d for d in dim] if ccaa == "Nacional" else [d for d in dim if d["ccaa"] == ccaa]
        for anyo in range(2007, 2026):  # IPV ∩ (padrón + ECP)
            cells = [stock.get((p["cpro"], anyo)) for p in provs]
            if any(c is None for c in cells):
                continue
            if ccaa == "Nacional":
                if anyo < POP_SPLICE_YEAR:
                    pops = [
                        ceuta[anyo] if p["cpro"] == "51+52" else pob.get((N(p["provincia"]), anyo))
                        for p in provs
                    ]
                    if any(p is None for p in pops):
                        continue
                    pop, source = sum(pops), "padron"
                else:
                    pop = ecp_pob.get((N("Total Nacional"), anyo))
                    source = "ecp"
                    if pop is None:
                        continue
            else:
                pop, source = ccaa_pop(ccaa, anyo)
            if pop is None:
                continue
            tot = sum(c["total"] for c in cells)
            hogar = ccaa_hog(ccaa, anyo)
            if anyo == 2011:
                # Exact census households summed over member provinces.
                hogar = sum(hog2011[p["provincia"]] for p in provs)
            elif 2014 <= anyo <= 2020:
                # ECH summed over member provinces (counts sum legitimately).
                vals = [
                    ech.get(("Ceuta", anyo), 0) + ech.get(("Melilla", anyo), 0)
                    if p["cpro"] == "51+52"
                    else ech.get((p["provincia"], anyo))
                    for p in provs
                ]
                hogar = sum(vals) if all(vals) else None
            trx_t, trx_n = trx_triple(
                "nacional" if ccaa == "Nacional" else "ccaa",
                "Total Nacional" if ccaa == "Nacional" else ccaa,
                anyo,
            )
            no_princ = sum(c["no_principal"] for c in cells)
            terr_t = "Total Nacional" if ccaa == "Nacional" else ccaa
            tur_v, tur_s = tur_share(no_princ, terr_t, anyo)
            ipv_key = ccaa if ccaa != "Nacional" else "Nacional"
            eur_m2, eur_trim, eur_src = ccaa_valor(ccaa, anyo, provs)
            hip_nc, hip_tc = ccaa_hip(ccaa, anyo)
            ccaa_rows.append(
                {
                    "ccaa": ccaa,
                    "anyo": anyo,
                    "viviendas_total": tot,
                    "viviendas_principales": sum(c["principal"] for c in cells),
                    "viviendas_no_principales": sum(c["no_principal"] for c in cells),
                    "poblacion": pop,
                    "pop_source": source,
                    "hogares": hogar,
                    "hogares_2001_proxy": (
                        sum(c["principal"] for c in cells) if anyo == 2001 else None
                    ),
                    "hog_1persona": (h1 := ccaa_hog1(ccaa, anyo)),
                    "share_1persona": round(h1 / hogar, 4) if hogar and h1 else None,
                    "viv_por_1000_hab": round(tot / pop * 1000, 2),
                    "viv_por_hogar": round(tot / hogar, 3) if hogar else None,
                    "eur_m2_libre": eur_m2,
                    "eur_m2_n_trim": eur_trim,
                    "vt_source": eur_src,
                    "hip_viv_num": hip_nc,
                    "hip_ticket_miles": hip_tc,
                    "trx_total": trx_t,
                    "share_nueva": trx_n,
                    "viv_turisticas": tur_v,
                    "share_turistica_no_princ": tur_s,
                    "renta_hogar_neta": (renta_v := ccaa_renta(ccaa, anyo)),
                    "afford_90m2_years": (
                        round(eur_m2 * AFFORD_M2 / renta_v, 2) if eur_m2 and renta_v else None
                    ),
                    "pob_20_34": (
                        y2034 := edad_2034.get(
                            (N("Total Nacional") if ccaa == "Nacional" else N(ccaa), anyo)
                        )
                    ),
                    "share_20_34": round(y2034 / pop, 4) if y2034 else None,
                    "ipv_general": ipv_cell.get((ipv_key, anyo, "General")),
                    "ipv_nueva": ipv_cell.get((ipv_key, anyo, "Vivienda nueva")),
                    "ipv_segunda_mano": ipv_cell.get((ipv_key, anyo, "Vivienda segunda mano")),
                }
            )

    missing_ipv = [r for r in ccaa_rows if r["ipv_general"] is None]
    if missing_ipv:
        print(
            f"note: {len(missing_ipv)} CCAA-year cells without IPV "
            f"(years: {sorted({r['anyo'] for r in missing_ipv})}) — "
            "kept with NULL ipv, see coverage report"
        )

    # Cross-check: valor-tasado Libre trend vs IPV trend (Nacional, YoY %).
    nat = sorted(
        (r for r in ccaa_rows if r["ccaa"] == "Nacional" and r["eur_m2_libre"]),
        key=lambda r: r["anyo"],
    )
    vt_yoy, ipv_yoy = [], []
    for a, b in zip(nat, nat[1:], strict=False):  # consecutive pairs: lengths differ by design
        if b["anyo"] == a["anyo"] + 1 and a["ipv_general"] and b["ipv_general"]:
            vt_yoy.append((b["eur_m2_libre"] - a["eur_m2_libre"]) / a["eur_m2_libre"] * 100)
            ipv_yoy.append((b["ipv_general"] - a["ipv_general"]) / a["ipv_general"] * 100)
    vt_ipv_corr = None
    if len(vt_yoy) > 3:
        n = len(vt_yoy)
        mx, my = sum(vt_yoy) / n, sum(ipv_yoy) / n
        cov = sum((x - mx) * (y - my) for x, y in zip(vt_yoy, ipv_yoy, strict=True))
        vx = sum((x - mx) ** 2 for x in vt_yoy) ** 0.5
        vy = sum((y - my) ** 2 for y in ipv_yoy) ** 0.5
        vt_ipv_corr = round(cov / (vx * vy), 3) if vx and vy else None
    print(f"valor-vs-IPV Nacional YoY correlation ({len(vt_yoy)} years): {vt_ipv_corr}")

    vt_annual = [{"terr_key": k[0], "anyo": k[1], "regimen": k[2], **v} for k, v in vt.items()]
    rates: dict[int, dict] = {}
    for r in load_parquet("hipotecas_rates.parquet"):
        if r["n_months"] != 12:
            continue
        rates.setdefault(r["anyo"], {})[r["medida"]] = r["valor"]
    rates_rows = [
        {"anyo": a, **{k.lower(): v for k, v in m.items()}} for a, m in sorted(rates.items())
    ]
    con = duckdb.connect(str(MARTS_DB))
    con.register("prov_df", pa.Table.from_pylist(prov_rows))
    con.register("ccaa_df", pa.Table.from_pylist(ccaa_rows))
    con.register("dim_df", pa.Table.from_pylist(dim))
    con.register("vt_df", pa.Table.from_pylist(vt_annual))
    con.register("vtq_df", pa.Table.from_pylist(vt_quarterly))
    con.execute("CREATE OR REPLACE TABLE mart_provincia_anual AS SELECT * FROM prov_df")
    con.execute("CREATE OR REPLACE TABLE mart_ccaa_anual AS SELECT * FROM ccaa_df")
    con.execute("CREATE OR REPLACE TABLE dim_territorio AS SELECT * FROM dim_df")
    con.execute("CREATE OR REPLACE TABLE valor_tasado_anual AS SELECT * FROM vt_df")
    con.execute("CREATE OR REPLACE TABLE valor_tasado_trimestral AS SELECT * FROM vtq_df")
    con.register("rates_df", pa.Table.from_pylist(rates_rows))
    con.execute("CREATE OR REPLACE TABLE tipos_hipoteca_nacional AS SELECT * FROM rates_df")
    ipc_buckets: dict[tuple[str, int], list[float]] = {}
    for r in load_parquet("ipc_ccaa.parquet"):
        ipc_buckets.setdefault((r["territorio"], r["anyo"]), []).append(r["ipc"])
    ipc_rows = [
        {"territorio": t, "anyo": a, "ipc": round(sum(v) / len(v), 3), "n_months": len(v)}
        for (t, a), v in sorted(ipc_buckets.items())
    ]
    con.register("ipc_df", pa.Table.from_pylist(ipc_rows))
    con.execute("CREATE OR REPLACE TABLE ipc_anual AS SELECT * FROM ipc_df")
    mun = [
        {
            "codigo": r["Código territorio"],
            "municipio": r["Territorio"],
            "anyo": int(r["Año"]),
            "eur_m2": float(r["Valor"]),
        }
        for r in load_parquet("valor_municipal_madrid.parquet")
    ]
    con.register("mun_df", pa.Table.from_pylist(mun))
    con.execute("CREATE OR REPLACE TABLE valor_municipal_madrid AS SELECT * FROM mun_df")
    # Madrid barrios: registry declared prices (Banco de datos export).
    # Straight mirror of the fetched cube — no join partner exists at
    # barrio grain (Padrón municipal is city-level). Suppressed cells
    # (<15 cases) stay null; a literal 0.0 is passed through untouched
    # (Aeropuerto 2025 reads 0.0 upstream — degenerate cell, not our call).
    bar_rows = [
        {
            "distrito": r["distrito"],
            "barrio": r["barrio"],
            "anyo": r["anyo"],
            "tipo": r["tipo"],
            "eur_m2": r["eur_m2"],
        }
        for r in load_parquet("barrios_madrid.parquet")
    ]
    if {r["tipo"] for r in bar_rows} != {"Total", "Nuevas", "Usadas"}:
        raise SystemExit("barrio vivienda types changed upstream")
    con.register("bar_df", pa.Table.from_pylist(bar_rows))
    con.execute("CREATE OR REPLACE TABLE barrios_madrid AS SELECT * FROM bar_df")
    # Sevilla SIM/IPRA barrio rents: official ArcGIS layer (AVRA fianzas).
    # Annual labels represent rolling three-year windows; preserve them as
    # published and do not splice to SERPAVI or offer-price series.
    sev_bar_rows = [
        {
            "idg": r["idg"],
            "id_distrito": r["id_distrito"],
            "distrito": r["distrito"],
            "id_barrio": r["id_barrio"],
            "barrio": r["barrio"],
            "anyo": r["anyo"],
            "ipra_eur_m2": r["ipra_eur_m2"],
        }
        for r in load_parquet("barrios_sevilla_ipra.parquet")
    ]
    if len({r["idg"] for r in sev_bar_rows}) != 108:
        raise SystemExit("Sevilla IPRA barrio count changed")
    con.register("sev_bar_df", pa.Table.from_pylist(sev_bar_rows))
    con.execute("CREATE OR REPLACE TABLE barrios_sevilla AS SELECT * FROM sev_bar_df")
    sev_compra_rows = [
        {
            "idg": r["idg"],
            "id_distrito": r["id_distrito"],
            "distrito": r["distrito"],
            "id_barrio": r["id_barrio"],
            "barrio": r["barrio"],
            "compra_colectiva_eur_m2": r["compra_colectiva_eur_m2"],
            "compra_unifamiliar_eur_m2": r["compra_unifamiliar_eur_m2"],
        }
        for r in load_parquet("barrios_sevilla_compra.parquet")
    ]
    if len({r["idg"] for r in sev_compra_rows}) != 108:
        raise SystemExit("Sevilla SIM purchase barrio count changed")
    con.register("sev_compra_df", pa.Table.from_pylist(sev_compra_rows))
    con.execute("CREATE OR REPLACE TABLE barrios_sevilla_compra AS SELECT * FROM sev_compra_df")
    sev_oferta_rows = [
        {
            "provider": r["provider"],
            "zona": r["zona"],
            "anyo": r["anyo"],
            "mes": r["mes"],
            "precio_oferta_eur_m2": r["precio_oferta_eur_m2"],
        }
        for r in load_parquet("sevilla_oferta_zona_2024.parquet")
    ]
    if {r["anyo"] for r in sev_oferta_rows} != {2024}:
        raise SystemExit("Sevilla yearbook offer-price year changed")
    if len(sev_oferta_rows) != 336:
        raise SystemExit("Sevilla yearbook offer-price coverage changed")
    con.register("sev_oferta_df", pa.Table.from_pylist(sev_oferta_rows))
    con.execute("CREATE OR REPLACE TABLE sevilla_oferta_zona AS SELECT * FROM sev_oferta_df")
    sev_pob_hog_rows = load_parquet("sevilla_sim_pob_hog.parquet")
    if len(sev_pob_hog_rows) != 756 or {r["anyo"] for r in sev_pob_hog_rows} != set(
        range(2015, 2022)
    ):
        raise SystemExit("Sevilla SIM population/household coverage changed")
    con.register("sev_pob_hog_df", pa.Table.from_pylist(sev_pob_hog_rows))
    con.execute(
        "CREATE OR REPLACE TABLE sevilla_sim_poblacion_hogares AS SELECT * FROM sev_pob_hog_df"
    )
    sev_vivienda_rows = load_parquet("sevilla_sim_vivienda.parquet")
    sev_turismo_rows = load_parquet("sevilla_sim_turismo.parquet")
    for label, rows in (("housing", sev_vivienda_rows), ("tourism", sev_turismo_rows)):
        if len(rows) != 108 or len({r["idg"] for r in rows}) != 108:
            raise SystemExit(f"Sevilla SIM {label} barrio count changed")
    con.register("sev_vivienda_df", pa.Table.from_pylist(sev_vivienda_rows))
    con.register("sev_turismo_df", pa.Table.from_pylist(sev_turismo_rows))
    con.execute("CREATE OR REPLACE TABLE sevilla_sim_vivienda AS SELECT * FROM sev_vivienda_df")
    con.execute("CREATE OR REPLACE TABLE sevilla_sim_turismo AS SELECT * FROM sev_turismo_df")
    bcn_anual_rows = load_parquet("barrios_bcn_lloguer_anual.parquet")
    if len(bcn_anual_rows) != 2184 or {r["anyo"] for r in bcn_anual_rows} != set(range(2000, 2026)):
        raise SystemExit("Barcelona INCASÒL annual coverage changed")
    if {r["codi"] for r in bcn_anual_rows if r["ambit"] == "barri"} != {
        f"B{i:02d}" for i in range(1, 74)
    }:
        raise SystemExit("Barcelona INCASÒL barri code set changed")
    con.register("bcn_anual_df", pa.Table.from_pylist(bcn_anual_rows))
    con.execute("CREATE OR REPLACE TABLE barrios_bcn_lloguer_anual AS SELECT * FROM bcn_anual_df")
    bcn_trim_rows = load_parquet("barrios_bcn_lloguer_trimestral.parquet")
    if len(bcn_trim_rows) != 4984:
        raise SystemExit("Barcelona INCASÒL quarterly coverage changed")
    con.register("bcn_trim_df", pa.Table.from_pylist(bcn_trim_rows))
    con.execute(
        "CREATE OR REPLACE TABLE barrios_bcn_lloguer_trimestral AS SELECT * FROM bcn_trim_df"
    )
    bcn_compra_rows = load_parquet("barrios_bcn_compraventes.parquet")
    if len(bcn_compra_rows) != 2520 or {r["anyo"] for r in bcn_compra_rows} != {
        2018,
        2019,
        2021,
        2022,
        2023,
        2024,
        2025,
        2026,
    }:
        raise SystemExit("Barcelona compravendes coverage changed")
    if {r["codi"] for r in bcn_compra_rows if r["ambit"] == "barri"} != {
        f"B{i:02d}" for i in range(1, 74)
    }:
        raise SystemExit("Barcelona compravendes barri code set changed")
    con.register("bcn_compra_df", pa.Table.from_pylist(bcn_compra_rows))
    con.execute("CREATE OR REPLACE TABLE barrios_bcn_compraventes AS SELECT * FROM bcn_compra_df")
    serp_dist_rows = load_parquet("serpavi_distritos.parquet")
    if len(serp_dist_rows) != 1099206 or len({r["distrito"] for r in serp_dist_rows}) != 9680:
        raise SystemExit("SERPAVI district coverage changed")
    con.register("serp_dist_df", pa.Table.from_pylist(serp_dist_rows))
    con.execute("CREATE OR REPLACE TABLE serpavi_distritos AS SELECT * FROM serp_dist_df")
    desah_rows = load_parquet("desahucios_provincia.parquet")
    if len(desah_rows) != 3850 or len({r["provincia"] for r in desah_rows}) != 50:
        raise SystemExit("CGPJ launch coverage changed")
    con.register("desah_df", pa.Table.from_pylist(desah_rows))
    con.execute("CREATE OR REPLACE TABLE desahucios_provincia AS SELECT * FROM desah_df")
    serp_prov_rows = load_parquet("serpavi_provincial.parquet")
    if len(serp_prov_rows) != 13620 or len({r["provincia"] for r in serp_prov_rows}) != 52:
        raise SystemExit("SERPAVI provincial coverage changed")
    con.register("serp_prov_df", pa.Table.from_pylist(serp_prov_rows))
    con.execute("CREATE OR REPLACE TABLE serpavi_provincial AS SELECT * FROM serp_prov_df")
    pad_mun = {
        (N(r["territorio"]), r["anyo"]): r["poblacion"]
        for r in load_parquet("padron_municipios_mad.parquet")
    }
    # Valor ↔ padrón name aliases (verified 2026-10-06, fail loudly on more).
    MUNI_ALIAS = {
        N("Madrid"): N("Madrid (ciudad)"),
        N("Rozas de Madrid (Las)"): N("Rozas de Madrid, Las"),
    }
    muni_rows, muni_unmapped = [], []
    for r in load_parquet("valor_municipal_madrid.parquet"):
        key = MUNI_ALIAS.get(N(r["Territorio"]), N(r["Territorio"]))
        pop = pad_mun.get((key, int(r["Año"])))
        if pop is None:
            muni_unmapped.append(r["Territorio"])
            continue
        muni_rows.append(
            {
                "municipio": r["Territorio"],
                "anyo": int(r["Año"]),
                "eur_m2": float(r["Valor"]),
                "poblacion": pop,
            }
        )
    if muni_unmapped:
        raise SystemExit(f"municipal pop unmapped: {sorted(set(muni_unmapped))}")
    con.register("muni_df", pa.Table.from_pylist(muni_rows))
    con.execute("CREATE OR REPLACE TABLE muni_madrid AS SELECT * FROM muni_df")
    # Barcelona metro join: DIBA indicators (all keyed by municipio+year) +
    # Padrón municipal. Name match is flat()-exact; 'Barcelona' is the city
    # in DIBA (province aggregate is 'Barcelona (provincia)').
    from spanish_housing.muni_names import muni_key

    # Cross-publisher renames (verified 2026-10-06): DIBA keeps the old name.
    BCN_ALIAS = {
        muni_key("Bigues i Riells"): muni_key("Bigues i Riells del Fai"),
        muni_key("Santa Maria de Corcó"): muni_key("L'Esquirol"),
    }
    # NOTE: 'Barcelona (provincia)' (aggregate) and 'Barcelona' (city) share
    # the canonical key — the aggregate is skipped here on display name so
    # the city survives. Never filter on the bare key.
    diba: dict[tuple[str, int], dict] = {}
    diba_display: dict[str, str] = {}
    for code in ("m19", "m23", "h9a", "h18a", "m11d", "m11e", "m12", "m13"):
        for r in load_parquet(f"diba_{code}.parquet"):
            if r["valor"] is None:
                continue
            if r["municipio"] == "Barcelona (provincia)":
                continue  # province aggregate; the homonym municipio is kept
            diba.setdefault((muni_key(r["municipio"]), r["anyo"]), {})[code] = r["valor"]
            diba_display.setdefault(muni_key(r["municipio"]), r["municipio"])
    pad_bcn = {
        (muni_key(r["territorio"]), r["anyo"]): r["poblacion"]
        for r in load_parquet("padron_municipios_bcn.parquet")
    }
    # No silent merges: one padrón name per key (qualifiers already stripped).
    pad_key_names: dict[str, set] = {}
    for r in load_parquet("padron_municipios_bcn.parquet"):
        pad_key_names.setdefault(muni_key(r["territorio"]), set()).add(r["territorio"])
    dup = {k: v for k, v in pad_key_names.items() if len(v) > 1}
    if dup:
        raise SystemExit(f"muni_key collisions: {dict(list(dup.items())[:5])}")
    bcn_rows, bcn_missing_pop = [], 0
    for (nname, anyo), m in sorted(diba.items()):
        pop = pad_bcn.get((BCN_ALIAS.get(nname, nname), anyo))
        if pop is None:
            bcn_missing_pop += 1
            continue
        starts = m.get("m12")
        complet = m.get("m13")
        bcn_rows.append(
            {
                "municipio": diba_display[nname],
                "anyo": anyo,
                "poblacion": pop,
                "starts": int(starts) if starts is not None else None,
                "completions": int(complet) if complet is not None else None,
                "sale_eur_m2": m.get("m19"),
                "rent_month": m.get("m23"),
                "vacant_reg": m.get("h9a"),
                "tourist": m.get("h18a"),
                "rent_burden": m.get("m11d"),
                "mortgage_burden": m.get("m11e"),
            }
        )
    print(f"muni_bcn: {len(bcn_rows)} rows, missing pop for {bcn_missing_pop}")
    con.register("bcn_df", pa.Table.from_pylist(bcn_rows))
    con.execute("CREATE OR REPLACE TABLE muni_bcn AS SELECT * FROM bcn_df")
    # Valencia municipal join: Padrón (all 266, 1996-2025) × SERPAVI median
    # rent (ALQM2_LV_M_VC — the same series the explorer renta page shows,
    # 2011-2024) + Censo 2011 vacancy. There is no sale-price source for
    # Valencia municipalities (no regional valor-tasado mirror exists and the
    # GVA statistics portal is unreachable from the fetch network), so this
    # table carries rents and vacancy only — the explorer page says so.
    from spanish_housing.muni_names import muni_key as _mk_vlc

    # Cross-publisher renames (verified, fail loudly on more): none yet.
    VLC_ALIAS: dict[str, str] = {}
    pad_vlc_rows = load_parquet("padron_municipios_vlc.parquet")
    pad_vlc_key_names: dict[str, set] = {}
    for r in pad_vlc_rows:
        pad_vlc_key_names.setdefault(_mk_vlc(r["territorio"]), set()).add(r["territorio"])
    dup_vlc = {k: v for k, v in pad_vlc_key_names.items() if len(v) > 1}
    if dup_vlc:
        raise SystemExit(f"muni_vlc key collisions: {dict(list(dup_vlc.items())[:5])}")
    display_vlc = {k: next(iter(v)) for k, v in pad_vlc_key_names.items()}
    rent_vlc: dict[tuple[str, int], float] = {}
    for r in load_parquet("serpavi_municipal.parquet"):
        if r["cpro"] != "46" or r["medida"] != "ALQM2_LV_M_VC":
            continue
        if r["valor"] is None:
            continue
        rent_vlc[(_mk_vlc(r["municipio"]), r["anyo"])] = r["valor"]
    # Censo 2011 is national: canonical keys collide across provinces
    # ('OLIVA' = Valencia + others), so only keys in the VLC padrón set
    # may join — and two censo names sharing one VLC key still fail loudly.
    vlc_keys = set(pad_vlc_key_names)
    cen_vlc_names: dict[str, set] = {}
    for r in load_parquet("censo2011_municipios.parquet"):
        if _mk_vlc(r["municipio"]) in vlc_keys:
            cen_vlc_names.setdefault(_mk_vlc(r["municipio"]), set()).add(r["municipio"])
    # Cross-province homonyms (ALCUDIA, OLIVA, ...) cannot be attributed
    # without a province column, so those municipios get no vacancy —
    # omission, never a guess. Counted below.
    dup_cen = {k: v for k, v in cen_vlc_names.items() if len(v) > 1}
    if dup_cen:
        print(f"muni_vlc: censo homonyms skipped (no vacancy): {sorted(dup_cen)}")
    vac_vlc: dict[str, dict] = {}
    for r in load_parquet("censo2011_municipios.parquet"):
        if r["tipo"] not in ("Total viviendas", "Vivienda vacía"):
            continue
        if _mk_vlc(r["municipio"]) not in vlc_keys:
            continue
        vac_vlc.setdefault(_mk_vlc(r["municipio"]), {})[r["tipo"]] = r["viviendas"]
    vlc_rows, vlc_rent_hit, vlc_vac_hit = [], 0, 0
    for r in pad_vlc_rows:
        key = VLC_ALIAS.get(_mk_vlc(r["territorio"]), _mk_vlc(r["territorio"]))
        rent = rent_vlc.get((key, r["anyo"]))
        vac = vac_vlc.get(key)
        vlc_rent_hit += rent is not None
        row = {
            "municipio": display_vlc[_mk_vlc(r["territorio"])],
            "anyo": r["anyo"],
            "poblacion": r["poblacion"],
            "rent_eur_m2": rent,
            "dwellings_2011": None,
            "vacant_2011": None,
        }
        # 2011 attributes live on the 2011 row only — never repeated.
        if r["anyo"] == 2011 and vac and vac.get("Total viviendas"):
            row["dwellings_2011"] = vac["Total viviendas"]
            row["vacant_2011"] = vac.get("Vivienda vacía")
            vlc_vac_hit += 1
        vlc_rows.append(row)
    vlc_munis = {row["municipio"] for row in vlc_rows}
    print(
        f"muni_vlc: {len(vlc_rows)} rows, {len(vlc_munis)} municipios, "
        f"rent cells {vlc_rent_hit}, 2011 vacancy rows {vlc_vac_hit}"
    )
    if len(vlc_munis) < 200:
        raise SystemExit(f"too few VLC municipios: {len(vlc_munis)}")
    con.register("vlc_df", pa.Table.from_pylist(vlc_rows))
    con.execute("CREATE OR REPLACE TABLE muni_vlc AS SELECT * FROM vlc_df")
    # Sevilla municipal join: same design as muni_vlc (Padrón DPOP 2895 ×
    # SERPAVI median rent ALQM2_LV_M_VC + Censo 2011 vacancy on the 2011 row
    # only). No municipal sale-price source for Sevilla either.
    from spanish_housing.muni_names import muni_key as _mk_sev

    SEV_ALIAS: dict[str, str] = {}
    pad_sev_rows = load_parquet("padron_municipios_sev.parquet")
    pad_sev_key_names: dict[str, set] = {}
    for r in pad_sev_rows:
        pad_sev_key_names.setdefault(_mk_sev(r["territorio"]), set()).add(r["territorio"])
    dup_sev = {k: v for k, v in pad_sev_key_names.items() if len(v) > 1}
    if dup_sev:
        raise SystemExit(f"muni_sev key collisions: {dict(list(dup_sev.items())[:5])}")
    display_sev = {k: next(iter(v)) for k, v in pad_sev_key_names.items()}
    rent_sev: dict[tuple[str, int], float] = {}
    for r in load_parquet("serpavi_municipal.parquet"):
        if r["cpro"] != "41" or r["medida"] != "ALQM2_LV_M_VC":
            continue
        if r["valor"] is None:
            continue
        rent_sev[(_mk_sev(r["municipio"]), r["anyo"])] = r["valor"]
    sev_keys = set(pad_sev_key_names)
    cen_sev_names: dict[str, set] = {}
    for r in load_parquet("censo2011_municipios.parquet"):
        if _mk_sev(r["municipio"]) in sev_keys:
            cen_sev_names.setdefault(_mk_sev(r["municipio"]), set()).add(r["municipio"])
    dup_cen_sev = {k: v for k, v in cen_sev_names.items() if len(v) > 1}
    if dup_cen_sev:
        print(f"muni_sev: censo homonyms skipped (no vacancy): {sorted(dup_cen_sev)}")
    vac_sev: dict[str, dict] = {}
    for r in load_parquet("censo2011_municipios.parquet"):
        if r["tipo"] not in ("Total viviendas", "Vivienda vacía"):
            continue
        if _mk_sev(r["municipio"]) not in sev_keys:
            continue
        vac_sev.setdefault(_mk_sev(r["municipio"]), {})[r["tipo"]] = r["viviendas"]
    sev_rows, sev_rent_hit, sev_vac_hit = [], 0, 0
    for r in pad_sev_rows:
        key = SEV_ALIAS.get(_mk_sev(r["territorio"]), _mk_sev(r["territorio"]))
        rent = rent_sev.get((key, r["anyo"]))
        vac = vac_sev.get(key)
        sev_rent_hit += rent is not None
        row = {
            "municipio": display_sev[_mk_sev(r["territorio"])],
            "anyo": r["anyo"],
            "poblacion": r["poblacion"],
            "rent_eur_m2": rent,
            "dwellings_2011": None,
            "vacant_2011": None,
        }
        if r["anyo"] == 2011 and vac and vac.get("Total viviendas"):
            row["dwellings_2011"] = vac["Total viviendas"]
            row["vacant_2011"] = vac.get("Vivienda vacía")
            sev_vac_hit += 1
        sev_rows.append(row)
    sev_munis = {row["municipio"] for row in sev_rows}
    print(
        f"muni_sev: {len(sev_rows)} rows, {len(sev_munis)} municipios, "
        f"rent cells {sev_rent_hit}, 2011 vacancy rows {sev_vac_hit}"
    )
    if len(sev_munis) < 90:
        raise SystemExit(f"too few SEV municipios: {len(sev_munis)}")
    con.register("sev_df", pa.Table.from_pylist(sev_rows))
    con.execute("CREATE OR REPLACE TABLE muni_sev AS SELECT * FROM sev_df")
    # National municipal join: all-provinces Padrón × SERPAVI median rent
    # (ALQM2_LV_M_VC) + Censo 2011 vacancy. Additive: muni_mad/muni_bcn/
    # muni_vlc/muni_sev stay untouched. Province→cpro via mart_provincia_anual
    # (official names, built above) — SERPAVI's short names ('Alicante') do
    # not match DPOP prefixes ('Alicante/Alacant').
    from spanish_housing.muni_names import muni_key as _mk_all

    cpro_by_prov: dict[str, str] = {}
    for r in prov_rows:
        k = _mk_all(r["provincia"])
        if k in cpro_by_prov and cpro_by_prov[k] != r["cpro"]:
            raise SystemExit(f"provincia cpro conflict: {k}")
        cpro_by_prov[k] = r["cpro"]
    # Ceuta/Melilla ride combined ('Ceuta y Melilla') in the provincia mart;
    # INE standard codes 51/52 for the separate DPOP tables.
    cpro_by_prov[_mk_all("Ceuta")] = "51"
    cpro_by_prov[_mk_all("Melilla")] = "52"
    pad_all_rows = load_parquet("padron_municipios_all.parquet")
    tabla_cpro: dict[str, str] = {}
    for prefix in {r["provincia_tabla"] for r in pad_all_rows}:
        hits = [c for k, c in cpro_by_prov.items() if k == _mk_all(prefix)]
        if len(hits) != 1:
            raise SystemExit(f"no cpro for tabla {prefix!r}: {len(hits)} hits")
        tabla_cpro[prefix] = hits[0]
    # Within-province key collisions would silently merge distinct
    # municipios — fail loudly instead.
    all_key_names: dict[tuple[str, str], set] = {}
    for r in pad_all_rows:
        all_key_names.setdefault(
            (tabla_cpro[r["provincia_tabla"]], _mk_all(r["territorio"])), set()
        ).add(r["territorio"])
    # Intra-province key twins ('Pinar, El' vs 'Píñar', Granada) cannot take
    # rent/vacancy without an INE-code crosswalk: both keep population, both
    # skip rent and vacancy. Omission, never a guess.
    dup_all = {k: v for k, v in all_key_names.items() if len(v) > 1}
    if dup_all:
        print(f"muni_all: intra-province twins skipped (pop only): {sorted(dup_all)}")
    display_all = {k: next(iter(v)) for k, v in all_key_names.items()}
    rent_all: dict[tuple[str, str, int], float] = {}
    for r in load_parquet("serpavi_municipal.parquet"):
        if r["medida"] != "ALQM2_LV_M_VC" or r["valor"] is None:
            continue
        rent_all[(r["cpro"], _mk_all(r["municipio"]), r["anyo"])] = r["valor"]
    # National censo ambiguity: exactly the 3 known homonym keys are
    # skipped (same omission policy as the VLC table).
    CEN_SKIP = {"ALCUDIA", "GRANADA", "OLIVA"}
    vac_all: dict[str, dict] = {}
    for r in load_parquet("censo2011_municipios.parquet"):
        if r["tipo"] not in ("Total viviendas", "Vivienda vacía"):
            continue
        if _mk_all(r["municipio"]) in CEN_SKIP:
            continue
        vac_all.setdefault(_mk_all(r["municipio"]), {})[r["tipo"]] = r["viviendas"]
    # Same-named municipios in different provinces (Torrent × 2, ...) must
    # not share one censo row: vacancy attaches only to province-unique keys.
    key_cpros: dict[str, set] = {}
    for r in pad_all_rows:
        key_cpros.setdefault(_mk_all(r["territorio"]), set()).add(tabla_cpro[r["provincia_tabla"]])
    multi_prov = {k for k, v in key_cpros.items() if len(v) > 1}
    if multi_prov:
        print(f"muni_all: cross-province homonyms skipped (no vacancy): {len(multi_prov)}")
    all_rows_muni, all_rent_hit, all_vac_hit = [], 0, 0
    for r in pad_all_rows:
        cpro = tabla_cpro[r["provincia_tabla"]]
        key = _mk_all(r["territorio"])
        twin = (cpro, key) in dup_all
        rent = None if twin else rent_all.get((cpro, key, r["anyo"]))
        vac = vac_all.get(key) if key not in multi_prov and not twin else None
        all_rent_hit += rent is not None
        row = {
            # Twins share a canonical key but are distinct municipios:
            # each keeps its own published display name.
            "municipio": r["territorio"] if (cpro, key) in dup_all else display_all[(cpro, key)],
            "provincia": r["provincia_tabla"],
            "cpro": cpro,
            "anyo": r["anyo"],
            "poblacion": r["poblacion"],
            "rent_eur_m2": rent,
            "dwellings_2011": None,
            "vacant_2011": None,
        }
        if r["anyo"] == 2011 and vac and vac.get("Total viviendas"):
            row["dwellings_2011"] = vac["Total viviendas"]
            row["vacant_2011"] = vac.get("Vivienda vacía")
            all_vac_hit += 1
        all_rows_muni.append(row)
    all_munis = {(row["cpro"], row["municipio"]) for row in all_rows_muni}
    print(
        f"muni_all: {len(all_rows_muni)} rows, {len(all_munis)} municipios, "
        f"rent cells {all_rent_hit}, 2011 vacancy rows {all_vac_hit}"
    )
    if len(all_munis) < 8000:
        raise SystemExit(f"too few national municipios: {len(all_munis)}")
    con.register("all_df", pa.Table.from_pylist(all_rows_muni))
    con.execute("CREATE OR REPLACE TABLE muni_all AS SELECT * FROM all_df")
    # flat() already unifies 'Rozas de Madrid (Las)' vs ', Las' variants.
    valor_names = {flat(r["Territorio"]) for r in load_parquet("valor_municipal_madrid.parquet")}
    cen11 = [
        {"municipio": r["municipio"], "tipo": r["tipo"], "viviendas_2011": r["viviendas"]}
        for r in load_parquet("censo2011_municipios.parquet")
        if flat(r["municipio"]) in valor_names
    ]
    missing = valor_names - {flat(c["municipio"]) for c in cen11}
    if missing:
        raise SystemExit(f"censo2011 missing valor municipios: {sorted(missing)}")
    con.register("cen11_df", pa.Table.from_pylist(cen11))
    con.execute("CREATE OR REPLACE TABLE censo2011_mad AS SELECT * FROM cen11_df")
    # Same 2011 split for Barcelona demarcation municipios (muni_key join).
    from spanish_housing.muni_names import muni_key as _mk

    bcn_names = set()
    for code in ("m19", "m23"):
        for r in load_parquet(f"diba_{code}.parquet"):
            if r["municipio"] == "Barcelona (provincia)":
                continue  # aggregate; homonym city kept (same key!)
            bcn_names.add(_mk(r["municipio"]))
    cen_bcn = [
        {"municipio": r["municipio"], "tipo": r["tipo"], "viviendas_2011": r["viviendas"]}
        for r in load_parquet("censo2011_municipios.parquet")
        if _mk(r["municipio"]) in bcn_names
    ]
    have_bcn = {_mk(c["municipio"]) for c in cen_bcn}
    missing_bcn = {v for v in bcn_names if v not in have_bcn}
    print(f"censo2011_bcn: {len(have_bcn)} municipios, missing {len(missing_bcn)}")
    if missing_bcn:
        print(f"  (e.g. {sorted(missing_bcn)[:8]} — small municipios under census threshold)")
    con.register("cenbcn_df", pa.Table.from_pylist(cen_bcn))
    con.execute("CREATE OR REPLACE TABLE censo2011_bcn AS SELECT * FROM cenbcn_df")
    # Valencia 2011 split: second-home coast vs vacant interior for the
    # composition-crisis baseline (display names as published).
    VAL_FOCUS = {
        "València",
        "Alacant/Alicante",
        "Elx/Elche",
        "Torrevieja",
        "Benidorm",
        "Orihuela",
        "Gandia",
        "Dénia",
        "Castelló de la Plana/Castellón de la Plana",
    }
    cen_val = [
        {"municipio": r["municipio"], "tipo": r["tipo"], "viviendas_2011": r["viviendas"]}
        for r in load_parquet("censo2011_municipios.parquet")
        if r["municipio"] in VAL_FOCUS
    ]
    have_val = {c["municipio"] for c in cen_val}
    if have_val != VAL_FOCUS:
        raise SystemExit(f"censo2011 missing valencia focus: {VAL_FOCUS - have_val}")
    con.register("cenval_df", pa.Table.from_pylist(cen_val))
    con.execute("CREATE OR REPLACE TABLE censo2011_val AS SELECT * FROM cenval_df")
    # Vintage additive guard: bands (+ No consta) sum to Total per cell.
    vint: dict[tuple[str, str], dict] = {}
    for r in load_parquet("censo2011_vintage.parquet"):
        vint.setdefault((r["provincia"], r["tipo"]), {})[r["vintage"]] = r["viviendas"]
    # Tolerance 10 dwellings absolute: published cells carry ±1 rounding
    # noise (observed); structural breaks would be thousands.
    vint_bad = {}
    for k, v in vint.items():
        if v.get("Total") is None:
            vint_bad[k] = v
            continue
        s = sum(x for b, x in v.items() if b != "Total" and x is not None)
        if abs(s - (v["Total"] or 0)) > 10:
            vint_bad[k] = (s, v["Total"])
    if vint_bad:
        raise SystemExit(f"vintage additive check failed: {dict(list(vint_bad.items())[:3])}")
    vint_rows = [
        {
            "ccaa": r["ccaa"],
            "provincia": r["provincia"],
            "tipo": r["tipo"],
            "vintage": r["vintage"],
            "viviendas": r["viviendas"],
        }
        for r in load_parquet("censo2011_vintage.parquet")
    ]
    con.register("vint_df", pa.Table.from_pylist(vint_rows))
    con.execute("CREATE OR REPLACE TABLE censo2011_vintage AS SELECT * FROM vint_df")
    ten_rows = [
        {
            "ccaa": r["ccaa"],
            "provincia": r["provincia"],
            "tamano": r["tamano"],
            "tenencia": r["tenencia"],
            "hogares": r["hogares"],
        }
        for r in load_parquet("censo2011_tenencia.parquet")
    ]
    con.register("ten_df", pa.Table.from_pylist(ten_rows))
    con.execute("CREATE OR REPLACE TABLE censo2011_tenencia AS SELECT * FROM ten_df")
    # Third anchor: 2021 census totals vs parque 2021 (rebase cross-check).
    # Totals only — the 2021 tipo split is occupancy-based and diverges
    # definitionally from MIVAU modelled principal/no-principal (up to ~20%).
    cen21 = [
        r
        for r in load_parquet("censo2021_viviendas.parquet")
        if r["tipo"] == "Total" and r["banda"] == "Total"
    ]
    cen_tot = {r["cpro"]: r["viviendas"] for r in cen21}
    cen_tot["51+52"] = cen_tot.pop("51", 0) + cen_tot.pop("52", 0)
    gaps21 = {}
    for r in prov_rows:
        if r["anyo"] != 2021:
            continue
        c = cen_tot.get(r["cpro"])
        if c is None:
            raise SystemExit(f"censo2021 anchor missing cpro {r['cpro']}")
        gaps21[r["cpro"]] = abs(c - r["viviendas_total"]) / r["viviendas_total"] * 100
    worst21 = max(gaps21.items(), key=lambda kv: kv[1])
    print(f"censo2021 anchor: {len(gaps21)} provincias, worst gap {worst21[1]:.2f}% ({worst21[0]})")
    if worst21[1] >= 1.0:
        raise SystemExit(f"censo2021 anchor drifted: {worst21}")
    con.register(
        "cen21_df",
        pa.Table.from_pylist(load_parquet("censo2021_viviendas.parquet")),
    )
    con.execute("CREATE OR REPLACE TABLE censo2021_viviendas AS SELECT * FROM cen21_df")
    # Fourth anchor: 2001/2011 census totals vs parque 2001/2011 (series ends).
    # Same discipline as 2021, looser threshold: the modelled intercensal
    # series drifts further from the older benchmarks.
    anchor0111 = census_0111_anchor_rows(
        load_parquet("censo_viviendas_2001_2011.parquet"), cpro_by_prov, CPRO_CCAA
    )
    cen0111 = {(r["cpro"], r["periodo"]): r["viviendas"] for r in anchor0111}
    for yr in (2001, 2011):
        yr_gaps = {}
        for r in prov_rows:
            if r["anyo"] != yr:
                continue
            key = (r["cpro"], yr)
            c = cen0111.get(key)
            if c is None:
                raise SystemExit(f"censo0111 anchor missing {key}")
            yr_gaps[key] = abs(c - r["viviendas_total"]) / r["viviendas_total"] * 100
        if len(yr_gaps) != 51:
            raise SystemExit(f"censo0111 anchor covers {len(yr_gaps)} units for {yr}, want 51")
        worst0111 = max(yr_gaps.items(), key=lambda kv: kv[1])
        print(f"censo{yr} anchor: 51 units, worst gap {worst0111[1]:.2f}% ({worst0111[0][0]})")
        if worst0111[1] >= CENSO_0111_MAX_GAP_PCT:
            raise SystemExit(f"censo{yr} anchor drifted: {worst0111}")
    con.register("cen0111_df", pa.Table.from_pylist(anchor0111))
    con.execute("CREATE OR REPLACE TABLE censo2001_2011_viviendas AS SELECT * FROM cen0111_df")
    # AEAT dwellings by use (2023-2024, common fiscal territory): parsed and
    # validated at fetch (shares, CCAA sums, foral absence, pinned Total-row
    # gaps); here only the shape contract is re-asserted before loading.
    # No foral rows exist in either vintage: their appearance fails loudly.
    aeat_rows = load_parquet("aeat_viviendas_uso.parquet")
    if len(aeat_rows) != 110:
        raise SystemExit(f"aeat uso: {len(aeat_rows)} rows, want 110")
    mart_cpros = {r["cpro"] for r in prov_rows}
    for yr in (2023, 2024):
        yr_rows = [r for r in aeat_rows if r["anyo"] == yr]
        grains: dict[str, int] = {}
        for r in yr_rows:
            grains[r["grano"]] = grains.get(r["grano"], 0) + 1
        if grains != {"provincia": 40, "ccaa": 9, "ccaa_uniprovincial": 6}:
            raise SystemExit(f"aeat uso: grain drift for {yr}: {grains}")
        for r in yr_rows:
            if r["grano"] in ("provincia", "ccaa_uniprovincial") and r["cpro"] not in mart_cpros:
                raise SystemExit(f"aeat uso: cpro {r['cpro']} outside the mart")
            for bad in ("Vasco", "Navarra", "Ceuta", "Melilla", "Euskadi"):
                if bad in r["territorio"]:
                    raise SystemExit(f"aeat uso: foral territory appeared: {r['territorio']!r}")
    print(f"aeat uso: {len(aeat_rows)} rows (2023-2024, no Total rows, no foral rows)")
    con.register("aeat_df", pa.Table.from_pylist(aeat_rows))
    con.execute("CREATE OR REPLACE TABLE aeat_viviendas_uso AS SELECT * FROM aeat_df")
    # Censo 2021 section indicators (01/01/2021 vintage, quarantined):
    # dwellings/persons/households by census section plus occupancy ratios.
    # Suppressed sections carry persons only; no estimator reads this table.
    sec_rows = load_parquet("censo2021_secciones.parquet")
    if len(sec_rows) != 36333:
        raise SystemExit(f"censo2021 secciones: {len(sec_rows)} rows, want 36333")
    usable_sec = [r for r in sec_rows if not r["suprimido"]]
    if len(usable_sec) != 34970:
        raise SystemExit(f"censo2021 secciones: {len(usable_sec)} usable, want 34970")
    for r in sec_rows:
        if r["suprimido"]:
            r["personas_por_vivienda"] = None
            r["hogares_por_vivienda"] = None
            r["alquiler_share"] = None
            continue
        if r["t18_1"] <= 0 or r["t19_1"] <= 0:
            raise SystemExit(f"censo2021 secciones: non-positive denominator at {r['seccion']}")
        r.update(section_ratios(r))
    n_sup = len(sec_rows) - len(usable_sec)
    print(f"censo2021 secciones: {len(usable_sec)} usable + {n_sup} suppressed")
    con.register("sec_df", pa.Table.from_pylist(sec_rows))
    con.execute("CREATE OR REPLACE TABLE censo2021_secciones AS SELECT * FROM sec_df")
    # RMDVP table 01 (Junta de Andalucía, monthly end-of-month stock of
    # protected-housing demand): solicitudes + inscripciones by estado at
    # municipio grain, with province subtotals and an Andalucía total row.
    # Parsed and validated at fetch (layout, month binding, identities,
    # aggregations); here the shape contract is re-asserted before loading.
    # Listed municipalities only (518 in the 2020-12 baseline month, growing
    # since; 785 Andalusian municipalities in total): absent municipalities have no
    # recorded solicitudes and are NOT zero-filled downstream.
    rmdvp_rows = load_parquet("rmdvp_inscripciones.parquet")
    rmdvp_months = sorted({r["yyyymm"] for r in rmdvp_rows})
    if rmdvp_months[0] != "202012":
        raise SystemExit(f"rmdvp: series starts at {rmdvp_months[0]}, want 202012")
    prev_ym = rmdvp_months[0]
    for ym in rmdvp_months[1:]:
        want = int(prev_ym[:4]) * 12 + int(prev_ym[4:]) + 1
        if int(ym[:4]) * 12 + int(ym[4:]) != want:
            raise SystemExit(f"rmdvp: month gap after {prev_ym}")
        prev_ym = ym
    for ym in rmdvp_months:
        grains: dict[str, int] = {}
        for r in rmdvp_rows:
            if r["yyyymm"] == ym:
                grains[r["grano"]] = grains.get(r["grano"], 0) + 1
        if grains.get("provincia") != 8 or grains.get("total_andalucia") != 1:
            raise SystemExit(f"rmdvp: grain drift for {ym}: {grains}")
        if not grains.get("municipio") or grains["municipio"] > 785:
            raise SystemExit(f"rmdvp: municipio coverage drift for {ym}: {grains}")
        for r in rmdvp_rows:
            if r["yyyymm"] != ym or r["grano"] != "municipio":
                continue
            if not re.fullmatch(r"(04|11|14|18|21|23|29|41)\d{3}", r["ine"] or ""):
                raise SystemExit(f"rmdvp: INE outside Andalucía for {ym}: {r['ine']!r}")
            parts = r["activas"] + r["canceladas"] + r["caducadas"]
            if r["inscripciones"] != parts:
                raise SystemExit(f"rmdvp: identity drift for {ym} at {r['ine']}")
        prov_sub = {
            x["provincia"]: x for x in rmdvp_rows if x["yyyymm"] == ym and x["grano"] == "provincia"
        }
        tot = next(x for x in rmdvp_rows if x["yyyymm"] == ym and x["grano"] == "total_andalucia")
        for use in ("solicitudes", "inscripciones", "activas", "canceladas", "caducadas"):
            muni_sum = sum(
                x[use] for x in rmdvp_rows if x["yyyymm"] == ym and x["grano"] == "municipio"
            )
            if muni_sum != tot[use]:
                raise SystemExit(f"rmdvp: Total reconciliation drift for {ym} on {use}")
            prov_sum = sum(x[use] for x in prov_sub.values())
            if prov_sum != tot[use]:
                raise SystemExit(f"rmdvp: province reconciliation drift for {ym} on {use}")
    span = f"{rmdvp_months[0]}..{rmdvp_months[-1]}"
    print(f"rmdvp: {len(rmdvp_rows)} rows over {len(rmdvp_months)} months ({span})")
    con.register("rmdvp_df", pa.Table.from_pylist(rmdvp_rows))
    con.execute("CREATE OR REPLACE TABLE rmdvp_inscripciones AS SELECT * FROM rmdvp_df")
    # Censo 2021 viviendas por intensidad de uso (59531): objective vacancy from
    # electricity consumption. Municipal grain (named + Resto aggregates).
    con.register("inten_df", pa.Table.from_pylist(load_parquet("censo2021_intensidad.parquet")))
    con.execute("CREATE OR REPLACE TABLE censo2021_intensidad AS SELECT * FROM inten_df")
    # SERPAVI municipal rents (MIVAU, tax-deposit based), long melt 2011-2024.
    con.register("serp_df", pa.Table.from_pylist(load_parquet("serpavi_municipal.parquet")))
    con.execute("CREATE OR REPLACE TABLE serpavi_municipal AS SELECT * FROM serp_df")
    con.register("pade_df", pa.Table.from_pylist(load_parquet("padron_extranjeros.parquet")))
    con.execute("CREATE OR REPLACE TABLE padron_extranjeros AS SELECT * FROM pade_df")
    con.register(
        "padeo_df", pa.Table.from_pylist(load_parquet("padron_extranjeros_origen.parquet"))
    )
    con.execute("CREATE OR REPLACE TABLE padron_extranjeros_origen AS SELECT * FROM padeo_df")
    # Foreign immigration flows 2008-2021 (EM 24322, annual). Counts sum:
    # Nacional + Ceuta-y-Melilla aggregates built locally, like ECP.
    mig_rows = []
    for r in load_parquet("migracion_flujos.parquet"):
        key = mart_prov_by_norm.get(N(r["provincia"]))
        if key is None:
            if N(r["provincia"]) not in (N("Ceuta"), N("Melilla")):
                raise SystemExit(f"migracion unknown provincia: {r['provincia']!r}")
            key = r["provincia"]
        mig_rows.append(
            {
                "provincia": key,
                "anyo": r["anyo"],
                "nacionalidad": r["nacionalidad"],
                "flujo": r["flujo"],
            }
        )
    for agg_name, members in [
        ("Nacional", None),
        ("Ceuta y Melilla", ("Ceuta", "Melilla")),
    ]:
        pool = [r for r in mig_rows if members is None or r["provincia"] in members]
        acc: dict[tuple[int, str], float] = {}
        for r in pool:
            acc[(r["anyo"], r["nacionalidad"])] = (
                acc.get((r["anyo"], r["nacionalidad"]), 0) + r["flujo"]
            )
        mig_rows += [
            {"provincia": agg_name, "anyo": a, "nacionalidad": n, "flujo": v}
            for (a, n), v in sorted(acc.items())
        ]
    con.register("mig_df", pa.Table.from_pylist(mig_rows))
    con.execute("CREATE OR REPLACE TABLE migra_anual AS SELECT * FROM mig_df")
    for name in (
        "mart_provincia_anual",
        "mart_ccaa_anual",
        "dim_territorio",
        "valor_tasado_anual",
        "valor_tasado_trimestral",
        "tipos_hipoteca_nacional",
        "ipc_anual",
        "valor_municipal_madrid",
        "barrios_madrid",
        "barrios_sevilla",
        "barrios_sevilla_compra",
        "sevilla_oferta_zona",
        "sevilla_sim_poblacion_hogares",
        "sevilla_sim_vivienda",
        "sevilla_sim_turismo",
        "barrios_bcn_lloguer_anual",
        "barrios_bcn_lloguer_trimestral",
        "barrios_bcn_compraventes",
        "serpavi_distritos",
        "desahucios_provincia",
        "serpavi_provincial",
        "muni_madrid",
        "censo2011_mad",
        "muni_bcn",
        "muni_vlc",
        "muni_sev",
        "muni_all",
        "censo2011_bcn",
        "censo2011_val",
        "censo2011_vintage",
        "censo2011_tenencia",
        "censo2021_viviendas",
        "censo2001_2011_viviendas",
        "aeat_viviendas_uso",
        "censo2021_secciones",
        "migra_anual",
        "padron_extranjeros",
        "padron_extranjeros_origen",
    ):
        con.execute(f"COPY (SELECT * FROM {name}) TO '{PROCESSED / name}.parquet' (FORMAT PARQUET)")
    coverage = {
        "mart_provincia_anual_rows": len(prov_rows),
        "mart_ccaa_anual_rows": len(ccaa_rows),
        "prov_years": [min(r["anyo"] for r in prov_rows), max(r["anyo"] for r in prov_rows)],
        "ccaa_years": [min(r["anyo"] for r in ccaa_rows), max(r["anyo"] for r in ccaa_rows)],
        "ccaa_year_cells_without_ipv": len(missing_ipv),
        "ipv_base_check": "Nacional/General/2025 == 100.0 OK",
        "pop_seam_2021_ecp_vs_padron_pct": overlap,
        "pop_seam_2021_censo_anual_vs_padron_pct": prov_overlap,
        "pop_source_rule": "padron <=2021, ecp (CCAA) / censo anual (prov) >=2022 (1-January both)",
        "hogares_window": "2021+ (ECP, 1-January); 2014-2020 ECH annual survey;"
        " 2011 exact (censo tenencia totals, 51 provincias); viv_por_hogar NULL otherwise",
        "censo2021_anchor": "provincial totals vs parque 2021, worst gap <1.0% (tipo split"
        " diverges definitionally, unchecked)",
        "censo0111_anchor": "provincial totals vs parque 2001/2011, worst gaps 1.28%/0.51%"
        " (<2.0%; CCAA sums match provinces to 1 dwelling; nacional reconciles exactly)",
        "aeat_uso": "dwellings by use 2023-2024, 40 provinces + 6 singles + 9 CCAA rows/year;"
        " Total rows excluded per pinned publisher gaps; foral territories absent",
        "censo2021_secciones": "dwellings/persons/households by census section, 2021-01-01 only;"
        " 34970 usable + 1363 suppressed (persons only); do not join to current series",
        "padron_extranjeros_window": "1998-2022 annual foreign stocks by provincia"
        " (TOTAL EXTRANJEROS x Ambos sexos; Bartik shares base)",
        "migracion_window": "2008-2021 annual foreign/Spanish inflows by provincia"
        " (EM 24322, Ambos sexos, Total edad); Nacional + 51+52 aggregated locally",
        "hogares_2001_proxy": "principales-as-households; worst 2011 disagreement"
        f" {proxy_tol}% — documented tolerance, not exact",
        "valor_vs_ipv_nacional_yoy_corr": vt_ipv_corr,
        "transmisiones_window": "2007+ registrars; nueva+usada==total asserted; "
        "share_nueva in both marts",
        "hipotecas_window": "2003+ monthly Viviendas; complete years in marts "
        "(prov NULL before 2003); importe in thousands of EUR; national rates table",
        "valor_window": "1995+ quarterly Libre/Protegida; marts carry Libre annual means + n_trim",
        "ipc_window": "2002+ monthly general index (base 2021), CCAA + Nacional (+Ceuta/Melilla"
        " separately); ipc_anual carries annual means + n_months",
        "known_gaps": [
            "provincial ECP population (Tempus3 56945) unreachable (volume-blocked;"
            " probed 2026-10-06) — provincia mart continues 2022-2025 on the Censo"
            " Anual de Población static CSV (verified: 2025 national = ECP exact,"
            " 2021 prov-vs-padrón mean |Δ| 0.17%)",
            "IPV starts 2007 — no quality-adjusted price index before",
            "IPV has no provincial grain — price joins are CCAA/national only",
            "Ceuta/Melilla have separate IPV rows but aggregated stock — excluded from CCAA mart",
        ],
    }
    (PROCESSED / "coverage.json").write_text(
        json.dumps(coverage, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(coverage, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    if "--refresh-manifest" in sys.argv:
        print("refresh-manifest not implemented: re-run make fetch to re-pin.")
        sys.exit(2)
    main()
