"""The aggregate `gates` target must run its stages sequentially, in order.

The documented release contract is
``lint -> fetch -> build -> analysis -> rental-registers -> proh-households
-> verify -> audit -> test``. With plain sibling prerequisites, parallel Make
(``-j``, or an inherited ``MAKEFLAGS``) can interleave the stages and verify a
partly rebuilt tree. These tests load the real Makefile into a temporary
copy, override only the nine stage recipes (plus the `audit-docs` prerequisite
of `audit`) with logging stubs, and run `make -j8 gates` there — no real fetch,
build, or network happens. The production `gates` definition itself is what
runs, so the test tracks the real ordering machinery rather than a copy of it.
"""

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STAGES = [
    "lint",
    "fetch",
    "build",
    "analysis",
    "rental-registers",
    "proh-households",
    "verify",
    "audit",
    "test",
]

LOG = "gate.log"


def _stub(stage: str, fail: bool = False) -> str:
    lines = [f'\t@echo "start {stage}" >> {LOG}', "\t@sleep 0.15"]
    if fail:
        lines.append('\t@echo "start {stage} failed" >&2; exit 1')
    else:
        lines.append(f'\t@echo "end {stage}" >> {LOG}')
    return f"{stage}:\n" + "\n".join(lines) + "\n"


def _write_makefile(tmp_path: Path, fail_stage: str | None = None) -> Path:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    overrides = [".PHONY: " + " ".join([*STAGES, "audit-docs", "gates"]), "", "audit-docs:", "\t@:"]
    overrides += [_stub(stage, fail=(stage == fail_stage)) for stage in STAGES]
    (tmp_path / "Makefile").write_text(makefile + "\n\n" + "\n".join(overrides), encoding="utf-8")
    return tmp_path / "Makefile"


def _run_gates(tmp_path: Path, target: str = "gates") -> subprocess.CompletedProcess:
    env = {**os.environ, "MAKEFLAGS": ""}
    return subprocess.run(
        ["make", "-j8", target],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _log(tmp_path: Path) -> list[str]:
    log = tmp_path / LOG
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_gates_run_the_stages_sequentially_in_the_documented_order(tmp_path):
    _write_makefile(tmp_path)
    result = _run_gates(tmp_path)
    assert result.returncode == 0, result.stderr
    expected = [f"{phase} {stage}" for stage in STAGES for phase in ("start", "end")]
    assert _log(tmp_path) == expected


def test_gates_stop_on_the_first_failing_stage(tmp_path):
    _write_makefile(tmp_path, fail_stage="build")
    result = _run_gates(tmp_path)
    assert result.returncode != 0
    log = _log(tmp_path)
    assert log == ["start lint", "end lint", "start fetch", "end fetch", "start build"]


def test_a_single_stage_invocation_still_runs_only_that_stage(tmp_path):
    _write_makefile(tmp_path)
    result = _run_gates(tmp_path, target="verify")
    assert result.returncode == 0, result.stderr
    assert _log(tmp_path) == ["start verify", "end verify"]
