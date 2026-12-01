"""Checks for the held-out placebo comparison, without optional SciPy."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "explorations"))

import zmrt_placebo_size_match as experiment  # noqa: E402


def test_cutoff_ranks_allow_at_most_nominal_held_out_size():
    assert experiment._cutoff(range(99)) == 94
    assert experiment._cutoff(range(19)) == 18
    assert experiment._cutoff(range(18)) == float("inf")


def test_local_slope_moves_the_pooled_contrast_but_opposing_slopes_cancel():
    obs, treated = experiment.cal.panel(random.Random(7), 0.0, **experiment.cal.NATIONAL_SHAPE)

    def estimate(panel):
        return experiment.did.att_gt(panel, treated, min_treated=2, min_controls=5, boot_reps=0)[
            "pretrend"
        ]["att"]

    a, b = experiment.A, experiment.B
    local = experiment._shift_region_slopes(obs, treated, {a: 0.03})
    opposing = experiment._shift_region_slopes(obs, treated, {a: 0.03, b: -0.03})
    flat_att = estimate(obs)
    assert estimate(local) > flat_att
    assert estimate(opposing) == pytest.approx(flat_att, abs=1e-12)


def test_joint_scores_take_the_larger_normalized_component():
    scales = {"shared_arm": 2.0, "regional_max": 6.0}
    assert experiment._joint_scores((3.0, 100.0, 6.0, 200.0), scales) == (1.5, 1.0, 1.5)
    assert experiment._joint_scores((2.0, 100.0, 9.0, 200.0), scales) == (1.0, 1.5, 1.5)


def test_joint_calibration_freezes_cutoffs_before_alternatives(monkeypatch):
    calls = []

    def fake_draws(sims, seed, _student_cdf, **params):
        calls.append((seed, params))
        multiplier = 10 if params.get("shocks") == 0.015 else 1
        for i in range(1, sims + 1):
            yield (i * multiplier, i, 2 * i * multiplier, i)

    monkeypatch.setattr(experiment, "_draws", fake_draws)
    result = experiment.run_joint(39, 7, None)
    assert len({result[k] for k in ("scale_seed", "cutoff_seed", "evaluation_seed")}) == 3
    fit = [params for seed, params in calls if seed == result["cutoff_seed"]]
    assert fit == list(experiment.CALIBRATION_ENVELOPE.values())
    assert result["envelope_cutoffs"] == dict.fromkeys(experiment.JOINT_METHODS, 10.0)
    assert all(
        row["envelope"][method]["hits"] <= row["iid"][method]["hits"]
        for row in result["results"].values()
        for method in experiment.JOINT_METHODS
    )
