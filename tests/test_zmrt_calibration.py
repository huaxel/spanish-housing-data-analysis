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


# The whole file reads the calibration artifact, which is git-ignored: on a fresh
# checkout there is nothing to check against, so these skip rather than pass.
pytestmark = pytest.mark.skipif(
    not ARTIFACT.is_file(), reason="run explorations/zmrt_calibration.py"
)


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
        "at_mde",
        "pool20",
        "pool20_noiseless_controls",
        "pool20_four_cohorts",
        "pool20_three_cohorts",
        "hetero_three_cohorts",
        "unequal_cohorts",
        "lone_cohort",
        "pool20_ar08",
        "national_shape",
        "national_shape_a2_null",
        "national_shape_a2_at_block_mde",
        "national_shape_a2_at_own_mde",
        "four_regions",
        "artifact_shape_null",
        "artifact_shape_slope_half",
        "artifact_shape_slope_one",
        "artifact_shape_slope_two",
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
    # At its own advertised 80%-power MDE (2.802 x the mean block SE), the effect
    # test fires 78.7% of the time — the label is honest for the test. The rule
    # fires 70.7%, because it also requires the gate to pass, and the gate fails
    # on 10% of flat pre-periods. So `2.802 x se` overstates the rule's power by
    # ~9 pp, which is the label the verdict actually prints.
    at_mde = results["at_mde"]
    assert at_mde["tau_over_claimed_mde"] == 1.0
    assert at_mde["detection_rate"] == 0.787
    # The |t| test fires on 78.7%; the *rule* cannot print that as a verdict any
    # more, because amendment A1 refuses a block SE whose replicates carried
    # under 0.90 of the reported estimand's weight and every calibrated design is
    # twelve clusters with one cohort per cluster. Reported rather than papered
    # over: the label this section used to pin (ESTIMATE_DETECTED in 70.7%) is
    # now unreachable at every shape in this battery.
    assert "ESTIMATE_DETECTED" not in at_mde["verdicts"]
    assert at_mde["verdicts"]["DIRECTIONAL_ONLY"] == 270
    # The finding, in numbers: a flat pre-period fails a 5% gate 10% of the time,
    # and repricing the gate with the cluster bootstrap does not change it — so
    # the cause is the pooled statistic, not the SE. Gating on the window nearest
    # the base period, one per cohort, recovers about half the excess.
    assert headline["pretrend_reject"] == 0.10
    assert headline["pretrend_reject_block"] == 0.10
    assert headline["pretrend_reject_single_window"] == 0.07
    assert results["null"]["pretrend_reject"] == 0.10
    # Size at a true zero effect, and the pool of clean panels the gate removes.
    assert "ESTIMATE_DETECTED" not in results["null"]["verdicts"]
    assert results["null"]["verdicts"]["DIRECTIONAL_ONLY"] == 270
    assert results["null"]["verdicts"]["NOT_IDENTIFIABLE_PRETREND"] == 30
    # The national shape: seventeen clusters, Cataluña holding 271 of 411 treated
    # markets. The point estimate is unbiased, and every pricing route is
    # unreliable in a different way - which is why the verdict refuses all of them.
    national = results["national_shape"]
    assert national["sims"] == 200
    assert national["mean_att"] == pytest.approx(-0.069843, abs=1e-5)
    # A1 coverage is a property of the geometry, not of the draw: identical in
    # every panel, and far below the 0.90 floor it has to clear.
    assert national["a1_coverage_mean"] == 0.702
    assert national["a1_coverage_min"] == 0.702
    assert national["a1_floor_met"] == 0.0
    assert set(national["verdicts"]) == {"DIRECTIONAL_ONLY", "NOT_IDENTIFIABLE_PRETREND"}
    assert national["verdicts"]["DIRECTIONAL_ONLY"] == 151
    # The finding the forecast did not anticipate: at this shape the cluster
    # bootstrap is *worse* than the cell SE it was meant to repair.
    assert national["coverage_block"] == 0.735
    assert national["coverage_cell"] == 0.87
    assert national["se_bias_block"] == pytest.approx(-0.418, abs=1e-3)
    assert national["se_bias_cell"] == pytest.approx(-0.228, abs=1e-3)
    # What the declined amendment A2 would do to the rule itself, measured on the
    # same panels. The first version of this measurement substituted only the
    # effect SE and left the pre-trend gate priced by the block bootstrap, which
    # made A2 look like it changed nothing about identifiability; 11 gate
    # failures, not 49, is what pricing the gate at rho = 1/2 gives, and the
    # difference is the whole of that mistake.
    assert national["pretrend_reject_block"] == 0.245
    assert national["pretrend_reject_shared"] == 0.055
    assert national["verdicts_a2"] == {"ESTIMATE_DETECTED": 189, "NOT_IDENTIFIABLE_PRETREND": 11}
    a2_null = results["national_shape_a2_null"]
    assert a2_null["verdicts_a2"] == {
        "ESTIMATE_DETECTED": 8,
        "ESTIMATE_NULL": 181,
        "NOT_IDENTIFIABLE_PRETREND": 11,
    }
    a2_block = results["national_shape_a2_at_block_mde"]
    assert a2_block["verdicts_a2"]["ESTIMATE_DETECTED"] == 130
    assert a2_block["verdicts_a2"]["ESTIMATE_NULL"] == 59
    # And at A2's own quoted MDE, where the 2.802 constant promises 80%: it
    # delivers 76%, the same optimism the block-SE row already documents.
    a2_own = results["national_shape_a2_at_own_mde"]
    assert a2_own["verdicts_a2"]["ESTIMATE_DETECTED"] == 152
    assert a2_own["verdicts_a2"]["ESTIMATE_NULL"] == 37
    # The price: A2's own 80%-power MDE at this shape is 2.56 pp, 60% wider than
    # the 1.60 pp the refused block SE would have quoted. So the rule's quoted
    # MDE is not A2's MDE, and the note has to say which is which.
    assert a2_own["mean_derived_se"] == pytest.approx(0.009138, abs=1e-6)
    assert a2_own["derived_mde_80pct_power"] == pytest.approx(0.0256, abs=1e-4)
    assert national["mean_block_se"] == pytest.approx(0.005712, abs=1e-6)
    assert national["claimed_mde"] == pytest.approx(0.016006, abs=1e-5)

    # The experiment that refuted "thin control pools cause the gate's excess":
    # quadrupling the pool makes the reported SE *more* optimistic, not less, and
    # every symptom gets worse — coverage down, gate up, and now the effect test
    # itself over-rejects at a true zero effect.
    pool20 = results["pool20"]
    assert pool20["se_bias_cell"] == -0.194
    assert pool20["se_bias_block"] == -0.106
    assert pool20["coverage_cell"] == 0.877
    assert pool20["pretrend_reject"] == 0.137
    # Size 10% at a true zero effect is still measured — by the raw statistic,
    # because A1 denies the rule the SE it would have used to print it.
    assert "ESTIMATE_DETECTED" not in pool20["verdicts"]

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


def test_the_gate_has_almost_no_power_where_the_real_artifact_uses_it():
    """The gate's power, at the placebo shape the register check actually has.

    Every other design draws twelve CCAAs and so pools 24 placebo cells. The
    real artifact has one CCAA, one cohort and two nested windows: two cells,
    which is also why its block SE is refused. `artifact_shape_*` re-runs the
    calibration at that shape, with a known differential pre-trend in the treated
    arm, so the gate is measured on its own job — catching a violation — rather
    than only on its false-failure rate.

    What it shows is worse than an over-sensitive gate. At that shape the gate
    fires on 15.7% of flat pre-periods, and a violation of half a percentage
    point per year is *less* likely to be caught (13.0%) than a flat pre-period
    is to be flagged: the gate cannot separate the two. Even 1 pp/yr only raises
    it to 20.3%, and the last-window variant — the "fix" the review brief asked
    about — stays at its own false-failure rate all the way to 1 pp/yr (9.3%
    against 9.7%). Not until 2 pp/yr does the pooled gate reach 37%.

    This is the reason the register check's flat placebo is weak evidence and the
    sensitivity battery carries the argument instead. It is a statement about two
    nested cells with one treated cluster, not about the treatment.
    """
    data = json.loads(ARTIFACT.read_text())
    results = data["results"]
    flat = results["artifact_shape_null"]
    half = results["artifact_shape_slope_half"]
    one = results["artifact_shape_slope_one"]
    two = results["artifact_shape_slope_two"]

    # Its placebo structure matches the real artifact, and the bootstrap refuses.
    assert flat["sims"] == 300
    assert flat["mean_block_se"] is None
    assert set(flat["verdicts"]) == {"DIRECTIONAL_ONLY", "NOT_IDENTIFIABLE_PRETREND"}

    # A flat pre-period fails a 5% gate about three times too often here, worse
    # than the twelve-CCAA shape's 10% — and the cell SE is 23% too tight.
    assert flat["pretrend_reject"] == 0.157
    assert flat["pretrend_reject_single_window"] == 0.097
    assert flat["se_bias_cell"] == -0.234
    assert flat["coverage_cell"] == 0.843

    # A real violation no larger than half a point per year is caught less often
    # than a flat pre-period is flagged, so the gate has no power to speak of.
    assert half["pretrend_reject"] == 0.13
    assert half["pretrend_reject"] < flat["pretrend_reject"]

    # One point per year barely moves it, and the single-window variant is stuck
    # at its own false-failure rate.
    assert one["pretrend_reject"] == 0.203
    assert one["pretrend_reject_single_window"] == 0.093
    assert abs(one["pretrend_reject_single_window"] - flat["pretrend_reject_single_window"]) < 0.01

    # Only a two-point-per-year violation is caught often enough to matter, and
    # even then the gate misses most violations.
    assert two["pretrend_reject"] == 0.37
    assert two["pretrend_reject"] < 0.5


def test_the_shared_arm_brackets_the_truth_from_above():
    """The cell SE is too narrow and the shared-arm SE too wide, by measurement.

    Every cell of a cohort reuses the same treated markets and the same base
    period, so their error is common rather than independent. Pricing it as
    common (`se_shared_arm`) is the opposite mistake to pricing it as
    independent (`se`), and the calibration says where each lands: `se` is
    8.7-29.3% short of the true SD with 84-91% coverage, the derived rho = 1/2
    member is within -8.4% to +4.3% with 90-96%, and the rho = 1 limit is 1.4-22.1%
    over with 94-98%. In every design the three are ordered cell < derived <
    bound — that ordering is the finding, and it is why this note reports a
    bracket rather than a single interval.

    The last assertion is the honest cost of repairing the gate's size. Pricing
    the pooled placebo with the shared arm takes its false-failure rate from
    15.7% to 3.0% at the artifact's own shape — and drops its power against a
    1 pp/yr violation from 20.3% to 4.3%. A gate that is nearly never wrong and
    nearly never right is not a diagnostic either way.
    """
    data = json.loads(ARTIFACT.read_text())
    results = data["results"]

    # The ordering, in every design that can price all three: the cell SE is the
    # narrowest, the derived shared arm sits inside it, the strict bound above.
    bracketed = 0
    for row in results.values():
        if row["se_bias_cell"] is None or row["se_bias_shared"] is None:
            continue
        assert row["se_bias_cell"] < row["se_bias_shared"] < row["se_bias_shared_upper"], row
        bracketed += 1
    assert bracketed >= 12

    # Two members of one family: rho = 1/2 from the base-period algebra, and
    # rho = 1 as the limit in which a cohort's cells are a single draw.
    null = results["null"]
    assert null["se_bias_shared"] == 0.043
    assert null["coverage_shared"] == 0.947
    assert null["pretrend_reject_shared"] == 0.03
    assert null["se_bias_shared_upper"] == 0.159
    assert null["coverage_shared_upper"] == 0.967
    assert null["pretrend_reject_shared_upper"] == 0.017

    # Twenty controls is the national run's regime.
    pool20 = results["pool20"]
    assert pool20["se_bias_shared"] == -0.084
    assert pool20["coverage_shared"] == 0.933
    assert pool20["pretrend_reject_shared"] == 0.077
    assert pool20["se_bias_shared_upper"] == 0.014

    shape = results["artifact_shape_null"]
    assert shape["se_bias_shared"] == -0.073
    assert shape["coverage_shared"] == 0.9
    assert shape["pretrend_reject_shared"] == 0.073
    assert shape["se_bias_shared_upper"] == 0.064

    # Pricing the gate this way halves its excess rather than repairing it, and
    # the strict bound takes it below nominal — at the cost of power.
    one = results["artifact_shape_slope_one"]
    assert one["pretrend_reject"] == 0.203
    assert one["pretrend_reject_shared"] == 0.1
    assert one["pretrend_reject_shared_upper"] == 0.067


def test_unequal_cohorts_make_the_estimand_the_largest_cohorts_effect():
    """What the national ATT will actually be, now that cohort sizes differ.

    Every other design gives each cohort the same number of markets, and with
    equal sizes every weighting convention agrees — so the estimand's definition
    was unfalsifiable. Here the cohorts hold 9, 3 and 1 markets per region with
    effects -3%, -6% and -9%: a simple average over cohorts is -6.0%, but the
    cell weight is treated markets x post periods, 108 : 24 : 4, which puts the
    truth at -3.71%. The estimator lands at -3.58%, and that near-zero
    `bias_vs_expected` is the evidence: it is cohort-time weighted, so a national
    ATT is close to its largest designating region's effect.

    The bootstrap is conservative here (+50.8%, covering 98%), which is the
    opposite direction from the equal-size designs — worth knowing before anyone
    calls it "slightly optimistic" as a general property.
    """
    data = json.loads(ARTIFACT.read_text())
    row = data["results"]["unequal_cohorts"]
    assert row["expected_att"] == -0.0371
    assert row["mean_att"] == pytest.approx(-0.0371, abs=2e-3)
    assert row["bias_vs_expected"] == pytest.approx(0.0013, abs=1e-3)
    # Not the input tau (-5.0%), and not the simple cohort average (-6.0%).
    assert row["mean_att"] > -0.045
    assert row["bias"] > 0.01
    assert row["se_bias_block"] == 0.508
    assert row["coverage_block"] == 0.98


def test_a_cohort_that_is_a_single_cluster_breaks_the_bootstrap():
    """The renormalisation defect, measured in the only regime that reaches it.

    `_overall_att` renormalises over the cohorts a bootstrap draw still contains,
    so when a draw drops a whole cohort the estimand moves between draws. With
    four clusters per cohort that happens (3/4)**12 = 3% of the time and the
    bootstrap is a few per cent off; here one cohort is a single region holding
    most of the treated markets — Cataluña in the national register — and a draw
    omits it (11/12)**12 = 35% of the time. The bootstrap then understates the
    true SD by 29.7% and covers 80%, and the block-priced gate over-rejects at
    14.5%. An honest national run either keeps every cohort above one cluster or
    reports this bracket rather than a single interval.
    """
    data = json.loads(ARTIFACT.read_text())
    lone = data["results"]["lone_cohort"]
    assert lone["se_bias_block"] == -0.297
    assert lone["coverage_block"] == 0.8
    assert lone["pretrend_reject_block"] == 0.145
    # The same estimator on cohorts of four clusters each is far closer.
    four = data["results"]["pool20_four_cohorts"]
    assert four["se_bias_block"] == -0.066
    assert lone["se_bias_block"] < four["se_bias_block"]
    # And the shared-arm statistics, which do not resample, hold up here.
    assert lone["coverage_shared"] == 0.925
    assert lone["coverage_shared_upper"] == 0.955
    assert lone["coverage_shared"] > lone["coverage_block"]


def test_the_within_group_correlation_cannot_be_derived_only_measured():
    """rho = 0.5 comes from the algebra; the truth needs 0.75, and that gap is a gap.

    Two cells of a cohort share exactly one draw — the base period — so their
    covariance is s2(1/n_t + 1/n_c) against each cell's own 2*s2(1/n_t + 1/n_c),
    i.e. rho = 1/2. Independently of that derivation, the calibration prices the
    whole curve against a known true SD, and 0.5 understates: coverage 76-91% at
    rho = 0.5 against 84-96% at 0.75 and 91-99% at 1.0.

    The missing third is not noise in the simulation: the cells of *different*
    cohorts also share the control arm and the base period, and this model sets
    cross-group correlation to zero. So the correlation structure is not
    identified from the design alone, which is why the estimator reports the
    empirically-validated shared-arm estimate and its strict bound rather than a
    derived rho. This test exists so that a future round cannot quietly replaces
    measurement with the prettier derivation.
    """
    data = json.loads(ARTIFACT.read_text())
    results = data["results"]

    null = results["null"]["rho_curve"]
    assert null["0.0"] == {"bias": -0.087, "coverage": 0.91}
    assert null["0.5"] == {"bias": 0.043, "coverage": 0.947}
    assert null["0.75"] == {"bias": 0.102, "coverage": 0.963}
    assert null["1.0"] == {"bias": 0.159, "coverage": 0.967}
    # rho = 0 is exactly the independence form the estimator uses, which is what
    # makes the endpoints comparable rather than a different statistic.
    assert null["0.0"] == {
        "bias": results["null"]["se_bias_cell"],
        "coverage": results["null"]["coverage_cell"],
    }

    # Bias rises monotonically in rho in every design, and the derived value sits
    # between the endpoints rather than at either. Coverage is only asserted where
    # the point estimate is unbiased: the `pre_slope` designs violate parallel
    # trends on purpose, so their intervals miss for a reason that is not the SE.
    for name, row in results.items():
        curve = row["rho_curve"]
        biases = [curve[str(r)]["bias"] for r in (0.0, 0.25, 0.5, 0.75, 1.0)]
        assert biases == sorted(biases), (name, biases)
        if row["tau"] == 0 or "hetero" in name or "unequal" in name:
            assert curve["0.5"]["coverage"] >= 0.9, name

    pool20 = results["pool20"]["rho_curve"]
    assert pool20["0.5"] == {"bias": -0.084, "coverage": 0.933}
    assert pool20["0.75"] == {"bias": -0.034, "coverage": 0.943}


def test_the_register_shape_is_calibrated_on_its_own_structure():
    """The numbers the register quotes, measured on the register's shape at last.

    Every other design is annual, so its cells are one per year and the register's
    sixteen-from-two-groups structure could only be inherited. `register_shape`
    rebuilds it exactly — 200 synthetic panels of 310 markets over 2019Q1-2026Q2,
    waves in 2024Q2 and 2024Q4, one CCAA — and confirms the structure matches the
    artifact cell for cell (16 post cells, 6 placebo cells at k = -2, -3, -4).

    On that shape the cell SE is not "a bit narrow": it is 53.4% short of the true
    SD and its 95% interval contains the truth 64.5% of the time. The derived
    rho = 1/2 figure is -1.5% with 94.0% coverage, and the market-block bootstrap
    the register quotes is +4.7% with 95.5%. So the register's t ~ -6 rests on two
    legs that both hold on its own structure, and the cell SE it used to quote
    would have been wrong by far more than "about half".
    """
    data = json.loads(ARTIFACT.read_text())
    shape = data["register_shape"]
    null = shape["null"]
    assert null["cells"] == 16
    assert null["placebos"] == 6
    assert null["sims"] == 200
    assert null["bias"] == pytest.approx(0.0, abs=1e-4)

    assert null["cell"] == {"mean_se": 0.001229, "bias": -0.534, "coverage": 0.645}
    assert null["shared"] == {"mean_se": 0.002597, "bias": -0.015, "coverage": 0.94}
    assert null["block"] == {"mean_se": 0.002761, "bias": 0.047, "coverage": 0.955}

    # The two legs the register leans on are within 10% of each other and both
    # cover at the nominal rate; the cell SE covers two thirds of the time.
    assert abs(null["shared"]["mean_se"] / null["block"]["mean_se"] - 1) < 0.10
    assert null["shared"]["coverage"] >= 0.92
    assert null["block"]["coverage"] >= 0.92
    assert null["cell"]["coverage"] < 0.7
    # And the ordering of the family survives at this shape too.
    assert null["cell"]["bias"] < null["shared"]["bias"] < null["upper"]["bias"]

    # A -7% effect on the same structure is detected and stays centred.
    effect = shape["effect"]
    assert effect["mean_att"] == pytest.approx(-0.07, abs=2e-3)


def test_cluster_robust_inference_is_not_a_usable_se_for_this_aggregate():
    """The review's suggested "better tool", measured, and why it fails.

    `wild_cluster_gt` was built to give a national run with a handful of CCAAs an
    interval instead of a refusal. Two regimes say it does not work, and both are
    the same fact: this estimator's randomness lives *inside* the cells.

    Within-CCAA cells (the default): each cell compares markets inside one CCAA,
    so a cluster-clustered influence function sums to zero in every sample. The
    code reports `degenerate` rather than a 1e-19 standard error.

    National-pool cells (a region too thin to be its own comparison): the sandwich
    has content and is 53.8% short of the true SD with 71.3% coverage, and the wild
    bootstrap-t built on it covers 77.5% while rejecting a true zero 21.2% of the
    time at twelve clusters.

    The tools that do hold are the ones that treat the cell as the unit: the
    rho = 1/2 aggregate (94-96%) and the market bootstrap (95.5%, measured at the
    register's own shape). This test exists so the cluster route cannot be
    reintroduced as a fix without confronting the measurement.
    """
    data = json.loads(ARTIFACT.read_text())
    block = data["cluster_inference"]

    within = block["within_ccaa"]
    assert within["se_cr1"] is None
    assert within["degenerate"] == "within-cluster"
    assert within["cells"] == 18
    assert within["scopes"] == 12

    pool = block["national_pool"]
    assert pool["sims"] == 80
    assert pool["cells"] == 18
    assert pool["clusters"] == 12
    assert pool["cr1_bias"] == -0.538
    assert pool["cr1_coverage"] == 0.713
    assert pool["wild_coverage"] == 0.775
    # A 5% test that rejects a true zero 21% of the time is worse than the cell SE
    # it was meant to replace.
    assert pool["wild_size"] == 0.212


def test_persistence_breaks_the_derivation_at_the_register_shape():
    """The iid assumption was load-bearing, and only where the cells are long.

    The rho = 1/2 derivation holds under iid noise: with persistent noise the base
    period is a larger share of a two-period difference, so the true correlation
    rises above 1/2 and the closed form understates. The prediction is
    directional, and the two shapes test it differently.

    Annual shape (pool20_ar08): almost a no-op. The calibrated rho moves from
    about 0.65 to 0.75 and the rho = 1/2 member still covers 95%, because
    differencing removes most of what persistence would add.

    The register's quarterly shape: not a no-op. Sixteen cells spanning nine and
    seven quarters put much more weight on the shared base period, so rho = 1/2
    falls to 88.5% coverage and 18.8% short of the true SD, while the market
    bootstrap rises to 98.5% and the rho = 1 bound to 97.5%.

    So the two legs that agree at iid noise are not equally robust: on the shape
    the register actually has, and with the serial correlation its rents actually
    have, the resampling estimator is the survivor. This is why the register's
    headline interval leans on the bootstrap and quotes the closed form as the
    iid-case derivation rather than as an equal partner.
    """
    data = json.loads(ARTIFACT.read_text())
    annual = data["results"]["pool20_ar08"]
    assert annual["rho_curve"]["0.5"]["coverage"] == 0.95
    assert annual["rho_curve"]["0.5"]["bias"] == -0.05
    # The calibrated value sits above 1/2, as the derivation predicts.
    assert abs(annual["rho_curve"]["0.75"]["bias"]) < abs(annual["rho_curve"]["0.5"]["bias"])

    shape = data["register_shape"]["persistent"]
    assert shape["persistence"] == 0.8
    assert shape["cells"] == 16
    assert shape["cell"]["coverage"] == 0.555
    assert shape["shared"]["bias"] == -0.188
    assert shape["shared"]["coverage"] == 0.885
    # The resampling estimator and the bound survive it.
    assert shape["block"]["coverage"] == 0.985
    assert shape["upper"]["coverage"] == 0.975
    assert shape["block"]["coverage"] > shape["shared"]["coverage"]
