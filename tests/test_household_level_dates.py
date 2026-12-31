"""Dwellings-per-household levels pair ECP households with the prior December stock."""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_marts as bm  # noqa: E402


def stock_fixture():
    return {
        ("01", 2011): {"total": 1110},
        ("01", 2014): {"total": 1140},
        ("01", 2020): {"total": 1200},
        ("01", 2021): {"total": 1500},
        ("01", 2024): {"total": 1400},
        ("01", 2025): {"total": 1900},
        ("02", 2014): {"total": 2140},
        ("02", 2020): {"total": 2200},
        ("02", 2021): {"total": 2500},
        ("02", 2024): {"total": 2400},
        ("02", 2025): {"total": 2900},
    }


def test_province_mart_level_uses_previous_december_for_ecp_years():
    stock = stock_fixture()
    assert bm.aligned_viv_por_hogar(2021, 100, stock, ["01"]) == 12.0
    assert bm.aligned_viv_por_hogar(2025, 100, stock, ["01"]) == 14.0
    # The same-label stock would give a different, almost-a-year-apart level.
    assert bm.aligned_viv_por_hogar(2021, 100, stock, ["01"]) != 15.0


def test_ccaa_mart_level_sums_previous_december_stock_across_provinces():
    stock = stock_fixture()
    assert bm.aligned_viv_por_hogar(2021, 100, stock, ["01", "02"]) == 34.0
    assert bm.aligned_viv_por_hogar(2025, 100, stock, ["01", "02"]) == 38.0
    assert bm.aligned_viv_por_hogar(2021, 100, stock, ["01", "02"]) != 40.0


def test_pre_ecp_rows_keep_same_year_stock():
    stock = stock_fixture()
    assert bm.aligned_viv_por_hogar(2011, 100, stock, ["01"]) == 11.1
    assert bm.aligned_viv_por_hogar(2014, 100, stock, ["01", "02"]) == 32.8
    assert bm.aligned_viv_por_hogar(2020, 100, stock, ["01"]) == 12.0


def test_missing_previous_december_stock_is_null_not_same_year():
    stock = stock_fixture()
    del stock[("01", 2020)]
    assert bm.aligned_viv_por_hogar(2021, 100, stock, ["01"]) is None
    assert bm.aligned_viv_por_hogar(2021, 100, stock, ["01", "02"]) is None
    assert bm.aligned_viv_por_hogar(2021, None, stock, ["01"]) is None


def test_both_mart_row_builders_route_through_the_aligned_level():
    tree = ast.parse((ROOT / "scripts/build_marts.py").read_text())
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if (
                isinstance(key, ast.Constant)
                and key.value == "viv_por_hogar"
                and isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
            ):
                calls.append(value.func.id)
    assert calls == ["aligned_viv_por_hogar", "aligned_viv_por_hogar"]
