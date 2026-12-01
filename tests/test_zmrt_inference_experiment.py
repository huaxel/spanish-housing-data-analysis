"""Smoke checks for the synthetic-only ZMRT experiment."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "explorations"))

import zmrt_inference_experiment as experiment  # noqa: E402


def test_null_coverage_complements_effect_size_and_slopes_only_price_gate():
    report = experiment.run(sims=4, seed=7)
    designs = report["designs"]
    null = designs["national_iid_null"]["rates"]
    mde = designs["national_iid_mde"]["rates"]
    for method in ("cell", "shared_arm", "market_score"):
        coverage = null[f"coverage_{method}"]
        assert coverage["available"] == 4
        assert coverage["hits"] + null[f"effect_reject_{method}"]["hits"] == 4
        assert coverage == mde[f"coverage_{method}"]  # paired draws, pure ATT shift
    assert {k for k in designs["pilot_slope_1pp"]["rates"] if not k.startswith("gate_")} == set()
    assert designs["pilot_slope_1pp"]["true_sd"] is None


def test_welch_df_reduces_to_single_arm_df_when_other_variance_is_zero():
    assert experiment._welch_t(3, [(4, 2), (0, 7)]) == (1.5, 2)
    assert experiment._welch_t(3, [(0, 2), (0, 7)]) is None
    assert experiment._welch_t(3, [(4, 0), (1, 7)]) is None


def test_pooled_welch_preserves_overlapping_window_covariance():
    region = experiment.did.ccaa_of("04001")
    # Average window changes by market: treated [2, 4], controls [0, 0].
    # The treated contributions to the two windows are perfectly correlated.
    values = {"04001": (-1, -3), "04002": (-3, -5), "04003": (0, 0), "04004": (-1, 1)}
    obs = [
        (unit, year, value)
        for unit, before in values.items()
        for year, value in zip((2020, 2021, 2022), (*before, 0), strict=True)
    ]
    cells = [
        {
            "g": 2023,
            "t": t,
            "n_treated": 2,
            "n_controls": 2,
            "group_ccaas": [region],
            "control_scope": f"ccaa:{region}",
        }
        for t in (2020, 2021)
    ]
    result = {"placebos": cells, "pretrend": {"att": 3}}
    treated = {"04001": 2023, "04002": 2023}
    assert experiment._pooled_welch(result, obs, treated) == pytest.approx((3, 1))
    cells[0]["control_scope"] = "all"
    assert experiment._pooled_welch(result, obs, treated) is None
