"""The audit's own arithmetic, recomputed a second way.

`tests/test_effort_invariants.py` guards the ratio helpers with laws drawn over
their domain. Laws catch a wrong shape; they cannot catch a wrong *formulation*
— a self-join that fans out, a window that should have been lagged by twelve,
a weighted mean whose weights are counted twice. `tests/test_claim_audit_surface.py`
holds the audit's prose to its summary, which cannot catch that either: both
sides come from the same expression.

So these tests recompute the same quantities from a different formulation and
require the two to agree. They are the closest thing here to a second
instrument, and they are cheap because the data is already pinned.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

MARTS = ROOT / "data" / "processed" / "marts.duckdb"
CAT = ROOT / "data" / "processed" / "catalonia_rent_control.parquet"
IPC = ROOT / "data" / "raw" / "parquet" / "ipc_ccaa.parquet"
IRAV = ROOT / "data" / "raw" / "parquet" / "irav.parquet"
RENTA = ROOT / "data" / "raw" / "parquet" / "adrh_renta_municipal.parquet"

pytestmark = pytest.mark.skipif(
    not all(p.exists() for p in (MARTS, CAT, IPC, IRAV, RENTA)),
    reason="needs the pinned parquet and the built marts",
)


def _load():
    spec = importlib.util.spec_from_file_location(
        "audit_external_claims_differential", ROOT / "scripts" / "audit_external_claims.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


audit = _load()


@pytest.fixture()
def con():
    duckdb = pytest.importorskip("duckdb")
    connection = duckdb.connect(str(MARTS), read_only=True)
    yield connection
    connection.close()


def test_the_join_keys_cannot_fan_out(con):
    """A duplicated key would inflate every weighted mean built on the join.

    `_esforc_lloguer_sql` joins contracts to incomes on
    (codigo, indicador, anyo) and multiplies by the contract count. If the
    income table carried two rows for one municipio — a second indicator name,
    a re-run appended — every ratio would silently double its own weight.
    """
    incomes = con.execute(
        f"select count(*) from (select codigo, indicador, anyo, count(*) c from '{RENTA}'"
        " group by 1, 2, 3 having c > 1)"
    ).fetchone()[0]
    assert incomes == 0, "the household-income table is not unique on its join key"
    months = con.execute(
        f"select count(*) from (select territorio, anyo, mes, count(*) c from '{IPC}'"
        " group by 1, 2, 3 having c > 1)"
    ).fetchone()[0]
    assert months == 0, "the monthly CPI table is not unique on (territorio, anyo, mes)"


def test_the_monthly_year_on_year_computes_the_same_two_ways(con):
    """`_irav_vs_ipc` self-joins year to year; a lagged window says it again."""
    by_join = dict(
        con.execute(f"select mes, ipc_pct from ({audit._irav_vs_ipc(2026)}) as p").fetchall()
    )
    published = {
        row[0] for row in con.execute(f"select mes from '{IRAV}' where anyo = 2026").fetchall()
    }
    assert set(by_join) == published, "the join lost or invented a month"
    by_window = dict(
        con.execute(
            "select mes, pct from ("
            "  select anyo, mes,"
            "    100.0 * ipc / lag(ipc, 12) over (order by anyo * 100 + mes) - 100.0 as pct"
            f"  from '{IPC}' where territorio = 'Nacional'"
            ") where anyo = 2026"
        ).fetchall()
    )
    for month, joined in by_join.items():
        assert joined == pytest.approx(by_window[month], abs=1e-9), month
    # And the published index cannot exceed the year-on-year CPI it derives from:
    # the IRAV is a minimum of three rates, two of which are CPI-based.
    assert all(
        con.execute(
            f"select irav_pct from '{IRAV}' where anyo = 2026 and mes = {month}"
        ).fetchone()[0]
        <= by_window[month] + 1e-9
        for month in published
    ), "the IRAV sits above the CPI it is defined as a floor of"


def test_the_effort_ratio_survives_a_two_level_aggregation(con):
    """Aggregate per municipio first, then weight: the same number, other route.

    The helper multiplies inside a single `sum(...)/sum(...)`. Restating it as
    a per-municipio ratio weighted by its contracts is a different execution
    plan over the same definition, so a fan-out or a double count shows up as
    a disagreement rather than hiding in one expression.
    """
    label = "2026Q2"
    helper = con.execute(audit._esforc_lloguer_sql("1=1", label)).fetchone()[0]
    two_level = con.execute(
        "select 100.0 * sum(contractes * ratio) / sum(contractes) from ("
        "  select x.contractes as contractes, x.lloguer_eur * 12.0 / r.renta_eur as ratio"
        f"  from '{CAT}' x join '{RENTA}' r on r.codigo = x.codi"
        "    and r.indicador = 'neta_hogar' and r.anyo = 2024"
        f"  where x.quarter_label = '{label}'"
        "    and x.lloguer_eur is not null and x.contractes > 0"
        ")"
    ).fetchone()[0]
    assert helper == pytest.approx(two_level, abs=1e-9)
    assert 15.0 < helper < 35.0, "the ratio left the range a contract rent can occupy"


def test_a_quarter_mean_is_the_mean_of_its_three_months(con):
    """`_ipc_quarter_mean` is a mean of annual rates; `avg()` over a window agrees."""
    for trimestre in (1, 2, 3):
        quarters = audit._ipc_quarter_mean_sql("Nacional", 2026, trimestre)
        first = 3 * trimestre - 2
        windows = (
            "select avg(pct) from ("
            "  select anyo, mes,"
            "    100.0 * ipc / lag(ipc, 12) over (order by anyo * 100 + mes) - 100.0 as pct"
            f"  from '{IPC}' where territorio = 'Nacional'"
            f") where anyo = 2026 and mes between {first} and {first + 2}"
        )
        assert con.execute(quarters).fetchone()[0] == pytest.approx(
            con.execute(windows).fetchone()[0], rel=1e-12
        ), trimestre
    # An incomplete quarter must refuse rather than average the months it has:
    # a mean of two months dressed as a quarter is exactly the denominator
    # error this audit exists to catch in other people's copy.
    partial = con.execute(audit._ipc_quarter_mean_sql("Nacional", 2026, 4)).fetchone()[0]
    assert partial is None, "the fourth quarter has no mean until its third month is published"
