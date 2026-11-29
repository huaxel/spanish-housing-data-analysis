"""Offline tests for the ZMRT calibration study.

The estimator and its verdict rule are calibrated against synthetic panels with a
known ATT. These tests pin the machinery (the generator, the design loop, the
per-design reporting) and the measured behaviour of the *artifact*, so a change
that silently breaks calibration fails here rather than surfacing in a document
that quotes the old numbers.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "explorations"))

import zmrt_calibration as cal  # noqa: E402
import zmrt_national as did  # noqa: E402

ARTIFACT = ROOT / "artifacts/zmrt_calibration.json"


def test_generator_builds_staggered_cohorts_with_within_region_controls():
    rng = random.Random(3)
    obs, treated = cal.panel(rng, 0.0, regions=4)
    units = {c for c, _, _ in obs}
    ccaas = {did.ccaa_of(c) for c in units}
    assert ccaas == {"Andalucía", "Aragón", "Asturias", "Baleares"}
    assert set(treated.values()) == {2023, 2024}
    # Every region carries both a treated cohort and untreated markets: without
    # that the within-region comparison, which is the point, cannot exist.
    for ccaa in ccaas:
        region_units = {c for c in units if did.ccaa_of(c) == ccaa}
        assert region_units & set(treated)
        assert region_units - set(treated)
    assert len(obs) == len(units) * len(cal.YEARS)


def test_generator_imposes_exactly_the_requested_effect():
    rng = random.Random(11)
    obs, treated = cal.panel(rng, -0.05, regions=4)
    ymap = {(c, y): v for c, y, v in obs}
    # Idiosyncratic noise is drawn per year, so the step is exact only in
    # expectation: average the treated cohort's change and subtract the
    # controls' to see the imposed effect through the noise.
    diffs, ctrl = [], []
    for code, g in treated.items():
        if g == 2023:
            diffs.append(ymap[(code, 2023)] - ymap[(code, 2022)])
    for code in {c for c, _, _ in obs} - set(treated):
        ctrl.append(ymap[(code, 2023)] - ymap[(code, 2022)])
    assert len(diffs) >= 4 and len(ctrl) >= 4
    assert (sum(diffs) / len(diffs)) - (sum(ctrl) / len(ctrl)) == pytest.approx(-0.05, abs=0.03)


def test_design_loop_reports_the_fields_the_note_quotes():
    # boot_reps >= 20 or the bootstrap reports no SE at all, by design.
    res = cal.run_design(0.0, sims=12, boot_reps=25, regions=12)
    assert res["sims"] == 12
    assert res["tau"] == 0.0
    assert 0.0 <= res["coverage_cell"] <= 1.0
    assert 0.0 <= res["pretrend_reject"] <= 1.0
    assert 0.0 <= res["detection_rate"] <= 1.0
    assert res["claimed_mde"] > 0
    labels = res["verdicts"]
    assert set(labels) <= {
        "NO_DATA",
        "NOT_IDENTIFIABLE_PRETREND",
        "DIRECTIONAL_ONLY",
        "ESTIMATE_DETECTED",
        "ESTIMATE_NULL",
    }
    assert sum(labels.values()) == 12


def test_too_few_regions_never_reaches_a_verdict():
    # Four regions is below the bootstrap floor, so the rule must refuse rather
    # than detect: this is what the floor costs, and it is measured not assumed.
    res = cal.run_design(-0.07, sims=12, boot_reps=25, regions=4)
    assert res["mean_block_se"] is None
    assert res["coverage_block"] is None
    assert res["detection_rate"] == 0.0
    assert "ESTIMATE_DETECTED" not in res["verdicts"]
    assert set(res["verdicts"]) <= {"DIRECTIONAL_ONLY", "NOT_IDENTIFIABLE_PRETREND"}


@pytest.mark.skipif(not ARTIFACT.is_file(), reason="run explorations/zmrt_calibration.py")
def test_artifact_records_a_calibrated_estimator_and_an_oversensitive_gate():
    """The measured facts, pinned.

    On the estimator's best case — never-treated controls, one true effect, no
    staggered-timing traps — the point estimate is unbiased and the intervals are
    close to nominal. What is *not* nominal is the pre-trend gate: it fires on
    about 10% of genuinely flat panels, twice its 5% nominal rate. That is the
    reason a failed placebo in this project is a signal worth investigating, not
    a verdict on its own, and the reason `pretrend_cells` exists.

    If a change to the estimator or the generator moves these numbers, this test
    should fail rather than let the documents keep quoting them.
    """
    data = json.loads(ARTIFACT.read_text())
    results = data["results"]
    assert set(results) == {
        "null",
        "small",
        "headline",
        "pool20",
        "pool20_noiseless_controls",
        "pool20_four_cohorts",
        "pool20_three_cohorts",
        "hetero_three_cohorts",
        "four_regions",
    }
    headline = results["headline"]
    assert headline["bias"] == pytest.approx(-0.000342, abs=1e-5)
    assert headline["coverage_cell"] == 0.91
    assert headline["coverage_block"] == 0.91
    # How far the reported SE sits below the true sampling SD drives both the
    # coverage and the gate, and it is the quantity that scales with the pool.
    assert headline["se_bias_cell"] == -0.087
    assert headline["se_bias_block"] == -0.025
    assert headline["detection_rate"] == 1.0
    # The finding, in numbers: a flat pre-period fails a 5% gate 10% of the time,
    # and repricing the gate with the cluster bootstrap does not change it — so
    # the cause is the pooled statistic, not the SE. Gating on the window nearest
    # the base period, one per cohort, recovers about half the excess.
    assert headline["pretrend_reject"] == 0.10
    assert headline["pretrend_reject_block"] == 0.10
    assert headline["pretrend_reject_single_window"] == 0.07
    assert results["null"]["pretrend_reject"] == 0.10
    # Size at a true zero effect, and the pool of clean panels the gate removes.
    assert results["null"]["verdicts"]["ESTIMATE_DETECTED"] == 22
    assert results["null"]["verdicts"]["NOT_IDENTIFIABLE_PRETREND"] == 30
    # The experiment that refuted "thin control pools cause the gate's excess":
    # quadrupling the pool makes the reported SE *more* optimistic, not less, and
    # every symptom gets worse — coverage down, gate up, and now the effect test
    # itself over-rejects at a true zero effect.
    pool20 = results["pool20"]
    assert pool20["se_bias_cell"] == -0.194
    assert pool20["se_bias_block"] == -0.106
    assert pool20["coverage_cell"] == 0.877
    assert pool20["pretrend_reject"] == 0.137
    assert pool20["verdicts"]["ESTIMATE_DETECTED"] == 30, "size 10% at a zero effect"

    # The mechanism, and the explanation it refuted. A noiseless control arm
    # halves the SE bias and leaves the gate at 13%, so the control arm's own
    # noise is not the cause; independent cohorts push the two instruments apart,
    # with the cluster bootstrap closing on the truth while the cell formula
    # drifts further. Both come from cells sharing markets and a base period.
    quiet = results["pool20_noiseless_controls"]
    assert quiet["se_bias_cell"] == -0.108
    assert quiet["se_bias_block"] == -0.027
    assert quiet["pretrend_reject"] == 0.13
    cohorts = results["pool20_four_cohorts"]
    assert cohorts["se_bias_cell"] == -0.293
    assert cohorts["se_bias_block"] == -0.066
    assert cohorts["pretrend_reject"] == 0.11

    # The brief's question: does a between-cell variance remove the scaling? No
    # single estimator is right, because whether cell dispersion is error or
    # signal is unanswerable from the data. Constant effect: between-cell is the
    # worst of the three. Genuine heterogeneity: between-cell is exact and the
    # cluster bootstrap is 41% conservative.
    flat = results["pool20_three_cohorts"]
    assert flat["se_bias_between"] == -0.254
    assert flat["se_bias_block"] == -0.089
    hetero = results["hetero_three_cohorts"]
    assert hetero["se_bias_between"] == 0.004
    assert hetero["se_bias_block"] == 0.411
    assert hetero["coverage_between"] == 0.94
    # Its estimand is cohort-time weighted (3, 2 and 1 post cells at -3, -6, -9%),
    # which the near-zero bias confirms.
    assert hetero["bias"] == pytest.approx(0.00083, abs=1e-5)
    # With three cohorts the block-priced gate is close to nominal, so part of
    # the headline's excess is a two-cohort artefact of the generator.
    assert flat["pretrend_reject_block"] == 0.07

    # A design below the cluster floor can never produce an estimate label.
    assert results["four_regions"]["mean_block_se"] is None
    assert set(results["four_regions"]["verdicts"]) == {
        "DIRECTIONAL_ONLY",
        "NOT_IDENTIFIABLE_PRETREND",
    }
    assert data["design"]["sims"] == 300
    assert data["_meta"]["script_sha"]
