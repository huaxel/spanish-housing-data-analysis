import re
from pathlib import Path

import duckdb
import pytest

from spanish_housing.europe import country_years

PAGE = Path(__file__).resolve().parents[1] / "evidence/pages/europa.md"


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

        def query(name, geo):
            sql = expand(name).replace("${inputs.referencia_ue.value}", "2025")
            return con.execute(sql.replace("${inputs.pais_foco_ue.value}", geo)).fetchall()

        es = query("componentes_sobrecarga_ue", "ES")
        assert len(es) == 4 and [r[9] for r in es] == [1, 0, 7.5, 0.4]
        assert query("suma_sobrecarga_ue", "ES")[0] == pytest.approx((8.9, 8.5, 0.4))
        pt = query("componentes_sobrecarga_ue", "PT")
        assert pt[-1][8:10] == ("u", None)
        assert query("suma_sobrecarga_ue", "PT") == []
