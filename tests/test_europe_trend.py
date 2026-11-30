"""Execute the exported trajectory against controlled country-year data."""

from pathlib import Path

import duckdb
import pytest

SOURCES = Path(__file__).resolve().parents[1] / "evidence/sources/europe"
SQL = (SOURCES / "trayectoria.sql").read_text()
PRICE_INCOME = (SOURCES / "trayectoria_precio_renta.sql").read_text()


@pytest.fixture
def con():
    with duckdb.connect() as db:
        db.execute("""
            create table pais_anyo (
                geo varchar, pais varchar, anyo integer, precio_desde_base_pct double,
                sobrecarga_alquiler_mercado_pct double, sobrecarga_alquiler_mercado_pct_flag varchar
            )
        """)
        yield db


def add_country(con, geo, rows):
    con.executemany(
        "insert into pais_anyo values (?, ?, ?, ?, ?, ?)",
        [(geo, f"label-{geo}", *row) for row in rows],
    )


def test_fixed_joint_cohort_excludes_spain_missing_values_and_later_breaks(con):
    add_country(con, "ES", [(2015, 0, 40, None), (2016, 10, 30, None)])
    add_country(con, "PT", [(2015, 0, 20, "b"), (2016, 12, 10, "p")])
    add_country(con, "IE", [(2015, 0, 0, None), (2016, 20, 24, None)])
    add_country(con, "EL", [(2015, None, 99, None), (2016, None, 98, None)])
    add_country(con, "FR", [(2015, 0, 99, None), (2016, 25, None, None)])
    add_country(con, "DE", [(2015, 0, 99, None), (2016, 25, 99, "bp")])
    add_country(con, "BG", [(2015, 0, 99, None), (2016, None, 99, None)])
    add_country(con, "DK", [(2016, 25, 99, None)])
    assert con.execute(SQL).fetchall() == [
        (2015, 0, 0, 40, 10, 30, 2, "IE, PT", "label-IE, label-PT"),
        (2016, 10, 16, 30, 17, 13, 2, "IE, PT", "label-IE, label-PT"),
    ]


def test_no_reference_preserves_years_and_does_not_use_spain_as_its_own_benchmark(con):
    add_country(con, "ES", [(2015, 0, 40, None), (2016, 10, 30, None)])
    assert con.execute(SQL).fetchall() == [
        (2015, 0, None, 40, None, None, 0, None, None),
        (2016, 10, None, 30, None, None, 0, None, None),
    ]


def test_spain_must_meet_the_same_completeness_rule_as_other_countries(con):
    add_country(con, "ES", [(2015, 0, 40, None), (2016, 10, 30, "b")])
    add_country(con, "PT", [(2015, 0, 20, None), (2016, 12, 10, None)])
    assert con.execute(SQL).fetchall() == [
        (2015, None, 0, None, 20, None, 1, "PT", "label-PT"),
        (2016, None, 12, None, 10, None, 1, "PT", "label-PT"),
    ]


def test_price_income_cohort_requires_every_year_and_never_includes_spain_in_median():
    observations = {
        "ES": [(2015, 0), (2016, 4), (2017, 15)],
        "PT": [(2015, 0), (2016, 20), (2017, 12)],
        "IE": [(2015, 0), (2016, -2), (2017, -4)],
        "EL": [(2015, 0), (2016, None), (2017, 42)],
        "DK": [(2015, 0), (2017, 42)],
        "DE": [(2015, 0), (2015, 0), (2017, 42)],
    }
    with duckdb.connect() as db:
        db.execute(
            "create table pais_anyo (geo varchar, pais varchar, anyo int, "
            "precio_sobre_renta_desde_base_pct double)"
        )
        db.executemany(
            "insert into pais_anyo values (?, ?, ?, ?)",
            [
                (geo, f"label-{geo}", year, value)
                for geo, data in observations.items()
                for year, value in data
            ],
        )
        assert db.execute(PRICE_INCOME).fetchall() == [
            (2015, 0, 0, 0, 2, "IE, PT", "label-IE, label-PT"),
            (2016, 4, 9, -5, 2, "IE, PT", "label-IE, label-PT"),
            (2017, 15, 4, 11, 2, "IE, PT", "label-IE, label-PT"),
        ]
        db.execute(
            "update pais_anyo set precio_sobre_renta_desde_base_pct=null "
            "where geo='ES' and anyo=2017"
        )
        assert db.execute(PRICE_INCOME).fetchall()[0][:5] == (2015, None, 0, None, 2)
        db.execute("delete from pais_anyo where geo in ('IE', 'PT')")
        assert db.execute(PRICE_INCOME).fetchall()[-1] == (2017, None, None, None, 0, None, None)
