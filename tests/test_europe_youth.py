import re
from pathlib import Path

import duckdb

from spanish_housing.europe import country_years

ROOT = Path(__file__).resolve().parents[1]


def test_leaving_home_benchmark_uses_published_totals_only():
    queries = dict(
        re.findall(
            r"```sql (\w+)\n(.*?)\n```", (ROOT / "evidence/pages/europa.md").read_text(), re.S
        )
    )
    total = "salida_hogar_edad"
    observations = {
        ("ES", 2025, total): (30.3, None),
        ("ES", 2025, "salida_hogar_mujeres_edad"): (30.0, None),
        ("ES", 2025, "salida_hogar_hombres_edad"): (30.2, None),
        ("ES", 2024, total): (31.0, None),
        ("FR", 2025, total): (24.0, "b"),
        ("DE", 2025, total): (26.0, None),
        ("PT", 2025, "salida_hogar_mujeres_edad"): (29.0, None),
        ("PT", 2025, "salida_hogar_hombres_edad"): (31.0, None),
    }
    with duckdb.connect() as db:
        db.execute("create schema europe")
        db.execute(
            "create table europe.pais_anyo as select unnest(row) from (select unnest(?) as row)",
            [country_years(observations)],
        )
        cut = queries["corte_ue"].replace("${inputs.referencia_ue.value}", "2025")
        rows = queries["salida_hogar_ue"].replace("${corte_ue}", f"({cut})")
        summary = queries["referencia_salida_hogar_ue"].replace("${salida_hogar_ue}", f"({rows})")
        assert db.execute(summary).fetchone() == (30.3, 25.0, 2)
        assert db.execute(f"select {total}_flag from ({rows}) where geo='FR'").fetchone() == ("b",)
        assert db.execute(f"select {total} from ({rows}) where geo='PT'").fetchone() == (None,)
