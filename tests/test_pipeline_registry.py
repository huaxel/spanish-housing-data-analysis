"""The step registry must agree with every place that still repeats it.

`src/spanish_housing/pipeline.py` declares each step once. Until plan 009's
later phases derive the copies from it, the Makefile phase lists,
`run_analysis.STAGES` / `DEPENDENCIES`, and the audit's `MODEL_FRESHNESS` /
`EXPECTED_DATA_INPUTS` are checked against it here, so drift between them
fails offline instead of at the end of a 20-minute `make gates`.

The audit tables are read with `ast`, not imported: `audit_claims` opens the
marts at import time.
"""

import ast
import re
import sys
from pathlib import Path

from spanish_housing import pipeline

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_analysis  # noqa: E402

PREFIX = "uv run python "


def _make_targets() -> dict[str, list[str]]:
    targets: dict[str, list[str]] = {}
    current = None
    for line in (ROOT / "Makefile").read_text(encoding="utf-8").splitlines():
        header = re.match(r"^([A-Za-z0-9_-]+):", line)
        if header:
            current = targets.setdefault(header[1], [])
        elif line.startswith("\t") and current is not None:
            command = line.strip()
            if command.startswith(PREFIX):
                current.append(command[len(PREFIX) :])
    return targets


def _audit_tables():
    tree = ast.parse((ROOT / "scripts/audit_claims.py").read_text(encoding="utf-8"))
    tables = {}
    for node in tree.body:
        target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
        if isinstance(target, ast.Name) and target.id in (
            "MODEL_FRESHNESS",
            "EXPECTED_DATA_INPUTS",
        ):
            tables[target.id] = ast.literal_eval(node.value)
    return tables["MODEL_FRESHNESS"], tables["EXPECTED_DATA_INPUTS"]


def _commands(phase: str) -> list[str]:
    return [step.command for step in pipeline.steps(phase)]


def _stage_of() -> dict[str, int]:
    return {script: index for index, stage in enumerate(run_analysis.STAGES) for script in stage}


def test_every_step_is_unique_and_its_script_exists():
    keys = [(step.phase, step.command) for step in pipeline.STEPS]
    assert len(keys) == len(set(keys))
    assert {step.phase for step in pipeline.STEPS} <= set(pipeline.PHASES)
    assert not [step.script for step in pipeline.STEPS if not (ROOT / step.script).exists()]
    pipeline.producers()  # raises if two steps claim the same output


def test_makefile_phase_lists_match_the_registry_in_order():
    targets = _make_targets()
    for phase in ("fetch", "build", "verify"):
        assert targets[phase] == _commands(phase), f"make {phase} disagrees with the registry"
    assert targets["rental-registers"] + targets["proh-households"] == _commands("sidecar")
    assert targets["analysis"] == ["scripts/run_analysis.py"]


def test_analysis_steps_are_run_analysis_stages_in_order():
    assert [step.command for step in pipeline.steps("analysis")] == [
        script for stage in run_analysis.STAGES for script in stage
    ]


def test_stock_rent_runs_only_registered_analysis_steps():
    analysis = set(_commands("analysis"))
    assert not [c for c in _make_targets()["stock-rent"] if c not in analysis]


def test_analysis_edges_match_run_analysis_dependencies():
    analysis = {step.script for step in pipeline.steps("analysis")}
    derived = {edge for edge in pipeline.edges() if edge[1] in analysis and edge[2] in analysis}
    declared = {
        (artifact, producer, consumer)
        for artifact, producer, consumers in run_analysis.DEPENDENCIES
        for consumer in consumers
    }
    assert derived == declared


def test_freshness_contract_matches_the_audit_tables():
    model_freshness, expected_data_inputs = _audit_tables()
    assert pipeline.freshness_entries() == set(model_freshness)
    derived = pipeline.expected_inputs()
    assert derived.keys() == expected_data_inputs.keys()
    for output, inputs in expected_data_inputs.items():
        assert set(derived[output]) == set(inputs), f"{output} pins different inputs"


def test_every_declared_read_runs_after_its_producer():
    position = {
        (step.phase, step.script): (pipeline.PHASES.index(step.phase), index)
        for index, step in enumerate(pipeline.STEPS)
    }
    stage = _stage_of()
    producers = pipeline.producers()
    for step in pipeline.STEPS:
        for path in step.inputs:
            producer = producers.get(path)
            if producer is None:
                continue
            assert (
                position[(producer.phase, producer.script)] < position[(step.phase, step.script)]
            ), f"{step.command} reads {path} before {producer.command} writes it"
            if producer.phase == step.phase == "analysis":
                assert stage[producer.script] < stage[step.script], (
                    f"{step.script} shares a run_analysis stage with {producer.script}, "
                    f"whose {path} it reads"
                )
