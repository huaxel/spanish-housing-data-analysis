"""Deterministic checks for the pinned preperiod diagnostic."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "explorations"))

import zmrt_preperiod_shocks as experiment  # noqa: E402


def test_variance_decomposition_subtracts_municipal_noise_from_growth_gap():
    treated = [[-0.75, -0.5, 1.25], [-1.25, 0.5, 0.75]]
    controls = [[0, 0, 0], [0, 0, 0]]
    gap, total, independent, excess = experiment._moments([(treated, controls)])
    assert gap == [-1, 0, 1]
    assert total == 1
    assert independent == pytest.approx(0.1875)
    assert excess == pytest.approx(0.8125)


def test_province_standardization_removes_province_common_growth():
    noise = [(-0.2, 0, 0.2), (0.2, 0, -0.2)]

    def arm(n, path):
        return [[a + e for a, e in zip(path, noise[i % 2], strict=True)] for i in range(n)]

    provinces = [
        (arm(4, (-1, 0, 1)), arm(2, (-1, 0, 1))),
        (arm(2, (1, 0, -1)), arm(4, (1, 0, -1))),
    ]
    pooled = [([r for t, _ in provinces for r in t], [r for _, c in provinces for r in c])]
    assert experiment._moments(pooled)[1] > 0
    report = experiment._summarize(provinces, [2017, 2018, 2019])
    assert list(report["annual_log_growth_gap"].values()) == [0, 0, 0]
    assert report["excess_growth_variance"] < 0
    assert report["iid_level_shock_equivalent"] is None


def test_window_refuses_periods_that_include_first_treatment():
    with pytest.raises(ValueError, match="strictly before"):
        experiment._window({}, {"08001": 2024}, 2019, 2024)
