"""The count-only audit mirrors default group-time eligibility."""

import json
import shutil
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "explorations"))

import zmrt_readiness as audit  # noqa: E402

from spanish_housing import ols  # noqa: E402


def _write_register(path: Path) -> Path:
    rows = [
        {
            "codigo": f"08{i:03}",
            "trimestre": "2024Q1",
            "ccaa": "Cataluña",
            "boe_id": "BOE-TEST",
        }
        for i in range(1, 7)
    ]
    pq.write_table(pa.Table.from_pylist(rows), path)
    return path


def _run_audit(monkeypatch, tmp_path: Path, register_path: Path | None = None):
    outcomes = {name: tmp_path / f"{name}.parquet" for name in ("serpavi", "ipva")}
    for p in outcomes.values():
        pq.write_table(pa.table({"x": [1]}), p)
    monkeypatch.setattr(audit, "OUTCOMES", outcomes)
    codes = [f"08{i:03}" for i in range(1, 7)] + [f"17{i:03}" for i in range(1, 4)]
    panel = {(code, year): 1.0 for code in codes for year in range(2019, 2025)}
    monkeypatch.setattr(audit.did, "load_rent_panel", lambda measure: panel)
    monkeypatch.setattr(audit.did, "load_ipva_panel", lambda: panel)
    if register_path is None:
        return audit.run()
    return audit.run(register_path)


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


def test_default_register_path_is_reported_as_estimator_snapshot(monkeypatch, tmp_path):
    default = _write_register(tmp_path / "zmrt_municipios.parquet")
    monkeypatch.setattr(audit, "REGISTER", default)
    for report in (_run_audit(monkeypatch, tmp_path), _run_audit(monkeypatch, tmp_path, default)):
        assert report["register"] == {
            "role": "estimator_snapshot",
            "name": "zmrt_municipios.parquet",
            "sha256": ols.sha_file(str(default)),
        }


def test_identical_copy_at_another_path_is_a_scratch_candidate(monkeypatch, tmp_path):
    default = _write_register(tmp_path / "zmrt_municipios.parquet")
    copy = tmp_path / "copy.parquet"
    shutil.copyfile(default, copy)
    monkeypatch.setattr(audit, "REGISTER", default)
    pinned = _run_audit(monkeypatch, tmp_path, default)
    scratch = _run_audit(monkeypatch, tmp_path, copy)
    assert scratch["register"]["role"] == "scratch_candidate"
    assert scratch["register"]["name"] == "copy.parquet"
    assert scratch["register"]["sha256"] == pinned["register"]["sha256"]
    assert scratch["outcomes"] == pinned["outcomes"]
    # The register digest comes from the register argument itself, even when
    # its basename differs from the outcome filenames.
    assert scratch["inputs"]["copy.parquet"] == pinned["register"]["sha256"]
    # Scratch prose must not call the inputs pinned; the apparent-controls
    # warning stays in both roles.
    assert "pinned" in pinned["note"].lower()
    assert "pinned" not in scratch["note"].lower()
    assert "apparent controls" in pinned["note"]
    assert "apparent controls" in scratch["note"]


def test_inputs_keep_both_digests_when_register_basename_collides_with_an_outcome(
    monkeypatch, tmp_path
):
    default = _write_register(tmp_path / "zmrt_municipios.parquet")
    monkeypatch.setattr(audit, "REGISTER", default)
    # An outcome file shares the scratch register's basename, in a different
    # directory, with different bytes.
    outcomes_dir = tmp_path / "outcomes"
    outcomes_dir.mkdir()
    colliding = outcomes_dir / "copy.parquet"
    pq.write_table(pa.table({"x": [1, 2, 3]}), colliding)
    outcomes = {"serpavi": colliding, "ipva": tmp_path / "ipva.parquet"}
    pq.write_table(pa.table({"x": [9]}), outcomes["ipva"])
    monkeypatch.setattr(audit, "OUTCOMES", outcomes)
    codes = [f"08{i:03}" for i in range(1, 7)]
    panel = {(code, year): 1.0 for code in codes for year in range(2019, 2025)}
    monkeypatch.setattr(audit.did, "load_rent_panel", lambda measure: panel)
    monkeypatch.setattr(audit.did, "load_ipva_panel", lambda: panel)
    scratch_register = tmp_path / "register" / "copy.parquet"
    scratch_register.parent.mkdir()
    shutil.copyfile(default, scratch_register)

    report = audit.run(scratch_register)
    register_sha = ols.sha_file(str(scratch_register))
    outcome_sha = ols.sha_file(str(colliding))
    assert register_sha != outcome_sha
    # The register digest is preserved separately, not via an absolute path.
    assert report["register"]["sha256"] == register_sha
    # Outcome hashes are keyed by basename; the colliding register basename is
    # not added, so no outcome hash is lost and no path leaks into the report.
    assert report["inputs"]["copy.parquet"] == outcome_sha
    assert report["inputs"]["ipva.parquet"] == ols.sha_file(str(outcomes["ipva"]))
    assert len(report["inputs"]) == 2
    assert str(tmp_path) not in json.dumps(report)
