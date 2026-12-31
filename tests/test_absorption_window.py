"""The absorption ratio must pair January households with the previous December's stock.

The SQL is read from source: both scripts open the marts at import.
"""

import ast
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def marts():
    con = duckdb.connect()
    con.execute(
        "create table mart_ccaa_anual (ccaa varchar, anyo integer, viviendas_total bigint, "
        "hogares bigint, eur_m2_libre double, ipv_general double)"
    )
    # Stock labelled 2021/2025 and households labelled 2020/2024 are decoys:
    # using any of them moves the results below.
    for ccaa, d_viv, d_hog in (("Low", 20, 100), ("High", 80, 100), ("Nacional", 100, 200)):
        for anyo, stock, households in (
            (2020, 1000, 7),
            (2021, 1500, 500),
            (2024, 1000 + d_viv, 7),
            (2025, 9000, 500 + d_hog),
        ):
            con.execute(
                "insert into mart_ccaa_anual values (?, ?, ?, ?, 1, 1)",
                [ccaa, anyo, stock, households],
            )
    yield con
    con.close()


def audit_queries() -> dict[str, str]:
    tree = ast.parse((ROOT / "scripts/audit_claims.py").read_text())
    cte = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "ABSORPTION_CTE"
    )
    return {
        node.elts[1].value: cte + ast.literal_eval(node.elts[2].right)
        for node in ast.walk(tree)
        if isinstance(node, ast.Tuple)
        and len(node.elts) == 5
        and isinstance(node.elts[2], ast.BinOp)
        and getattr(node.elts[2].left, "id", "") == "ABSORPTION_CTE"
    }


def test_audited_absorption_claims_use_matching_dates(marts):
    got = {label: marts.execute(sql).fetchone()[0] for label, sql in audit_queries().items()}
    assert got == {
        "absorption min 2021-24": 0.2,
        "absorption max 2021-24": 0.8,
        "absorption national net stock 2021-24": 100,
        "absorption national net households 2021-24": 200,
    }


def test_exploration_uses_matching_dates(marts):
    tree = ast.parse((ROOT / "explorations/boom_bust_tightening.py").read_text())
    sql = next(
        node.value.args[0].value
        for node in tree.body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "absorption"
    )
    assert [row[:3] for row in marts.execute(sql).fetchall()] == [
        ("High", 80, 100),
        ("Low", 20, 100),
    ]
