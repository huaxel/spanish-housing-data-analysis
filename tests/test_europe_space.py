import re
from pathlib import Path

import duckdb

from spanish_housing.europe import country_years

ROOT = Path(__file__).resolve().parents[1]


def test_overcrowding_reference_requires_both_denominators_and_excludes_spain():
    page = (ROOT / "evidence/pages/europa.md").read_text()
    queries = dict(re.findall(r"```sql (\w+)\n(.*?)\n```", page, re.S))
    total = "hacinamiento_total_pct"
    market = "hacinamiento_alquiler_mercado_pct"
    observations = {
        ("ES", 2025, total): (10, None),
        ("ES", 2025, market): (21, None),
        ("PT", 2025, total): (0, None),
        ("PT", 2025, market): (15, None),
        ("DE", 2025, total): (10, None),
        ("DE", 2025, market): (35, "b"),
        ("FR", 2025, total): (95, None),
    }
    with duckdb.connect() as con:
        con.execute("create schema europe")
        con.execute(
            "create table europe.pais_anyo as select unnest(row) from (select unnest(?) as row)",
            [country_years(observations)],
        )
        cut = queries["corte_ue"].replace("${inputs.referencia_ue.value}", "2025")
        rows = queries["hacinamiento_ue"].replace("${corte_ue}", f"({cut})")
        summary = queries["referencia_hacinamiento_ue"].replace("${hacinamiento_ue}", f"({rows})")
        assert con.execute(summary).fetchone() == (10, 21, 5, 25, 2)
        assert con.execute(f"select {market}_flag from ({rows}) where geo = 'DE'").fetchone() == (
            "b",
        )
        assert con.execute(f"select {market} from ({rows}) where geo = 'FR'").fetchone() == (None,)
