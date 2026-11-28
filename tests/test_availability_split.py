"""The non-primary decomposition keeps its partition and its sign flip.

Pins the qualitative finding from `explorations/availability_split.py`:
tourist-let dwellings sit where prices are high while the rest of the
non-primary stock sits where prices are low. A data refresh that reverses
that should fail here and force the docstring and any page prose to be
revisited, rather than silently inverting a published claim.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "artifacts/availability_split.json"


def load() -> dict:
    if not ARTIFACT.exists():
        pytest.skip(
            "artifacts/availability_split.json missing; "
            "run explorations/availability_split.py (needs marts)"
        )
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def test_census_types_partition_the_stock():
    national = load()["national"]
    assert national["principal"] + national["no_principal"] == national["todas"]
    assert 0 < national["pct_no_principal"] < 100


def test_province_rows_are_internally_consistent():
    data = load()
    assert data["province_count"] == len(data["provinces"])
    for row in data["provinces"]:
        assert 0 <= row["pct_no_principal"] <= 100, row
        if row["pct_turistica"] is not None:
            assert row["pct_turistica"] <= row["pct_no_principal"] + 1e-6, row


def test_tourist_stock_and_the_rest_point_opposite_ways():
    correlations = load()["correlations"]
    assert correlations["price_vs_tourist_non_primary"] > 0
    assert correlations["price_vs_residual_non_primary"] < 0
    assert correlations["municipal_rent_vs_vacancy"] < 0
