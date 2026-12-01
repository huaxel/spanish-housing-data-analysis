"""Run from repo root: uv run python explorations/mortgage_registration_gap.py.

Descriptive associations, not matched purchases, LTVs, or rate-shock effects.
"""

from math import sqrt
from statistics import mean, median

import duckdb

from spanish_housing.ols import solve, xtx, xty


def slope(rows, adjusted, weighted):
    x, y = [], []
    for gap, households, supply, growth, sales in rows:
        w = sqrt(sales) if weighted else 1
        x.append([w * v for v in ([1, gap, households, supply] if adjusted else [1, gap])])
        y.append(w * growth)
    return solve(xtx(x), xty(x, y))[1]


def main():
    panel = duckdb.sql("""
        select cpro, anyo, trx_total, hip_viv_num, hip_ticket_miles, eur_m2_libre, hogares
        from 'data/processed/mart_provincia_anual.parquet'
        where cpro between '01' and '50' and anyo between 2021 and 2025 and eur_m2_n_trim=4
    """).fetchall()
    cells = {(i, y): vals for i, y, *vals in panel}
    ids = sorted({i for i, _ in cells})
    assert len(panel) == len(cells) == 245 and len(ids) == 49 and "31" not in ids
    assert all(v is not None and v > 0 for vals in cells.values() for v in vals)
    completions = duckdb.sql("""
        select cpro, sum(viviendas) from 'data/raw/parquet/mivau_terminadas.parquet'
        where anyo between 2023 and 2025 and estado='Terminadas'
          and tipo in ('Libre','Protegida') and cpro between '01' and '50'
        group by cpro having count(viviendas)=72 and count(*)=72
          and count(distinct (anyo, mes, tipo))=72 and min(mes)=1 and max(mes)=12
    """).fetchall()
    units = dict(completions)
    assert set(units) == set(ids) | {"31"}
    rows, area = [], {}
    for i in ids:
        a, b, c, d, e = (cells[i, y] for y in range(2021, 2026))
        sales = a[0] + b[0]
        # One unit of gap = ten fewer mortgage registrations per hundred sales.
        gap = 10 * (1 - (a[1] + b[1]) / sales)
        rows.append(
            (
                gap,
                100 * (e[4] / b[4] - 1),
                100 * units[i] / b[4],
                100 * (e[3] / mean([a[3], b[3]]) - 1),
                sales,
            )
        )
        area[i] = [1000 * r[2] / r[3] for r in (c, d, e)]
    print("Loan-equivalent m²: 2023, 2024, 2025")
    for i in ["28", "08"]:
        print(i, *[round(v, 1) for v in area[i]])
    print("median province", *[round(median(v), 1) for v in zip(*area.values(), strict=True)])
    print("Growth slope (percentage points per 10-point gap): raw, adjusted, adjusted LOO range")
    for weighted in [False, True]:
        loo = [slope(rows[:j] + rows[j + 1 :], True, weighted) for j in range(len(rows))]
        print(
            "sales-weighted" if weighted else "equal weight",
            *[
                round(v, 2)
                for v in [
                    slope(rows, False, weighted),
                    slope(rows, True, weighted),
                    min(loo),
                    max(loo),
                ]
            ],
        )


if __name__ == "__main__":
    main()
