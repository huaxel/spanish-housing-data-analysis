"""Checks for historical replay and deterministic perturbations."""

import sys
from pathlib import Path
from statistics import NormalDist

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "explorations"))

import zmrt_placebo_replay as replay  # noqa: E402


def _reference_cdf(_df, t):
    return NormalDist().cdf(t)  # keeps unit tests independent of optional SciPy


def _panel():
    return {
        "17": ([[0, 0.1, 0.2], [0, 0.05, 0.15]], [[0, 0.02, 0.1], [0, 0.1, 0.15]]),
        "43": ([[0, 0.12, 0.21], [0, 0.15, 0.18]], [[0, 0.04, 0.07], [0, 0.13, 0.16]]),
    }


def test_raw_replay_agrees_with_group_time_placebo_cells():
    data = _panel()
    obs, treated = [], {}
    for province, arms in data.items():
        for a, arm in enumerate(arms):
            for i, path in enumerate(arm):
                unit = f"{province}{a}{i:02}"
                if a == 0:
                    treated[unit] = 2014
                obs.extend((unit, y, v) for y, v in enumerate([*path, path[-1]], start=2011))
    result = replay.did.att_gt(obs, treated, min_treated=2, min_controls=2, boot_reps=0)
    t = result["pretrend"]["t_shared_arm"]
    raw = replay._screen(data, 0, _reference_cdf)
    assert raw["pooled_gap"] == pytest.approx(result["pretrend"]["att"])
    assert raw["p"]["shared_arm"] == pytest.approx(2 * NormalDist().cdf(-abs(t)))


def test_base_and_slope_shifts_preserve_the_expected_window_weights():
    data = _panel()
    untouched = replay._screen(data, 0, _reference_cdf)
    changed = replay._screen(data, 0, _reference_cdf, slope=0.01, base_shock=0.0053)
    for key in ("pooled_gap", "province_weighted_gap"):
        assert changed[key] - untouched[key] == pytest.approx(0.0203)
    opposed = replay._screen(data, 0, _reference_cdf, local={"17": 0.02, "43": -0.02})
    assert opposed["province_weighted_gap"] == pytest.approx(untouched["province_weighted_gap"])
    assert opposed["province_p"] != untouched["province_p"]
