"""The count-only audit mirrors default group-time eligibility."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "explorations"))

import zmrt_readiness as audit  # noqa: E402


def test_readiness_distinguishes_fallback_from_missing_post_year():
    early = [f"08{i:03}" for i in range(1, 7)]
    late = [f"17{i:03}" for i in range(1, 4)]
    far = [f"28{i:03}" for i in range(1, 13)]
    register = [
        {"codigo": u, "trimestre": q, "ccaa": "Cataluña", "boe_id": q}
        for units, q in ((early, "2024Q1"), (late, "2024Q4"))
        for u in units
    ]
    # One early designation lacks a paired rent, and an inactive local market
    # has both rents but doesn't satisfy the 2019–2023 coverage gate.
    obs = [
        (u, t, float(i + t))
        for i, u in enumerate(early + late + far)
        for t in range(2019, 2025)
        if (u, t) != (early[-1], 2024)
    ]
    obs.extend(("08998", t, 3.0) for t in (2023, 2024))
    report = audit.support(((u, t) for u, t, _ in obs), register)
    first, second = report["cohorts"]
    assert first["active"] == 6
    assert first["post_years"] == [
        {
            "year": 2024,
            "treated_pairs": 5,
            "within_region_controls": 3,
            "national_controls": 15,
            "status": "national_fallback",
        }
    ]
    assert second["status"] == "no_post_year"
    assert second["post_years"] == []
    est = audit.did.att_gt(
        [row for row in obs if row[0] != "08998"],
        dict.fromkeys(early, 2024) | dict.fromkeys(late, 2025),
        boot_reps=0,
    )
    (cell,) = est["cells"]
    assert cell["control_scope"] == "all"
    assert (cell["n_treated"], cell["n_controls"]) == (5, 15)


def test_partial_scope_is_neither_a_whole_town_treatment_nor_a_post_exposure_control():
    treated = [f"08{i:03}" for i in range(1, 7)]
    controls = [f"17{i:03}" for i in range(1, 12)]
    rows = [
        {
            "codigo": code,
            "trimestre": "2024Q1",
            "ccaa": "Cataluña",
            "boe_id": "test",
            "partial_scope": ["One district"] if code in [treated[-1], controls[-1]] else [],
        }
        for code in [*treated, controls[-1]]
    ]
    keys = [(code, year) for code in treated + controls for year in range(2019, 2025)]
    report = audit.support(keys, rows)
    assert report["partial_municipalities_excluded_after_exposure"] == 2
    (cohort,) = report["cohorts"]
    assert cohort["listed"] == 5
    assert cohort["post_years"][0]["within_region_controls"] == 10
