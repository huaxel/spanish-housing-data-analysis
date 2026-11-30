import re
from pathlib import Path

import duckdb

from spanish_housing.europe import country_years

PAGE = Path(__file__).resolve().parents[1] / "evidence/pages/europa.md"


def test_profile_follows_country_and_year_and_uses_metric_specific_peers():
    queries = dict(re.findall(r"```sql (\w+)\n(.*?)\n```", PAGE.read_text(), re.S))
    with duckdb.connect() as con:
        con.execute("create schema europe")
        con.execute("""
            create table europe.pais_anyo as
            select * from (values
                ('ES', 'España', 2025, 32.0, 20.0, 4.0),
                ('PT', 'Portugal', 2025, null, 30.0, 2.0),
                ('EL', 'Grecia', 2025, 0.0, 10.0, null),
                ('PT', 'Portugal', 2021, 100.0, 50.0, 9.0)
            ) as x(geo, pais, anyo, precio_sobre_renta_desde_base_pct,
                   sobrecarga_alquiler_mercado_pct, autorizadas_por_mil)
        """)

        def result(geo, year):
            cut = queries["corte_ue"].replace("${inputs.referencia_ue.value}", str(year))
            target = queries["foco_ue"].replace("${inputs.pais_foco_ue.value}", geo)
            target = target.replace("${corte_ue}", f"({cut})")
            profile = queries["indicadores_foco_ue"].replace("${foco_ue}", f"({target})")
            return con.execute(profile.replace("${corte_ue}", f"({cut})")).fetchall()

        rows = result("PT", 2025)
        assert all(row[:3] == ("PT", "Portugal", 2025) for row in rows)
        assert [row[-3:] for row in rows] == [(None, 16, 2), (30, 15, 2), (2, 4, 1)]
        assert [row[-3:] for row in result("ES", 2025)] == [(32, 0, 1), (20, 20, 2), (4, 2, 1)]
        assert [row[-3:] for row in result("PT", 2021)] == [
            (100, None, 0),
            (50, None, 0),
            (9, None, 0),
        ]
        assert result("XX", 2025) == []


def test_history_preserves_break_flags_without_comparing_across_them():
    queries = dict(re.findall(r"```sql (\w+)\n(.*?)\n```", PAGE.read_text(), re.S))
    observations = {
        ("PT", 2015, "ipv_eurostat"): (70, None),
        ("PT", 2018, "viviendas_autorizadas_miles"): (0, "p"),
        ("PT", 2018, "poblacion_enero"): (10_000_000, None),
        ("PT", 2021, "viviendas_autorizadas_miles"): (15, "bp"),
        ("PT", 2021, "poblacion_enero"): (10_000_000, None),
        ("PT", 2021, "sobrecarga_alquiler_mercado_pct"): (40, "b"),
        ("PT", 2021, "ipv_eurostat"): (100, "b"),
        ("ES", 2021, "sobrecarga_alquiler_mercado_pct"): (32, None),
    }
    with duckdb.connect() as con:
        con.execute("create schema europe")
        con.execute(
            "create table europe.pais_anyo as select unnest(row) from (select unnest(?) as row)",
            [country_years(observations)],
        )
        query = queries["historial_pais_ue"].replace("${inputs.pais_foco_ue.value}", "PT")
        con.execute(f"create table historial as {query}")
        assert con.execute("select distinct geo from historial").fetchall() == [("PT",)]
        assert con.execute("select min(anyo), max(anyo), count(*) from historial").fetchone() == (
            2015,
            2025,
            11,
        )
        assert con.execute("""
            select anyo, precio_sobre_renta_desde_base_pct, sobrecarga_alquiler_mercado_pct,
                   autorizadas_por_mil, rupturas_anyo, viviendas_autorizadas_miles_flag
            from historial where anyo in (2018, 2021, 2025) order by anyo
        """).fetchall() == [
            (2018, None, None, 0, None, "p"),
            (2021, None, 40, 1.5, "Precio/renta · Sobrecarga · Autorizaciones", "bp"),
            (2025, None, None, None, None, None),
        ]
        assert con.execute("""
            select ipv_rupturas_desde_base from historial where anyo = 2025
        """).fetchone() == ("2021",)
