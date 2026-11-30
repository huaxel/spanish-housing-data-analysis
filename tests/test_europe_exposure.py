import re
from pathlib import Path

import duckdb
import pytest

from spanish_housing.europe import country_years

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "evidence/sources/europe/alquiler_exposicion_cambio.sql").read_text()
SHARE = "poblacion_alquiler_mercado_pct"
RATE = "sobrecarga_alquiler_mercado_pct"
EXPOSURE = "exposicion_alquiler_mercado_pct"


def source_rows():
    return {
        ("ES", 2015, SHARE): (20, "b"),
        ("ES", 2015, RATE): (40, None),
        ("ES", 2025, SHARE): (30, None),
        ("ES", 2025, RATE): (20, "p"),
        ("PT", 2015, SHARE): (0, None),
        ("PT", 2015, RATE): (20, None),
        ("PT", 2025, SHARE): (10, None),
        ("IE", 2025, RATE): (20, None),
    }


def test_exposure_is_percentage_of_the_whole_population_and_requires_both_parts():
    rows = {(r["geo"], r["anyo"]): r for r in country_years(source_rows())}
    assert rows["ES", 2015][EXPOSURE] == 8
    assert rows["PT", 2015][EXPOSURE] == 0
    assert rows["PT", 2025][EXPOSURE] is None
    assert rows["IE", 2025][EXPOSURE] is None
    assert rows["ES", 2025][RATE + "_flag"] == "p"


def changes(observations):
    columns = ["geo", "anyo", SHARE, RATE, EXPOSURE, SHARE + "_flag", RATE + "_flag"]
    with duckdb.connect() as con:
        con.execute(
            "create table pais_anyo (geo varchar, anyo int, "
            + ", ".join(
                f"{c} {'varchar' if c.endswith('_flag') else 'double'}" for c in columns[2:]
            )
            + ")"
        )
        rows = [[r[c] for c in columns] for r in country_years(observations)]
        con.executemany("insert into pais_anyo values (?, ?, ?, ?, ?, ?, ?)", rows)
        return con.execute(SQL).fetchall()


def test_midpoint_terms_sum_to_change_without_changing_endpoints():
    (row,) = changes(source_rows())
    assert row[:3] == ("ES", 2015, 2025)
    assert row[-2:] == pytest.approx((3, -5))
    assert sum(row[-2:]) == pytest.approx(row[-3] - row[-4])


@pytest.mark.parametrize("metric", [SHARE, RATE])
def test_break_blocks_endpoint_comparison_even_with_valid_endpoints(metric):
    rows = source_rows()
    rows[("ES", 2019, metric)] = (None, "bp")
    assert not changes(rows)


def test_annual_peer_median_excludes_spain_and_missing_peers_but_counts_zero_and_breaks():
    page = (ROOT / "evidence/pages/europa.md").read_text()
    queries = dict(re.findall(r"```sql (\w+)\n(.*?)\n```", page, re.S))
    observations = source_rows() | {
        ("DE", 2015, SHARE): (10, "b"),
        ("DE", 2015, RATE): (60, None),
        ("FR", 2015, SHARE): (15, None),
    }
    with duckdb.connect() as con:
        con.execute("create schema europe")
        con.execute(
            "create table europe.pais_anyo as select unnest(row) from (select unnest(?) as row)",
            [country_years(observations)],
        )
        cut = queries["corte_ue"].replace("${inputs.referencia_ue.value}", "2015")
        exposure = queries["exposicion_ue"].replace("${corte_ue}", f"({cut})")
        summary = queries["referencia_exposicion_ue"].replace("${exposicion_ue}", f"({exposure})")
        assert con.execute(summary).fetchone() == (8, 3, 2)
        rows = con.execute(exposure).fetchall()
        assert len(rows) == 27
        assert [(r[0], r[2], r[4], r[-1]) for r in rows[:3]] == [
            ("ES", 2015, "b", 8),
            ("DE", 2015, "b", 6),
            ("PT", 2015, None, 0),
        ]
        assert next(r for r in rows if r[0] == "FR")[-1] is None
