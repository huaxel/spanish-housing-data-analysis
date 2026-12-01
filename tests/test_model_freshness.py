"""Freshness-gate contract: pure unit tests for the data_sha validation helpers.

These tests never import scripts/audit_claims.py (it opens the marts duckdb at
import time); the registry declarations are read via AST instead.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from spanish_housing import model_freshness  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ("data/processed/marts.duckdb", "artifacts/bartik_predicted.json")


def _sha(value: str) -> str:
    return f"sha:{value}"


# --- validate_data_sha: key-set equality ---------------------------------


def test_missing_data_sha_is_invalid():
    assert model_freshness.validate_data_sha({"_meta": {}}, EXPECTED) != []
    assert model_freshness.validate_data_sha({}, EXPECTED) != []


def test_null_data_sha_is_invalid():
    problems = model_freshness.validate_data_sha({"data_sha": None}, EXPECTED)
    assert len(problems) == 1
    assert "missing" in problems[0]


def test_list_data_sha_is_invalid():
    problems = model_freshness.validate_data_sha({"data_sha": list(EXPECTED)}, EXPECTED)
    assert len(problems) == 1
    assert "mapping" in problems[0]


def test_empty_data_sha_is_invalid_when_inputs_expected():
    problems = model_freshness.validate_data_sha({"data_sha": {}}, EXPECTED)
    assert problems == [f"missing required input {rel}" for rel in sorted(EXPECTED)]


def test_partial_data_sha_is_invalid():
    problems = model_freshness.validate_data_sha({"data_sha": {EXPECTED[0]: _sha("a")}}, EXPECTED)
    assert problems == [f"missing required input {EXPECTED[1]}"]


def test_extra_data_sha_key_is_invalid():
    data_sha = {rel: _sha(rel) for rel in EXPECTED}
    data_sha["data/raw/unknown.parquet"] = _sha("x")
    problems = model_freshness.validate_data_sha({"data_sha": data_sha}, EXPECTED)
    assert problems == ["unexpected input data/raw/unknown.parquet"]


def test_empty_data_sha_valid_for_synthetic_output():
    assert model_freshness.validate_data_sha({"data_sha": {}}, ()) == []


def test_complete_data_sha_is_valid():
    data_sha = {rel: _sha(rel) for rel in EXPECTED}
    assert model_freshness.validate_data_sha({"data_sha": data_sha}, EXPECTED) == []


# --- check_input_hashes: declared paths verified only after keys match ----


def test_absent_input_is_reported():
    data_sha = {rel: _sha(rel) for rel in EXPECTED}
    problems = model_freshness.check_input_hashes(
        {"data_sha": data_sha},
        EXPECTED,
        exists=lambda rel: rel != EXPECTED[1],
        digest=lambda rel: _sha(rel),
    )
    assert problems == [f"input {EXPECTED[1]} absent"]


def test_changed_input_is_reported():
    data_sha = {rel: _sha(rel) for rel in EXPECTED}
    problems = model_freshness.check_input_hashes(
        {"data_sha": data_sha},
        EXPECTED,
        exists=lambda rel: True,
        digest=lambda rel: "sha:stale" if rel == EXPECTED[0] else _sha(rel),
    )
    assert problems == [f"input {EXPECTED[0]} changed since output"]


def test_valid_hashes_pass():
    data_sha = {rel: _sha(rel) for rel in EXPECTED}
    problems = model_freshness.check_input_hashes(
        {"data_sha": data_sha},
        EXPECTED,
        exists=lambda rel: True,
        digest=_sha,
    )
    assert problems == []


def test_no_callback_runs_when_keys_invalid():
    calls: list[str] = []

    def spy_exists(rel: str) -> bool:
        calls.append(f"exists:{rel}")
        return True

    def spy_digest(rel: str) -> str:
        calls.append(f"digest:{rel}")
        return _sha(rel)

    for bad in (None, [], {}, {EXPECTED[0]: _sha("a")}):
        problems = model_freshness.check_input_hashes(
            {"data_sha": bad}, EXPECTED, spy_exists, spy_digest
        )
        assert problems != []
    assert calls == []


# --- registry contract: AST read of the two literal declarations -----------


def _registry_declarations() -> tuple[list[tuple[str, str, str]], dict[str, tuple[str, ...]]]:
    tree = ast.parse((ROOT / "scripts" / "audit_claims.py").read_text())
    freshness = None
    expected = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = {getattr(t, "id", "") for t in node.targets}
        elif isinstance(node, ast.AnnAssign):
            names = {getattr(node.target, "id", "")}
        else:
            continue
        if "MODEL_FRESHNESS" in names:
            freshness = ast.literal_eval(node.value)
        if "EXPECTED_DATA_INPUTS" in names:
            expected = ast.literal_eval(node.value)
    assert freshness is not None and expected is not None
    return freshness, expected


def test_registry_covers_exactly_the_registered_outputs():
    freshness, expected = _registry_declarations()
    registered = [rel_json for _, rel_json, _ in freshness]
    assert len(registered) == 48  # panel_tourist.json registered twice
    assert len(expected) == 47
    assert model_freshness.contract_coverage_problems(registered, expected) == []


def test_registry_representative_entries():
    _, expected = _registry_declarations()
    # Mart producer: pins the marts database only.
    assert expected["artifacts/panel_provincial.json"] == ("data/processed/marts.duckdb",)
    # IV producer: marts plus the bartik instrument artifact.
    assert expected["explorations/iv_results.json"] == (
        "data/processed/marts.duckdb",
        "artifacts/bartik_predicted.json",
    )
    # Synthetic producer: explicit empty tuple.
    assert expected["artifacts/zmrt_calibration.json"] == ()
