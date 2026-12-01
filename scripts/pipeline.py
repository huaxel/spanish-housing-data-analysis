"""Run or list the registry's sequential Makefile recipes."""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spanish_housing import pipeline  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    run = parser.add_subparsers(required=True).add_parser("run")
    phases = [phase for phase in pipeline.PHASES if phase != "analysis"]
    targets = sorted({step.target for step in pipeline.STEPS if step.target is not None})
    run.add_argument("phase", choices=[*phases, *targets])
    run.add_argument("--list", action="store_true", help="print commands without running them")
    args = parser.parse_args()

    # The declared order is already topological and keeps ties in legacy recipe order.
    for step in pipeline.STEPS:
        if args.phase not in (step.phase, step.target):
            continue
        command = ["uv", "run", "python", step.script, *step.args]
        print(shlex.join(command), flush=True)
        if not args.list:
            result = subprocess.run(command, cwd=ROOT, check=False)
            if result.returncode:
                return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
