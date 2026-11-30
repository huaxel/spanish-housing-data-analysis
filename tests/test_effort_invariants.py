"""Laws the audit's effort arithmetic has to obey, checked by generation.

The record tests compare each helper's output against a stored number, and
that is not enough for the newest ones. `_esforc_lloguer_sql`,
`_esforc_share_sql` and `_cat_real` combine three pinned files (the register,
the income atlas, the monthly CPI) with a weighting, a threshold and a
deflator; the stored number in a record was produced by the same expression,
so a slip in it is written into the expectation too and the two agree while
both are wrong. That is not hypothetical: this audit has shipped a
mis-parenthesised rate expression and a padded decimal in the last two
passes, and only a human reading the output caught either.

So these tests assert laws instead of values, over cases drawn from a fixed
seed: a change that keeps every stored number but breaks the algebra shows
up here. The generator is `random.Random` with a constant seed rather than
Hypothesis, because the project pins a stdlib-only, offline test run.

Each law is checked on its own domain. The effort helpers are only ever used
with Catalan municipios, and the household-over-person income ordering that
one of them relies on has exactly one exception in the 8.052 Spanish
municipios the atlas covers (a 9.140 € inversion, outside Cataluña), so the
law is asserted where the code runs and the exception is asserted as a fact.
"""

from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

MARTS = ROOT / "data" / "processed" / "marts.duckdb"
INCOME = ROOT / "data" / "raw" / "parquet" / "adrh_renta_municipal.parquet"

pytestmark = pytest.mark.skipif(
    not (MARTS.exists() and INCOME.exists()), reason="marts or income atlas not built"
)

SEED = 20261130


def _load():
    spec = importlib.util.spec_from_file_location(
        "audit_external_claims_invariants", ROOT / "scripts" / "audit_external_claims.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


audit = _load()


@pytest.fixture(scope="module")
def con():
    duckdb = pytest.importorskip("duckdb")
    connection = duckdb.connect(str(MARTS), read_only=True)
    yield connection
    connection.close()


def _quarter_labels(con) -> list[str]:
    """Quarters on the helpers' domain: the register since 2023.

    The register reaches back to 2002, but these ratios divide a rent by an
    income pinned to 2024, so a 2006 quarter is not a case this code is
    written for — it is an outside-the-domain input, and drawing one would
    test the generator rather than the arithmetic.
    """
    rows = con.execute(
        "select distinct quarter_label from read_parquet(?) "
        "where contractes > 0 and lloguer_eur is not null and quarter_label >= '2023Q1' "
        "order by 1",
        [str(ROOT / "data" / "processed" / "catalonia_rent_control.parquet")],
    ).fetchall()
    return [row[0] for row in rows]


def _municipios(con, label: str) -> list[str]:
    rows = con.execute(
        "select distinct codi from read_parquet(?) "
        "where quarter_label = ? and contractes > 0 and lloguer_eur is not null order by 1",
        [str(ROOT / "data" / "processed" / "catalonia_rent_control.parquet"), label],
    ).fetchall()
    return [row[0] for row in rows]


def _cases(con, count: int):
    """A deterministic mix of quarters and municipality sets."""
    rng = random.Random(SEED)
    labels = _quarter_labels(con)
    fixed = ["1 = 1", "wave in (1, 2)", "wave = 0", "codi = '08019'", "provincia = 'Barcelona'"]
    drawn = []
    for index in range(count):
        label = labels[rng.randrange(len(labels))]
        if index < len(fixed):
            drawn.append((label, fixed[index]))
            continue
        pool = _municipios(con, label)
        chosen = [pool[rng.randrange(len(pool))] for _ in range(rng.randint(1, 4))]
        quoted = ", ".join(f"'{code}'" for code in sorted(set(chosen)))
        drawn.append((label, f"codi in ({quoted})"))
    return drawn


def test_the_share_falls_as_the_line_rises(con):
    """A threshold defines a nested set: raising it can never include more.

    Catches a helper that drops the threshold, compares it in the wrong units
    (a share against a percentage) or counts contracts without the join.
    """
    for label, where in _cases(con, 10):
        shares = [
            con.execute(audit._esforc_share_sql(where, label, thr=thr)).fetchone()[0]
            for thr in (0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45)
        ]
        for previous, following in zip(shares, shares[1:], strict=False):
            assert following <= previous + 1e-9, (
                f"share rose with the threshold in {label} / {where}: {shares}"
            )


def test_the_share_runs_from_everything_to_nothing(con):
    """At a zero line every contract counts; at 100% of income, none does.

    The second boundary is a fact about these rents and incomes rather than
    arithmetic: the most expensive contract in the register costs 31,6% of its
    municipio's net household income, so 100% is comfortably above the top.
    """
    for label, where in _cases(con, 6):
        everything = con.execute(audit._esforc_share_sql(where, label, thr=0.0)).fetchone()[0]
        nothing = con.execute(audit._esforc_share_sql(where, label, thr=1.0)).fetchone()[0]
        assert everything == pytest.approx(100.0), f"not every contract counted in {label}/{where}"
        assert nothing == pytest.approx(0.0), (
            f"a contract sits above 100% of income in {label}/{where}"
        )


def test_a_household_denominator_always_reads_lower_than_a_single_wage(con):
    """Where the code runs, net household income exceeds one person's gross pay.

    That is the arithmetic behind the audit's central 2026 finding, and it is
    a fact of the atlas rather than a law of the universe: one Spanish
    municipio (outside Cataluña) inverts it, which the next test pins.
    """
    for label, where in _cases(con, 10):
        household = con.execute(audit._esforc_lloguer_sql(where, label)).fetchone()[0]
        person = con.execute(
            audit._esforc_lloguer_sql(where, label, indicador="bruta_persona")
        ).fetchone()[0]
        assert household < person, (
            f"household effort {household} did not read below single-wage {person} "
            f"in {label} / {where}"
        )


def test_the_income_ordering_holds_for_every_catalan_municipio(con):
    """The precondition of the previous law, and its one documented exception."""
    catalan = con.execute(
        "with m as (select x.codi,"
        " max(case when r.indicador='neta_hogar' then r.renta_eur end) as household,"
        " max(case when r.indicador='bruta_persona' then r.renta_eur end) as person"
        " from read_parquet(?) x join read_parquet(?) r"
        " on r.codigo = x.codi and r.anyo = 2024 group by 1)"
        " select count(*) filter (where household <= person), min(household - person)"
        " from m where household is not null and person is not null",
        [
            str(ROOT / "data" / "processed" / "catalonia_rent_control.parquet"),
            str(INCOME),
        ],
    ).fetchone()
    assert catalan[0] == 0, "a Catalan municipio earns less per household than one wage"
    assert catalan[1] > 0

    national = con.execute(
        "select count(*) filter (where household <= person) from ("
        " select codigo,"
        " max(case when indicador='neta_hogar' then renta_eur end) as household,"
        " max(case when indicador='bruta_persona' then renta_eur end) as person"
        " from read_parquet(?) where anyo = 2024 group by 1) t"
        " where household is not null and person is not null",
        [str(INCOME)],
    ).fetchone()[0]
    assert national == 1, (
        "the atlas's single inverted municipio moved; the ordering law's domain "
        "changed and the previous test's scope needs revisiting"
    )


def test_real_nominal_and_inflation_reconstruct_each_other(con):
    """Deflating is a quotient of ratios, so the three terms must close.

    (1 + real)(1 + cpi) = (1 + nominal) to the last bit is the identity that
    distinguishes the correct algebra from the plausible one: subtracting the
    two percentages also gives a smaller real number, so only the identity
    catches it.
    """

    def _window(q0: str, q1: str) -> tuple[str, str, int, int, int, int]:
        """A quarter pair, deflated by the CPI of each quarter's closing month."""
        return (q0, q1, int(q0[:4]), 3 * int(q0[-1]), int(q1[:4]), 3 * int(q1[-1]))

    rng = random.Random(SEED + 1)
    windows = [
        _window("2024Q1", "2025Q4"),
        _window("2024Q4", "2025Q4"),
        _window("2023Q1", "2026Q2"),
    ]
    rows = _quarter_labels(con)
    for _ in range(6):
        first, later = sorted((rows[rng.randrange(len(rows))], rows[rng.randrange(len(rows))]))
        windows.append(_window(first, later))

    for q0, q1, a0, m0, a1, m1 in windows:
        nominal = con.execute(audit._cat_rent("1 = 1", q0, q1)).fetchone()[0]
        real = con.execute(audit._cat_real("1 = 1", q0, q1, a0, m0, a1, m1)).fetchone()[0]
        inflation = con.execute(audit._ipc_change_sql("Cataluña", a0, m0, a1, m1)).fetchone()[0]
        left = (1 + real / 100.0) * (1 + inflation / 100.0)
        right = 1 + nominal / 100.0
        assert left == pytest.approx(right, rel=1e-9), (
            f"the deflator does not close for {q0}->{q1}: nominal {nominal}, real {real}, "
            f"inflation {inflation}"
        )
        if inflation > 0:
            assert real < nominal, f"positive inflation did not lower the real change: {q0}->{q1}"


def test_the_weighted_mean_stays_inside_its_own_municipios(con):
    """A mean of ratios lies between the smallest and the largest of them.

    This is the law that catches a dropped weight, and the first attempt at
    this test did not: comparing the weighted mean to the unweighted one only
    proves they differ, and dividing the same numerator by `count(*)` instead
    of `sum(contractes)` scales the answer to 1.800% while staying far from
    the unweighted figure. A bound cannot be scaled past.
    """
    for label in ("2026Q2", "2025Q4"):
        weighted = con.execute(audit._esforc_lloguer_sql("1 = 1", label)).fetchone()[0]
        lowest, highest = con.execute(
            "select min(r.lloguer_eur * 12.0 / i.renta_eur),"
            " max(r.lloguer_eur * 12.0 / i.renta_eur)"
            f" from '{audit.CAT}' r join '{audit.RENTA_HOGAR}' i on i.codigo = r.codi"
            " and i.indicador = 'neta_hogar' and i.anyo = 2024"
            f" where r.quarter_label = '{label}' and r.lloguer_eur is not null"
            " and r.contractes > 0"
        ).fetchone()
        low, high = 100.0 * lowest, 100.0 * highest
        assert low <= weighted <= high, (
            f"weighted effort {weighted} escaped its municipios' range [{low}, {high}] in {label}"
        )
        # And the weights are not decorative: they move the answer several points.
        unweighted = con.execute(
            "select 100.0 * avg(r.lloguer_eur * 12.0 / i.renta_eur)"
            f" from '{audit.CAT}' r join '{audit.RENTA_HOGAR}' i on i.codigo = r.codi"
            " and i.indicador = 'neta_hogar' and i.anyo = 2024"
            f" where r.quarter_label = '{label}' and r.lloguer_eur is not null"
            " and r.contractes > 0"
        ).fetchone()[0]
        assert abs(weighted - unweighted) > 1.0, (
            f"weighted {weighted} and unweighted {unweighted} coincide, so the helper's "
            f"weights could have been dropped unnoticed in {label}"
        )
