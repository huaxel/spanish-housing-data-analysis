from copy import deepcopy
from urllib.parse import parse_qs, urlsplit

import duckdb
import pytest
from scripts.build_europe import check_mart, write_mart

from spanish_housing.europe import (
    COUNTRIES,
    FIRST_YEAR,
    LAST_YEAR,
    SERIES,
    Series,
    country_years,
    decode,
)

SILC_FIXTURE_SPEC = Series(
    "ilc_lvho07c",
    {"unit": "PC", "tenure": ("TOTAL", "RENT_MKT")},
    ("sobrecarga_total_pct", "sobrecarga_alquiler_mercado_pct"),
)


def test_all_endpoints_national_and_window_pinned():
    for series in SERIES:
        query = parse_qs(urlsplit(series.url).query)
        assert set(query["geo"]) == set(COUNTRIES)
        assert len(query["geo"]) == 27
        assert query["sinceTimePeriod"] == [str(FIRST_YEAR)]
        assert query["untilTimePeriod"] == [str(LAST_YEAR)]
    assert len({s.file_stem for s in SERIES}) == len(SERIES)
    hicp = [s for s in SERIES if s.dataset == "prc_hicp_ainr"]
    assert {s.filters["coicop18"] for s in hicp} == {"TOTAL", "CP0411"}
    assert {s.filters["unit"] for s in hicp} == {"INX_A_AVG"}
    permits = next(s for s in SERIES if s.dataset == "sts_cobp_a")
    assert permits.filters["unit"] == "THS"
    assert permits.filters["cpa2_1"] == "CPA_F41001_X_410014"


@pytest.fixture
def silc():
    dims = {
        "time": ["2024", "2025"],
        "freq": ["A"],
        "geo": ["PT", "ES"],
        "tenure": {"RENT_MKT": 1, "TOTAL": 0},
        "unit": ["PC"],
    }
    return {
        "id": list(dims),
        "size": [len(codes) for codes in dims.values()],
        "dimension": {d: {"category": {"index": codes}} for d, codes in dims.items()},
        "value": {"0": 0, "3": 45.5, "6": 11.2, "7": None},
        "status": {"3": "p", "7": "u"},
    }


def test_json_stat_sparse_dense_and_flag_only_cells(silc):
    spec = SILC_FIXTURE_SPEC
    expected = {
        ("PT", 2024, "sobrecarga_total_pct"): (0, None),
        ("ES", 2024, "sobrecarga_alquiler_mercado_pct"): (45.5, "p"),
        ("ES", 2025, "sobrecarga_total_pct"): (11.2, None),
        ("ES", 2025, "sobrecarga_alquiler_mercado_pct"): (None, "u"),
    }
    assert decode(silc, spec) == expected
    dense = deepcopy(silc)
    for field in ("status", "value"):
        dense[field] = [silc[field].get(str(i)) for i in range(8)]
    assert decode(dense, spec) == expected


@pytest.mark.parametrize(
    ("bad_index", "bad_value", "error"),
    [
        ("8", 1, "outside"),
        ("1", -1, "out of range"),
        ("1", 101, "out of range"),
        ("1", True, "nonnumeric"),
        ("1", float("nan"), "out of range"),
    ],
)
def test_decoder_refuses_invalid_cells(silc, bad_index, bad_value, error):
    silc["value"][bad_index] = bad_value
    with pytest.raises(ValueError, match=error):
        decode(silc, SILC_FIXTURE_SPEC)


def test_decoder_refuses_wrong_unit_and_empty_series(silc):
    silc["dimension"]["unit"]["category"]["index"] = ["NR"]
    with pytest.raises(ValueError, match="unexpected unit"):
        decode(silc, SILC_FIXTURE_SPEC)
    silc["dimension"]["unit"]["category"]["index"] = ["PC"]
    del silc["value"]["3"]
    with pytest.raises(ValueError, match="no numeric observations"):
        decode(silc, SILC_FIXTURE_SPEC)


def test_dense_panel_and_construction_of_comparable_rates(tmp_path):
    obs = {
        ("ES", 2015, "ipv_eurostat"): (50.0, "e"),
        ("ES", 2025, "ipv_eurostat"): (100.0, None),
        ("PT", 2025, "ipv_eurostat"): (100.0, None),
        ("BG", 2015, "ipv_eurostat"): (50.0, "b"),
        ("BG", 2021, "ipv_eurostat"): (75.0, None),
        ("BG", 2022, "ipv_eurostat"): (100.0, "b"),
        ("BG", 2025, "ipv_eurostat"): (150.0, None),
        ("ES", 2025, "poblacion_enero"): (10_000_000, None),
        ("ES", 2025, "viviendas_autorizadas_miles"): (40.0, "p"),
        ("ES", 2025, "hogares_miles"): (2_030.0, None),
        ("ES", 2024, "hogares_miles"): (2_000.0, "b"),
        ("ES", 2024, "poblacion_enero"): (10_000_000, None),
        ("ES", 2023, "hogares_miles"): (2_050.0, None),
        ("IE", 2023, "hogares_miles"): (1_200.0, None),
        ("IE", 2025, "hogares_miles"): (1_180.0, None),
        ("IE", 2025, "poblacion_enero"): (10_000_000, None),
        ("IE", 2025, "viviendas_autorizadas_miles"): (0.0, None),
        ("PT", 2024, "hogares_miles"): (1_000.0, None),
        ("PT", 2025, "hogares_miles"): (990.0, None),
        ("PT", 2025, "poblacion_enero"): (10_000_000, None),
    }
    rows = country_years(obs)
    by_key = {(row["geo"], row["anyo"]): row for row in rows}
    assert len(rows) == len(by_key) == 27 * (LAST_YEAR - FIRST_YEAR + 1)
    spain = by_key["ES", 2025]
    assert spain["precio_desde_base_pct"] == 100
    assert spain["ipv_base"] == 50
    assert spain["ipv_base_flag"] == "e"
    assert spain["autorizadas_por_mil"] == 4
    assert spain["viviendas_autorizadas_miles_flag"] == "p"
    assert spain["cambio_hogares_por_mil"] == 3
    assert spain["hogares_prev_miles"] == 2000
    assert spain["hogares_prev_flag"] == "b"
    assert by_key["EL", 2025]["ipv_eurostat"] is None
    assert by_key["PT", 2025]["precio_desde_base_pct"] is None
    assert by_key["BG", 2021]["precio_desde_base_pct"] == 50
    assert by_key["BG", 2022]["precio_desde_base_pct"] is None
    assert by_key["BG", 2025]["precio_desde_base_pct"] is None
    assert by_key["BG", 2025]["ipv_rupturas_desde_base"] == "2022"
    assert by_key["PT", 2025]["cambio_hogares_por_mil"] == -1
    assert by_key["ES", 2024]["cambio_hogares_por_mil"] is None
    assert by_key["ES", 2024]["cambio_hogares_estado"] == "Ruptura de serie"
    assert by_key["IE", 2025]["cambio_hogares_por_mil"] is None
    assert by_key["IE", 2025]["autorizadas_por_mil"] == 0
    assert by_key["EL", 2025]["autorizadas_por_mil"] is None

    output = tmp_path / "europe.duckdb"
    write_mart(rows, output, [])
    check_mart(rows, output, [])
    with duckdb.connect(str(output)) as con:
        con.execute("update pais_anyo set autorizadas_por_mil=0 where geo='ES' and anyo=2025")
    with pytest.raises(ValueError, match="differs"):
        check_mart(rows, output, [])


def test_real_purchase_prices_use_ratios_and_do_not_cross_breaks():
    observations = {
        (geo, year, metric): (value, flag)
        for geo in ("ES", "DE", "FR", "PT")
        for year, metric, value, flag in (
            (2015, "ipv_eurostat", 50, None),
            (2025, "ipv_eurostat", 60, None),
            (2015, "ipca_eurostat", 50, "b"),
            (2025, "ipca_eurostat", 75, "p"),
        )
    }
    observations["FR", 2020, "ipca_eurostat"] = (None, "b")
    observations["DE", 2022, "ipv_eurostat"] = (62, "b")
    del observations["PT", 2015, "ipca_eurostat"]
    rows = {(r["geo"], r["anyo"]): r for r in country_years(observations)}
    assert rows["ES", 2015]["precio_real_desde_base_pct"] == 0
    final = rows["ES", 2025]
    assert final["precio_desde_base_pct"] == pytest.approx(20)
    assert final["inflacion_desde_base_pct"] == pytest.approx(50)
    assert final["precio_real_desde_base_pct"] == pytest.approx(-20)
    assert (final["ipca_base_flag"], final["ipca_eurostat_flag"]) == ("b", "p")
    for geo in ("FR", "PT"):
        assert rows[geo, 2025]["precio_desde_base_pct"] == pytest.approx(20)
    assert rows["FR", 2025]["ipca_rupturas_desde_base"] == "2020"
    for geo in ("FR", "PT", "DE"):
        assert rows[geo, 2025]["precio_real_desde_base_pct"] is None


def test_paid_rents_require_unbroken_rent_series_and_deflator_for_real_change():
    observations = {
        (geo, year, metric): (value, flag)
        for geo in ("ES", "PT", "DE")
        for year, metric, value, flag in (
            (2015, "ipca_alquiler", 80, "b"),
            (2025, "ipca_alquiler", 100, "p"),
            (2015, "ipca_eurostat", 60, None),
            (2025, "ipca_eurostat", 90, None),
        )
    }
    observations["PT", 2020, "ipca_alquiler"] = (None, "b")
    del observations["DE", 2025, "ipca_eurostat"]
    rows = {(r["geo"], r["anyo"]): r for r in country_years(observations)}
    assert rows["ES", 2015]["alquiler_real_desde_base_pct"] == 0
    final = rows["ES", 2025]
    assert final["alquiler_desde_base_pct"] == pytest.approx(25)
    assert final["alquiler_real_desde_base_pct"] == pytest.approx(100 * (1.25 / 1.5 - 1))
    assert (final["alquiler_ipca_base_flag"], final["ipca_alquiler_flag"]) == ("b", "p")
    assert rows["PT", 2025]["alquiler_ipca_rupturas_desde_base"] == "2020"
    assert rows["PT", 2025]["alquiler_desde_base_pct"] is None
    assert rows["PT", 2025]["alquiler_real_desde_base_pct"] is None
    assert rows["DE", 2025]["alquiler_desde_base_pct"] == pytest.approx(25)
    assert rows["DE", 2025]["alquiler_real_desde_base_pct"] is None


def test_price_to_income_uses_per_resident_growth_and_respects_both_income_inputs():
    income = "renta_hogares_millones_moneda"
    pop = "poblacion_media_miles"
    observations = {
        (geo, year, metric): (value, flag)
        for geo in ("ES", "PT", "FR", "DE", "IE")
        for year, metric, value, flag in (
            (2015, income, 60, None),
            (2025, income, 90, "p"),
            (2015, pop, 100, "b"),
            (2025, pop, 125, None),
            (2015, "ipv_eurostat", 50, None),
            (2025, "ipv_eurostat", 75, None),
        )
    }
    observations["PT", 2020, pop] = (None, "b")
    observations["FR", 2022, income] = (75, "b")
    observations["IE", 2023, "ipv_eurostat"] = (69, "b")
    del observations["DE", 2025, income]
    rows = {(r["geo"], r["anyo"]): r for r in country_years(observations)}
    assert rows["ES", 2015]["precio_sobre_renta_desde_base_pct"] == 0
    final = rows["ES", 2025]
    assert final["renta_por_persona_desde_base_pct"] == pytest.approx(20)
    assert final["precio_sobre_renta_desde_base_pct"] == pytest.approx(25)
    assert final["poblacion_media_base_flag"] == "b"
    assert final[income + "_flag"] == "p"
    assert rows["PT", 2025]["poblacion_media_rupturas_desde_base"] == "2020"
    assert rows["FR", 2025]["renta_hogares_rupturas_desde_base"] == "2022"
    for geo in ("PT", "FR", "DE"):
        assert rows[geo, 2025]["renta_por_persona_desde_base_pct"] is None
        assert rows[geo, 2025]["precio_desde_base_pct"] == 50
    assert rows["IE", 2025]["renta_por_persona_desde_base_pct"] == pytest.approx(20)
    for geo in ("PT", "FR", "DE", "IE"):
        assert rows[geo, 2025]["precio_sobre_renta_desde_base_pct"] is None


def test_complete_tenure_shares_allow_rounding_not_a_material_residual():
    owner = ("ES", 2025, "poblacion_propiedad_pct")
    market = ("ES", 2025, "poblacion_alquiler_mercado_pct")
    reduced = ("ES", 2025, "poblacion_alquiler_reducido_pct")
    rounded = {owner: (73.6, None), market: (17.4, None), reduced: (9.1, "p")}
    assert country_years(rounded)
    assert country_years({owner: (73.6, None), market: (17.4, None), reduced: (None, "u")})
    with pytest.raises(ValueError, match="ES 2025: tenure shares"):
        country_years(rounded | {reduced: (8.8, None)})
