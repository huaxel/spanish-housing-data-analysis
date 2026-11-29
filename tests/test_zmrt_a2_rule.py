"""A2 is the same rule with one substitution, and this checks the substitution.

`verdicts_a2` in `artifacts/zmrt_calibration.json` is the evidence behind a
decision nobody has taken yet, so the code producing it must not be a second
rule wearing the first one's name. The claim is narrow and therefore checkable:
the pre-trend gate, the two-cluster floor and the 1.96 threshold are unchanged,
and the only thing that moves is which SE is priced.

So the label is re-derived here from the raw panel — gate, cluster count,
threshold — with no call into `_verdict_a2`, and the two must agree on every
draw. If someone later widens the amendment by touching a branch, this fails
before the artifact can quote a nicer number than the rule would give.
"""

from __future__ import annotations

import importlib.util
import math
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "explorations"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "explorations" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


calib = _load("zmrt_calibration")
did = calib.did

PANELS = 20


def _panels(tau: float) -> list[dict]:
    """The twelve-cluster design, drawn the way `run_design` draws it."""
    rng = random.Random(calib.SEED)
    out = []
    for _ in range(PANELS):
        obs, treated = calib.panel(rng, tau)
        res = did.att_gt(obs, treated, min_treated=2, min_controls=5, boot_reps=0)
        if res.get("overall"):
            out.append((res, len({did.ccaa_of(c) for c in treated})))
    return out


@pytest.mark.parametrize("tau", [0.0, -0.07])
def test_the_a2_label_is_what_the_rule_says_once_the_se_is_substituted(tau):
    checked = 0
    for res, n_ccaas in _panels(tau):
        overall = res["overall"]
        att = overall["att"]
        derived = calib._rho_se(calib.cells_of(res), calib.A2_RHO)
        pre = (res.get("pretrend") or {}).get("t_stat")
        block_pre = overall.get("pretrend_block_t")
        pre_t = block_pre if block_pre is not None else pre

        # The rule, re-derived without touching the amendment's code path.
        # A missing placebo is a failure, not a pass: same branch, same reason.
        if pre_t is None or abs(pre_t) > 1.96:
            expected = "NOT_IDENTIFIABLE_PRETREND"
        elif n_ccaas < 2 or not derived:
            expected = "DIRECTIONAL_ONLY"
        elif abs(att / derived) >= 1.96:
            expected = "ESTIMATE_DETECTED"
        else:
            expected = "ESTIMATE_NULL"

        assert calib._verdict_a2(res, n_ccaas) == expected
        checked += 1
    assert checked >= PANELS - 2, "too few panels had an estimable overall ATT to test with"


def test_the_derived_aggregate_is_the_cell_se_at_rho_zero():
    """The ladder's anchor: rho = 0 has to reproduce the independence form.

    Without this the whole sweep could be off by a factor and still look
    monotone, which is exactly the failure mode a curve is bad at showing.
    """
    for res, _ in _panels(-0.07):
        cell_se = res["overall"].get("se")
        derived = calib._rho_se(calib.cells_of(res), 0.0)
        assert derived is not None
        assert math.isclose(derived, cell_se, rel_tol=1e-9)


def test_a2_is_stricter_than_nothing_and_looser_than_the_bound():
    """Ordering across the ladder, measured on the same panels.

    rho = 1 collapses a cohort's cells into one draw and must be the widest;
    rho = 0 must be the narrowest; and A2's rho = 0.5 must sit between them on
    every single panel rather than on average.
    """
    for res, _ in _panels(-0.07):
        cells = calib.cells_of(res)
        se0 = calib._rho_se(cells, 0.0)
        se_half = calib._rho_se(cells, 0.5)
        se_one = calib._rho_se(cells, 1.0)
        assert se0 <= se_half <= se_one
