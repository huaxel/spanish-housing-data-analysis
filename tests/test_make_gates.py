"""Exercise release-gate orchestration without running data jobs."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"
STEPS = ("lint", "fetch", "build", "analysis", "rental-registers", "proh-households")


@pytest.fixture
def run_make(tmp_path):
    # Keep gates, audit and verify real. Stub expensive stages and let a fake uv
    # model the file dependency at the boundary between the real recipes.
    stubs = "\n".join(
        f'{step}:\n\t@sleep 0.05; echo {step} >> steps; test "$(FAIL_STEP)" != {step}'
        for step in (*STEPS, "test")
    )
    (tmp_path / "Makefile").write_text(MAKEFILE.read_text() + "\n" + stubs + "\n")
    # Run the real verify dispatcher with its working directory in the fixture.
    (tmp_path / "scripts").mkdir()
    shutil.copyfile(MAKEFILE.parent / "scripts/pipeline.py", tmp_path / "scripts/pipeline.py")
    (tmp_path / "src").symlink_to(MAKEFILE.parent / "src", target_is_directory=True)
    uv = tmp_path / "uv"
    uv.write_text(
        """#!/bin/sh
set -eu
shift 2
case "$*" in
    'scripts/pipeline.py run verify')
        exec "$GATE_TEST_PYTHON" "$@" ;;
    'scripts/audit_external_claims.py')
        echo audit >> steps
        mkdir -p artifacts
        touch artifacts/external_claims.json ;;
    'scripts/export_external_claims.py')
        test -f artifacts/external_claims.json
        mkdir -p data/processed
        touch data/processed/external_claims.duckdb ;;
    'scripts/export_external_claims.py --check')
        echo verify >> steps
        test -f artifacts/external_claims.json
        test -f data/processed/external_claims.duckdb ;;
esac
"""
    )
    uv.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "GATE_TEST_PYTHON": sys.executable,
    }
    for var in ("MAKEFLAGS", "MFLAGS", "GNUMAKEFLAGS", "MAKEFILES"):
        env.pop(var, None)

    def run(target, *args):
        result = subprocess.run(
            ["make", "-j8", target, *args],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        return result, (tmp_path / "steps").read_text().splitlines()

    return run


def test_parallel_gates_build_artifacts_before_verifying(run_make):
    result, steps = run_make("gates")
    assert result.returncode == 0, result.stdout + result.stderr
    assert steps == [*STEPS, "audit", "verify", "test"]


def test_gates_stop_after_a_failed_stage(run_make):
    result, steps = run_make("gates", "FAIL_STEP=build")
    assert result.returncode != 0
    assert steps == ["lint", "fetch", "build"]


def test_standalone_verify_does_not_rebuild_external_claims(run_make):
    result, steps = run_make("verify")
    assert result.returncode != 0
    assert steps == ["verify"]
