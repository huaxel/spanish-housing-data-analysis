import re
from pathlib import Path

import duckdb

from spanish_housing.europe import SERIES, country_years, decode

ROOT = Path(__file__).resolve().parents[1]


def test_quintile_decoder_uses_codes_not_json_stat_axis_order():
    spec = next(s for s in SERIES if s.dataset == "ilc_lvho07b")
    dims = {
        "freq": ["A"],
        "unit": ["PC"],
        "quant_inc": ["QU5", "QU1", "QU3", "QU2", "QU4"],
        "geo": ["ES"],
        "time": ["2025", "2024"],
    }
    payload = {
        "id": list(dims),
        "size": [len(v) for v in dims.values()],
        "dimension": {d: {"category": {"index": v}} for d, v in dims.items()},
        "value": {"0": 0, "2": 35, "4": 4, "6": 10, "9": 2},
        "status": {"6": "b", "8": "u"},
    }
    assert decode(payload, spec) == {
        ("ES", 2025, "sobrecarga_q1_pct"): (35, None),
        ("ES", 2025, "sobrecarga_q2_pct"): (10, "b"),
        ("ES", 2025, "sobrecarga_q3_pct"): (4, None),
        ("ES", 2025, "sobrecarga_q4_pct"): (None, "u"),
        ("ES", 2024, "sobrecarga_q4_pct"): (2, None),
        ("ES", 2025, "sobrecarga_q5_pct"): (0, None),
    }


def test_profile_uses_the_same_complete_peers_at_all_five_quintiles():
    page = (ROOT / "evidence/pages/europa.md").read_text()
    queries = dict(re.findall(r"```sql (\w+)\n(.*?)\n```", page, re.S))
    values = {
        "ES": [40, 10, 2, 1, 0],
        "DE": [20, 8, 4, 2, 0],
        "PT": [10, 6, 2, 0, 1],
        "FR": [90, 60, 30, 10, None],
    }
    observations = {
        (geo, 2025, f"sobrecarga_q{i}_pct"): (value, "b" if geo == "DE" else None)
        for geo, rates in values.items()
        for i, value in enumerate(rates, start=1)
    }
    with duckdb.connect() as con:
        con.execute("create schema europe")
        con.execute(
            "create table europe.pais_anyo as select unnest(row) from (select unnest(?) as row)",
            [country_years(observations)],
        )
        cut = queries["corte_ue"].replace("${inputs.referencia_ue.value}", "2025")
        peers = queries["quintiles_ue"].replace("${corte_ue}", f"({cut})")
        profile = queries["perfil_quintiles_ue"].replace("${quintiles_ue}", f"({peers})")
        assert [r[2:] for r in con.execute(profile).fetchall()] == [
            (40, 15, 2),
            (10, 7, 2),
            (2, 3, 2),
            (1, 1, 2),
            (0, 0.5, 2),
        ]
        rows = con.execute(f"select geo, grupo, sobrecarga_q1_pct_flag from ({peers})").fetchall()
        assert ("DE", "Referencia", "b") in rows
        assert ("FR", "Incompleto", None) in rows
