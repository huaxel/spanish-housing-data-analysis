"""Offline tests for the ES/PT/IE/EL Eurostat comparison analysis."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "explorations"))

import eurostat_comparison as ec  # noqa: E402


def row(dataset, geo, time, value, unit=None):
    return {"dataset": dataset, "geo": geo, "time": time, "value": value, "unit": unit}


def test_national_series_prefers_nuts2_and_ignores_country_aggregate():
    rows = [
        row("demo_r_d2jan", "ES11", "2020", 100.0, "NR"),
        row("demo_r_d2jan", "ES12", "2020", 50.0, "NR"),
        row("demo_r_d2jan", "ES", "2020", 999.0, "NR"),  # must not double count
        row("demo_r_d2jan", "EL30", "2020", 5.0, "NR"),
        row("demo_r_d2jan", "PT11", "2020", 7.0, "NR"),
    ]
    agg = ec.national_series(rows, "demo_r_d2jan", unit="NR")
    assert agg["ES"]["2020"] == 150.0
    assert agg["EL"]["2020"] == 5.0
    assert agg["PT"]["2020"] == 7.0


def test_national_series_falls_back_to_country_rows_only():
    # HPI publishes no NUTS-2 detail: the country row is the series.
    rows = [
        row("prc_hpi_a", "ES", "2020", 100.0, "I15_A_AVG"),
        row("prc_hpi_a", "PT", "2020", 90.0, "I15_A_AVG"),
    ]
    agg = ec.national_series(rows, "prc_hpi_a")
    assert agg == {"ES": {"2020": 100.0}, "PT": {"2020": 90.0}}


def test_national_series_respects_unit_filter_and_ignores_other_countries():
    rows = [
        row("sts_cobp_a", "ES51", "2020", 10.0, "NR"),
        row("sts_cobp_a", "ES51", "2020", 1.5, "I15"),
        row("sts_cobp_a", "FR10", "2020", 99.0, "NR"),
    ]
    agg = ec.national_series(rows, "sts_cobp_a", unit="NR")
    assert agg == {"ES": {"2020": 10.0}}


def test_index_to_rebases_and_falls_back_when_base_missing():
    s = {"2010": 200.0, "2000": 100.0, "2020": 300.0}
    out = ec.index_to(s, "2010")
    assert out["2000"] == pytest.approx(50.0)
    assert out["2010"] == pytest.approx(100.0)
    assert out["2020"] == pytest.approx(150.0)
    # Missing base year: rebase on the earliest available year instead.
    out2 = ec.index_to({"2005": 40.0, "2010": 80.0}, "1999")
    assert out2["2005"] == pytest.approx(100.0)
    assert out2["2010"] == pytest.approx(200.0)


def test_run_builds_headline_from_synthetic_rows(monkeypatch):
    rows = []
    for c, vals in {"ES": [80.0, 100.0, 150.0], "PT": [90.0, 100.0, 90.0]}.items():
        for y, v in zip(("2010", "2011", "2020"), vals, strict=True):
            rows.append(row("prc_hpi_a", c, y, v, "I15_A_AVG"))
    monkeypatch.setattr(ec, "load", lambda: rows)
    out = ec.run()
    # Indexed to 2010=100: ES 80 -> 150 is 187.5; PT 90 -> 90 is 100.0.
    assert out["headline"]["ES"]["peak_year"] == "2020"
    assert out["headline"]["ES"]["hpi_peak"] == pytest.approx(187.5)
    assert out["headline"]["PT"]["hpi_latest"] == pytest.approx(100.0)
    assert "2020" in out["years"]
