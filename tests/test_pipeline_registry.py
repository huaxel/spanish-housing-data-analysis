"""Check dependency order and how Make delegates recipes to the registry."""

import os
import subprocess
import sys
from pathlib import Path

from spanish_housing import pipeline

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_analysis  # noqa: E402


def _stage_of() -> dict[str, int]:
    return {script: index for index, stage in enumerate(run_analysis.STAGES) for script in stage}


def test_every_step_is_unique_and_its_script_exists():
    keys = [(step.phase, step.command) for step in pipeline.STEPS]
    assert len(keys) == len(set(keys))
    assert {step.phase for step in pipeline.STEPS} <= set(pipeline.PHASES)
    assert not [step.script for step in pipeline.STEPS if not (ROOT / step.script).exists()]
    pipeline.producers()  # raises if two steps claim the same output


def test_make_targets_delegate_to_the_matching_registry_recipe():
    targets = ("fetch", "build", "verify", "stock-rent", "rental-registers", "proh-households")
    output = subprocess.check_output(
        ["make", "--no-print-directory", "-n", *targets, "analysis"],
        cwd=ROOT,
        text=True,
    )
    assert output.splitlines() == [
        *(f"uv run python scripts/pipeline.py run {target}" for target in targets),
        "uv run python scripts/run_analysis.py",
    ]


def test_make_build_stops_after_the_first_failed_registry_command(tmp_path):
    log = tmp_path / "commands"
    uv = tmp_path / "uv"
    uv.write_text(
        "#!/bin/sh\n"
        'if [ "$3" = scripts/pipeline.py ]; then\n'
        '    shift 2; exec "$PIPELINE_TEST_PYTHON" "$@"\n'
        "fi\n"
        'printf "%s\\n" "$*" >> "$PIPELINE_TEST_LOG"\n'
        'if [ "$3" = scripts/build_rent_income.py ]; then exit 23; fi\n',
        encoding="utf-8",
    )
    uv.chmod(0o755)
    result = subprocess.run(
        ["make", "build"],
        cwd=ROOT,
        env={
            **os.environ,
            "MAKEFLAGS": "",
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "PIPELINE_TEST_PYTHON": sys.executable,
            "PIPELINE_TEST_LOG": str(log),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Error 23" in result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [
        "run python scripts/build_marts.py",
        "run python scripts/build_rent_income.py",
    ]


def test_analysis_steps_are_run_analysis_stages_in_order():
    assert [step.command for step in pipeline.steps("analysis")] == [
        script for stage in run_analysis.STAGES for script in stage
    ]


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
            if producer is step and path == "data/processed/housing_access.duckdb":
                # Rent-income updates a table in the existing pinned database.
                assert step.command == "scripts/build_rent_income.py"
                continue
            assert (
                position[(producer.phase, producer.script)] < position[(step.phase, step.script)]
            ), f"{step.command} reads {path} before {producer.command} writes it"
            if producer.phase == step.phase == "analysis":
                assert stage[producer.script] < stage[step.script], (
                    f"{step.script} shares a run_analysis stage with {producer.script}, "
                    f"whose {path} it reads"
                )
