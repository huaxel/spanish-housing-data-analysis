"""Run the deterministic analysis pipeline, parallelising independent scripts.

`make analysis` used to run its 45 estimators serially, dominated by
wild_ar_bust and iv_migration; staging them runs independent estimators
concurrently, and the single-instrument fast AR Wald path makes the
wild-bootstrap grid a few seconds instead of minutes. Almost every estimator reads the marts
and writes its own artifact, so they are independent; only a handful of
artifact edges force an order, and those edges are the stage boundaries
below:

  bartik_predict            -> iv_migration, panel_saiz, wild_ar_bust
  panel_tourist             -> invert_tourist, export_inference
  invert_tourist            -> export_inference (via tourist_inversion.json)
  deficit_vivienda          -> export_deficit
  export_deficit            -> build_claim_ledger (via deficit.duckdb)
  catalonia_rent_control, panel_tourist, tourist_rents -> build_claim_ledger

`scripts/build_claim_ledger.py` stays alone in the last stage: it hashes both
marts plus those three artifacts, so it must see every producer.

Every script still runs in a separate process. Parallel execution should not
change the results, but regenerated DuckDB files can differ in bytes while
holding the same rows. Compare results with `--serial` on a clean tree if a
new estimator looks order-sensitive.

Usage: python scripts/run_analysis.py [--serial] [--jobs N]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spanish_housing import pipeline  # noqa: E402

STAGES = pipeline.analysis_stages()
INSTRUMENT, INDEPENDENT, DEPENDENT, DERIVED, LEDGER = STAGES
DEPENDENCIES = pipeline.analysis_dependencies()

# 8 lanes keeps concurrent estimators inside a modest RAM budget
# (each opens the marts read-only) while pointing the floor at wild_ar_bust.
DEFAULT_JOBS = 8


def _short(script: str) -> str:
    return Path(script).stem


def _stream(script: str) -> tuple[int, float]:
    """Run one estimator, streaming its output prefixed with its name."""
    started = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, script],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        print(f"  [{_short(script)}] {line.rstrip()}", flush=True)
    code = proc.wait()
    return code, time.monotonic() - started


def _run_stage(stage: list[str], jobs: int, width: int, counter: list[int]) -> list[str]:
    """Run one stage. Returns the scripts that failed (empty list on success)."""
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, min(jobs, len(stage)))) as pool:
        futures = {}
        for script in stage:
            counter[0] += 1
            print(f"[analysis {counter[0]}/{width}] {_short(script)} — start", flush=True)
            futures[pool.submit(_stream, script)] = script
        for future in as_completed(futures):
            script = futures[future]
            try:
                code, seconds = future.result()
            except Exception as exc:  # a crashed child must not hide the stage
                print(f"[analysis] {_short(script)} — runner error: {exc}", flush=True)
                failed.append(script)
                continue
            state = "done" if code == 0 else f"FAILED (exit {code})"
            print(f"[analysis] {_short(script)} — {state} in {seconds:.1f}s", flush=True)
            if code != 0:
                failed.append(script)
    return failed


def _run_serial(stages: list[list[str]], width: int) -> list[str]:
    failed: list[str] = []
    counter = [0]
    for stage in stages:
        for script in stage:
            counter[0] += 1
            print(f"[analysis {counter[0]}/{width}] {_short(script)}", flush=True)
            code, seconds = _stream(script)
            print(f"[analysis] {_short(script)} — done in {seconds:.1f}s", flush=True)
            if code != 0:
                failed.append(script)
                return failed
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--serial", action="store_true", help="run every stage serially")
    parser.add_argument(
        "--jobs",
        type=int,
        default=int(os.environ.get("ANALYSIS_JOBS", DEFAULT_JOBS)),
        help=f"concurrent estimators per stage (default {DEFAULT_JOBS})",
    )
    args = parser.parse_args(argv)

    width = sum(len(stage) for stage in STAGES)
    missing = [s for stage in STAGES for s in stage if not (ROOT / s).exists()]
    if missing:
        print(f"analysis: missing scripts: {missing}", file=sys.stderr)
        return 2

    started = time.monotonic()
    if args.serial:
        failed = _run_serial(STAGES, width)
    else:
        failed = []
        counter = [0]
        for stage in STAGES:
            failed = _run_stage(stage, args.jobs, width, counter)
            if failed:
                break
    elapsed = time.monotonic() - started

    if failed:
        print(
            f"analysis: {len(failed)} script(s) failed after {elapsed / 60:.1f} min: "
            + ", ".join(_short(s) for s in failed),
            file=sys.stderr,
        )
        return 1
    print(f"analysis: {width} scripts in {elapsed / 60:.1f} min", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
