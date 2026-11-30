import re
from pathlib import Path

import duckdb
import pytest

from spanish_housing.europe import country_years

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "evidence/pages/europa.md"
TENURE_SOURCE = (ROOT / "evidence/sources/europe/tenencia_sobrecarga.sql").read_text()


def test_contributions_do_not_renormalize_or_sum_incomplete_groups():
    queries = dict(re.findall(r"```sql (\w+)\n(.*?)\n```", PAGE.read_text(), re.S))
    values = {
        "propiedad_prestamo": (25, 4),
        "propiedad_sin_prestamo": (35, 0),
        "alquiler_mercado": (30, 25),
        "alquiler_reducido": (10, 4),
    }
    observations = {
        (geo, 2025, f"{prefix}_{group}_pct"): (value, "p")
        for geo in ("ES", "PT")
        for group, parts in values.items()
        for prefix, value in zip(("poblacion", "sobrecarga"), parts, strict=True)
    }
    observations.update(
        {
            ("ES", 2025, "sobrecarga_total_pct"): (8.5, None),
            ("PT", 2025, "sobrecarga_total_pct"): (8.5, None),
        }
    )
    observations["PT", 2025, "sobrecarga_alquiler_reducido_pct"] = (None, "u")

    def expand(name):
        return re.sub(r"\$\{(\w+)\}", lambda match: f"({expand(match[1])})", queries[name])

    with duckdb.connect() as con:
        con.execute("create schema europe")
        con.execute(
            "create table europe.pais_anyo as select unnest(r) from (select unnest(?) as r)",
            [country_years(observations)],
        )

        con.execute(
            "create table europe.tenencia_sobrecarga as "
            + TENURE_SOURCE.replace("from pais_anyo p", "from europe.pais_anyo p")
        )

        def query(name, geo):
            sql = expand(name).replace("${inputs.referencia_ue.value}", "2025")
            return con.execute(sql.replace("${inputs.pais_foco_ue.value}", geo)).fetchall()

        es = query("componentes_sobrecarga_ue", "ES")
        assert len(es) == 4 and [r[9] for r in es] == [1, 0, 7.5, 0.4]
        assert query("suma_sobrecarga_ue", "ES")[0] == pytest.approx((8.9, 8.5, 0.4))
        pt = query("componentes_sobrecarga_ue", "PT")
        assert pt[-1][8:10] == ("u", None)
        assert query("suma_sobrecarga_ue", "PT") == []


def test_change_requires_all_four_unbroken_tenures_and_sums_exactly():
    queries = dict(re.findall(r"```sql (\w+)\n(.*?)\n```", PAGE.read_text(), re.S))
    sql = queries["cambio_sobrecarga_tenencia_es"]
    rows = [
        ("ES", year, group, str(group), share, rate, flag, None, share * rate / 100)
        for group in range(1, 5)
        for year, share, rate, flag in (
            (2015, 25, 20, "b"),
            (2016, 25, 18, None),
            (2017, 30 if group % 2 else 20, 10, None),
        )
    ]
    with duckdb.connect() as con:
        con.execute("create schema europe")
        con.execute("""
            create table europe.tenencia_sobrecarga (
                geo varchar, anyo integer, orden integer, serie varchar,
                cuota_pct double, sobrecarga_pct double, cuota_flag varchar,
                sobrecarga_flag varchar, aporte_pp double
            )
        """)
        con.executemany(
            "insert into europe.tenencia_sobrecarga values (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows
        )
        result = con.execute(sql).fetchall()
        assert len(result) == 4
        for row in result:
            expected = (0.75, -2.75, -2) if row[0] % 2 else (-0.75, -2.25, -3)
            assert row[-3:] == pytest.approx(expected)
            assert sum(row[-3:-1]) == pytest.approx(row[-1])
        con.execute(
            "update europe.tenencia_sobrecarga set sobrecarga_flag='bp' where orden=2 and anyo=2016"
        )
        assert con.execute(sql).fetchall() == []
        con.execute(
            "update europe.tenencia_sobrecarga set sobrecarga_flag=null, aporte_pp=null "
            "where orden=2 and anyo=2016"
        )
        assert con.execute(sql).fetchall() == []
