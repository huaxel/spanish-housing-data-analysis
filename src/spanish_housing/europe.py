"""Harmonized Eurostat country-year observations; never sum reporting geographies."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import product
from urllib.parse import urlencode

COUNTRIES = {
    "AT": "Austria",
    "BE": "Bélgica",
    "BG": "Bulgaria",
    "HR": "Croacia",
    "CY": "Chipre",
    "CZ": "Chequia",
    "DK": "Dinamarca",
    "EE": "Estonia",
    "FI": "Finlandia",
    "FR": "Francia",
    "DE": "Alemania",
    "EL": "Grecia",
    "HU": "Hungría",
    "IE": "Irlanda",
    "IT": "Italia",
    "LV": "Letonia",
    "LT": "Lituania",
    "LU": "Luxemburgo",
    "MT": "Malta",
    "NL": "Países Bajos",
    "PL": "Polonia",
    "PT": "Portugal",
    "RO": "Rumanía",
    "SK": "Eslovaquia",
    "SI": "Eslovenia",
    "ES": "España",
    "SE": "Suecia",
}
FIRST_YEAR = 2015
LAST_YEAR = 2025
BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"


@dataclass(frozen=True)
class Series:
    dataset: str
    filters: dict[str, str | tuple[str, ...]]
    metrics: tuple[str, ...]
    snapshot: str | None = None

    @property
    def file_stem(self) -> str:
        return self.snapshot or self.dataset

    @property
    def url(self) -> str:
        query = {
            "lang": "EN",
            "freq": "A",
            **self.filters,
            "geo": tuple(COUNTRIES),
            "sinceTimePeriod": FIRST_YEAR,
            "untilTimePeriod": LAST_YEAR,
        }
        return BASE + self.dataset + "?" + urlencode(query, doseq=True)


SERIES = (
    Series("prc_hpi_a", {"purchase": "TOTAL", "unit": "I25_A_AVG"}, ("ipv_eurostat",)),
    Series(
        "yth_demo_030",
        {"unit": "AVG", "sex": ("T", "M", "F")},
        ("salida_hogar_edad", "salida_hogar_hombres_edad", "salida_hogar_mujeres_edad"),
    ),
    Series("demo_pjan", {"age": "TOTAL", "sex": "T", "unit": "NR"}, ("poblacion_enero",)),
    Series(
        "lfst_hhnhtych",
        {"agechild": "TOTAL", "n_child": "TOTAL", "phhcomp": "TOTAL", "unit": "THS_HH"},
        ("hogares_miles",),
    ),
    Series(
        "sts_cobp_a",
        {"indic_bt": "BPRM_DW", "cpa2_1": "CPA_F41001_X_410014", "s_adj": "NSA", "unit": "THS"},
        ("viviendas_autorizadas_miles",),
    ),
    Series(
        "ilc_lvho07c",
        {"unit": "PC", "tenure": ("TOTAL", "OWN_L", "OWN_NL", "RENT_MKT", "RENT_FR")},
        (
            "sobrecarga_total_pct",
            "sobrecarga_propiedad_prestamo_pct",
            "sobrecarga_propiedad_sin_prestamo_pct",
            "sobrecarga_alquiler_mercado_pct",
            "sobrecarga_alquiler_reducido_pct",
        ),
    ),
    Series(
        "ilc_lvho07b",
        {"unit": "PC", "quant_inc": tuple(f"QU{i}" for i in range(1, 6))},
        tuple(f"sobrecarga_q{i}_pct" for i in range(1, 6)),
    ),
    Series(
        "ilc_lvho05a",
        {"unit": "PC", "rskpovth": "TOTAL", "age": "TOTAL", "sex": "T"},
        ("hacinamiento_total_pct",),
    ),
    Series(
        "ilc_lvho05c",
        {"unit": "PC", "tenure": ("RENT_MKT",)},
        ("hacinamiento_alquiler_mercado_pct",),
    ),
    Series(
        "ilc_lvho02",
        {
            "rskpovth": "TOTAL",
            "hhcomp": "TOTAL",
            "tenure": ("OWN", "OWN_L", "OWN_NL", "RENT_MKT", "RENT_FR"),
            "unit": "PC",
        },
        (
            "poblacion_propiedad_pct",
            "poblacion_propiedad_prestamo_pct",
            "poblacion_propiedad_sin_prestamo_pct",
            "poblacion_alquiler_mercado_pct",
            "poblacion_alquiler_reducido_pct",
        ),
    ),
    Series("prc_hicp_ainr", {"unit": "INX_A_AVG", "coicop18": "TOTAL"}, ("ipca_eurostat",)),
    Series(
        "prc_hicp_ainr",
        {"unit": "INX_A_AVG", "coicop18": "CP0411"},
        ("ipca_alquiler",),
        snapshot="prc_hicp_ainr_cp0411",
    ),
    Series(
        "nasa_10_nf_tr",
        {"unit": "CP_MNAC", "direct": "RECV", "na_item": "B6G", "sector": "S14"},
        ("renta_hogares_millones_moneda",),
    ),
    Series(
        "nama_10_pe",
        {"unit": "THS_PER", "na_item": "POP_NC"},
        ("poblacion_media_miles",),
    ),
)
METRICS = tuple(metric for series in SERIES for metric in series.metrics)


def _categories(payload, dimension, size):
    index = payload["dimension"][dimension]["category"]["index"]
    if isinstance(index, dict):
        if sorted(index.values()) != list(range(size)):
            raise ValueError(f"Non-contiguous category positions: {dimension}")
        index = sorted(index, key=index.__getitem__)
    if len(index) != size or len(set(index)) != size:
        raise ValueError(f"Invalid category index: {dimension}")
    return index


def _cells(container, size):
    cells = container.items() if isinstance(container, dict) else enumerate(container)
    for offset, value in cells:
        index = int(offset)
        if not 0 <= index < size:
            raise ValueError(f"Cell offset outside dimensions: {index}")
        if value is not None:
            yield index, value


def decode(
    payload: dict, series: Series, *, years: range = range(FIRST_YEAR, LAST_YEAR + 1)
) -> dict:
    """Decode sparse values and flags, including flags without a numeric observation."""
    dims, sizes = payload["id"], payload["size"]
    if set(dims) != {"geo", "time", "freq", *series.filters} or len(dims) != len(set(dims)):
        raise ValueError(f"{series.dataset}: unexpected dimensions {dims}")
    axes = {d: _categories(payload, d, n) for d, n in zip(dims, sizes, strict=True)}
    allowed = {"freq": "A", **series.filters}
    for dimension, codes in allowed.items():
        expected = {codes} if isinstance(codes, str) else set(codes)
        if set(axes[dimension]) != expected:
            raise ValueError(f"{series.dataset}: unexpected {dimension}: {axes[dimension]}")
    if not set(axes["geo"]) <= COUNTRIES.keys():
        raise ValueError(f"{series.dataset}: unexpected geographies")
    if not set(axes["time"]) <= {str(y) for y in years}:
        raise ValueError(f"{series.dataset}: unexpected years")

    size = math.prod(sizes)
    values = dict(_cells(payload["value"], size))
    flags = dict(_cells(payload.get("status", {}), size))
    metric_axes = [
        (axis, codes) for axis, codes in series.filters.items() if isinstance(codes, tuple)
    ]
    if len(metric_axes) > 1 or (not metric_axes and len(series.metrics) != 1):
        raise ValueError(f"{series.dataset}: expected at most one metric axis")
    metric_axis, metric_codes = metric_axes[0] if metric_axes else (None, ())
    metric_by_code = dict(zip(metric_codes, series.metrics, strict=True)) if metric_axis else {}
    rows = {}
    strides = list(zip(dims, sizes, strict=True))[::-1]
    for offset in values.keys() | flags.keys():
        coords = {}
        remainder = offset
        for d, n in strides:
            remainder, position = divmod(remainder, n)
            coords[d] = axes[d][position]
        metric = metric_by_code[coords[metric_axis]] if metric_axis else series.metrics[0]
        value, flag = values.get(offset), flags.get(offset)
        if flag is not None and not isinstance(flag, str):
            raise ValueError(f"{series.dataset}: invalid observation flag at {offset}")
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{series.dataset}: nonnumeric observation at {offset}")
            if not math.isfinite(value) or value < 0 or (metric.endswith("_pct") and value > 100):
                raise ValueError(f"{series.dataset}: observation out of range at {offset}")
            if not value and metric in {
                "poblacion_enero",
                "ipv_eurostat",
                "ipca_eurostat",
                "ipca_alquiler",
                "renta_hogares_millones_moneda",
                "poblacion_media_miles",
                "hogares_miles",
            }:
                raise ValueError(f"{series.dataset}: nonpositive denominator or index at {offset}")
        rows[(coords["geo"], int(coords["time"]), metric)] = (value, flag)
    for metric in series.metrics:
        if not any(k[2] == metric and v[0] is not None for k, v in rows.items()):
            raise ValueError(f"{series.dataset}: no numeric observations for {metric}")
    return rows


def country_years(observations: dict) -> list[dict]:
    def cell(geo, year, metric):
        return observations.get((geo, year, metric), (None, None))

    def breaks_since_base(geo, year, metric):
        breaks = [
            str(y)
            for y in range(FIRST_YEAR + 1, year + 1)
            if "b" in (cell(geo, y, metric)[1] or "")
        ]
        return ", ".join(breaks) or None

    def index_ratio(row, index, prefix):
        geo, year = row["geo"], row["anyo"]
        baseline, row[f"{prefix}_base_flag"] = cell(geo, FIRST_YEAR, index)
        row[f"{prefix}_base"] = baseline
        breaks = row[f"{prefix}_rupturas_desde_base"] = breaks_since_base(geo, year, index)
        current = row[index]
        return current / baseline if current and baseline and not breaks else None

    def growth(ratio):
        return 100 * (ratio - 1) if ratio is not None else None

    def relative(numerator, denominator):
        return numerator / denominator if numerator is not None and denominator else None

    result = []
    for geo, year in product(COUNTRIES, range(FIRST_YEAR, LAST_YEAR + 1)):
        row = {"geo": geo, "pais": COUNTRIES[geo], "anyo": year}
        for metric in METRICS:
            row[metric], row[f"{metric}_flag"] = cell(geo, year, metric)
        rent_share = row["poblacion_alquiler_mercado_pct"]
        tenure_mix = (
            row["poblacion_propiedad_pct"],
            rent_share,
            row["poblacion_alquiler_reducido_pct"],
        )
        if all(v is not None for v in tenure_mix) and not math.isclose(
            sum(tenure_mix), 100, rel_tol=0, abs_tol=0.15 + 1e-9
        ):
            raise ValueError(f"{geo} {year}: tenure shares do not sum to 100 within rounding")
        overburden = row["sobrecarga_alquiler_mercado_pct"]
        row["exposicion_alquiler_mercado_pct"] = (
            rent_share * overburden / 100
            if rent_share is not None and overburden is not None
            else None
        )
        hpi_ratio = index_ratio(row, "ipv_eurostat", "ipv")
        hicp_ratio = index_ratio(row, "ipca_eurostat", "ipca")
        rent_ratio = index_ratio(row, "ipca_alquiler", "alquiler_ipca")
        row["precio_desde_base_pct"] = growth(hpi_ratio)
        row["inflacion_desde_base_pct"] = growth(hicp_ratio)
        row["precio_real_desde_base_pct"] = growth(relative(hpi_ratio, hicp_ratio))
        row["alquiler_desde_base_pct"] = growth(rent_ratio)
        row["alquiler_real_desde_base_pct"] = growth(relative(rent_ratio, hicp_ratio))
        income_ratio = index_ratio(row, "renta_hogares_millones_moneda", "renta_hogares")
        population_ratio = index_ratio(row, "poblacion_media_miles", "poblacion_media")
        per_capita_ratio = relative(income_ratio, population_ratio)
        row["renta_por_persona_desde_base_pct"] = growth(per_capita_ratio)
        row["precio_sobre_renta_desde_base_pct"] = growth(relative(hpi_ratio, per_capita_ratio))
        pop = row["poblacion_enero"]
        permits = row["viviendas_autorizadas_miles"]
        row["autorizadas_por_mil"] = (
            permits * 1_000_000 / pop if permits is not None and pop else None
        )
        households = row["hogares_miles"]
        previous, row["hogares_prev_flag"] = cell(geo, year - 1, "hogares_miles")
        row["hogares_prev_miles"] = previous
        if "b" in (row["hogares_miles_flag"] or ""):
            state = "Ruptura de serie"
        elif pop is None or previous is None or households is None:
            state = "Sin dato comparable"
        else:
            state = "Disponible"
        row["cambio_hogares_estado"] = state
        row["cambio_hogares_por_mil"] = (
            (households - previous) * 1_000_000 / pop if state == "Disponible" else None
        )
        result.append(row)
    return result
