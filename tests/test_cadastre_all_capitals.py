"""Offline tests for the all-capitals cadastral summary."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "explorations"))

import cadastre_all_capitals as cac  # noqa: E402


def row(ine, cat, year, use="1_residential", cond="functional", dw=1, gfa=100.0, fp=50.0):
    return {
        "ine_municipality": ine,
        "cat_municipality": cat,
        "snapshot_date": "2026-08-21",
        "current_use": use,
        "condition": cond,
        "year_start": year,
        "dwelling_properties": dw,
        "building_units": dw,
        "gross_floor_m2": gfa,
        "footprint_m2": fp,
    }


def test_era_buckets_are_half_open_and_total():
    assert cac.era_of(None) == "unknown"
    assert cac.era_of(1950) == "pre_1951"
    assert cac.era_of(1951) == "1951_1980"
    assert cac.era_of(1980) == "1951_1980"
    assert cac.era_of(2011) == "2011_plus"
    assert cac.era_of(2024) == "2011_plus"


def test_summarise_per_capital_counts_and_shares():
    rows = [
        row("41091", "41900", 1949, dw=2),
        row("41091", "41900", 1975, dw=3, use="2_commercial"),
        row("41091", "41900", None, dw=1),
        row("14021", "14900", 2015, dw=4),
    ]
    out = cac.summarise(rows)
    assert out["n_capitals"] == 2
    sev = next(c for c in out["capitals"] if c["ine_municipality"] == "41091")
    assert sev["records"] == 3
    assert sev["dwelling_properties"] == 6
    assert sev["year_start_coverage_pct"] == 66.7
    assert sev["year_start_median"] == 1962.0
    assert sev["eras"] == {"1951_1980": 1, "pre_1951": 1, "unknown": 1}
    # 2 of 3 records are residential.
    assert sev["residential_share_pct"] == 66.7
    assert sev["cat_municipality"] == ["41900"]
    cor = next(c for c in out["capitals"] if c["ine_municipality"] == "14021")
    assert cor["eras"] == {"2011_plus": 1}
    assert cor["year_start_coverage_pct"] == 100.0


def test_summarise_flags_non_availability_limits():
    out = cac.summarise([row("41091", "41900", 2000)])
    assert any("not households" in n for n in out["notes"])
    assert any("no intra-city allocation" in n for n in out["notes"])
