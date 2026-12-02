"""Check or replay a committed input snapshot in an explicitly disposable checkout."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import stat
import subprocess
import sys
from collections import defaultdict
from datetime import date
from importlib.metadata import distributions
from itertools import groupby
from pathlib import Path

# Even importing the preflight must leave the workspace alone.
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spanish_housing import manifest, pipeline  # noqa: E402
from spanish_housing.europe import SERIES  # noqa: E402
from spanish_housing.europe_completions import SOURCES  # noqa: E402
from spanish_housing.mart_inputs import REQUIRED_RAW  # noqa: E402

STAGES = (
    "lint",
    "replay-inputs",
    "europe",
    "build",
    "analysis",
    "rental-registers",
    "proh-households",
    "audit",
    "verify",
    "test",
)
WORKING_MANIFEST = "data/input_manifest.json"
DERIVED = {
    "data/processed/housing_access.duckdb",
    "data/raw/parquet/ecv_joint_burden.parquet",
    "data/processed/ecv_joint_burden.duckdb",
}
EUROPE = pipeline.Step(
    "europe",
    "scripts/build_europe.py",
    inputs=(
        *(f"data/raw/europe/{spec.file_stem}.json" for spec in SERIES),
        *(
            f"data/raw/europe/completions_{geo.lower()}.{ext}"
            for geo, (_, _, ext) in SOURCES.items()
        ),
        "data/raw/europe/ecb_mir_mortgages.csv",
        "data/raw/mivau_iniciadas_terminadas.csv",
        "data/raw/mivau_calificaciones.csv",
    ),
    outputs=("data/processed/europe.duckdb",),
)
# Declare the missing edges around the existing Make-only targets. These are
# preflight dependencies, not alternative recipes for running those targets.
MAKE_EDGES = {
    "europe": (EUROPE,),
    "audit": (
        pipeline.Step(
            "audit", "scripts/audit_claims.py", inputs=("artifacts/province_inventory.json",)
        ),
        pipeline.Step(
            "audit",
            "scripts/audit_external_claims.py",
            outputs=("artifacts/external_claims.json", "data/external_claims_summary.json"),
        ),
        pipeline.Step(
            "audit",
            "scripts/export_external_claims.py",
            inputs=("artifacts/external_claims.json",),
            outputs=("data/processed/external_claims.duckdb",),
        ),
    ),
}
MUST_BE_PINNED = {
    *REQUIRED_RAW,
    *EUROPE.inputs,
    "data/processed/housing_access.duckdb",
    "data/raw/ine_ecv_2025.zip",
    "data/raw/parquet/adrh_renta_municipal.parquet",
    *(p for step in pipeline.steps("replay-inputs") for p in step.inputs),
}


def replay_steps():
    for stage in STAGES:
        selected = MAKE_EDGES.get(stage, ()) or [
            step for step in pipeline.STEPS if stage in (step.phase, step.target)
        ]
        if stage == "analysis":
            ordered = sorted(selected, key=lambda step: step.analysis_stage)
            for _, batch in groupby(ordered, key=lambda step: step.analysis_stage):
                yield stage, tuple(batch)
        else:
            for step in selected:
                yield stage, (step,)


def git(*args: str) -> bytes:
    result = subprocess.run(
        ["git", "--no-optional-locks", *args], cwd=ROOT, capture_output=True, check=False
    )
    if result.returncode:
        raise ValueError(f"git {' '.join(args)}: {os.fsdecode(result.stderr).strip()}")
    return result.stdout


def relative_path(path: str) -> Path:
    p = Path(path)
    if (
        not p.parts
        or p.is_absolute()
        or p.as_posix() != path
        or ".." in p.parts
        or p.parts[0] == ".git"
        or "\\" in path
        or "\0" in path
    ):
        raise ValueError(f"unsafe repository-relative path: {path!r}")
    return p


def safe_entry(path: Path, *, directory: bool) -> bool:
    """Refuse aliases even when the file isn't in a pin map (e.g. DB WALs)."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        raise ValueError(f"symlink is not allowed: {path}")
    if directory:
        if not stat.S_ISDIR(info.st_mode) or path.is_mount():
            raise ValueError(f"expected an unmounted directory: {path}")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.is_mount():
        raise ValueError(f"expected a private regular file (no hard links or mounts): {path}")
    return True


def safe_file(path: Path, base: Path) -> bool:
    for parent in reversed(path.relative_to(base).parents):
        if parent != Path(".") and not safe_entry(base / parent, directory=True):
            return False
    return safe_entry(path, directory=False)


def check_tree(path: Path) -> None:
    if safe_entry(path, directory=True):
        for child in path.iterdir():
            if child.is_dir() and not child.is_symlink():
                check_tree(child)
            else:
                safe_entry(child, directory=False)


def separate_file(path: Path) -> Path:
    path = path.absolute()
    if path.is_relative_to(ROOT) or path != path.resolve() or not safe_entry(path, directory=False):
        raise ValueError(
            f"manifest reference must be a separate regular file outside workspace: {path}"
        )
    return path


def json_object(data: bytes) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key!r}")
            result[key] = value
        return result

    obj = json.loads(data, object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    return obj


def valid_digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def read_manifest(data: bytes) -> dict:
    obj = json_object(data)
    for key in ("sha256", "sources"):
        if not isinstance(obj.get(key), dict):
            raise ValueError(f"manifest needs a {key} object")
        for path, value in obj[key].items():
            relative_path(path)
            if key == "sha256" and not valid_digest(value):
                raise ValueError(f"invalid SHA-256 for manifest pin {path}")
    return obj


def read_seeds(path: Path, reserved: set[str], commands: set[str]) -> dict:
    seeds = json_object(separate_file(path).read_bytes())
    for rel, entry in seeds.items():
        relative_path(rel)
        if rel in reserved:
            raise ValueError(f"seed overlaps a reference pin, tracked file or replay output: {rel}")
        if (
            not isinstance(entry, dict)
            or set(entry) != {"sha256", "consumers"}
            or not valid_digest(entry["sha256"])
            or not isinstance(entry["consumers"], list)
            or not entry["consumers"]
            or any(not isinstance(c, str) or c not in commands for c in entry["consumers"])
        ):
            raise ValueError(f"{rel}: seed needs a SHA-256 and nonempty list of replay consumers")
    return seeds


def verify_hashes(pins: dict, consumers: dict, *, kind: str) -> list[str]:
    missing = []
    readable = {}
    for path, digest in pins.items():
        if safe_file(ROOT / relative_path(path), ROOT):
            readable[path] = digest
        else:
            missing.append(path)
    disappeared, changed = manifest.check(readable)
    return [
        f"{status} {kind}: {path} (consumer: {', '.join(consumers.get(path, ['not declared']))})"
        for status, paths in (("missing", [*missing, *disappeared]), ("altered", changed))
        for path in paths
    ]


def preflight(reference: dict, tracked: set[str], seed_file: Path | None):
    pinned = reference["sha256"]
    initial = defaultdict(list)
    consumers = defaultdict(list)
    generated = set()
    commands = set(STAGES)
    for stage, batch in replay_steps():
        for step in batch:
            commands.add(step.command)
            for rel in step.inputs:
                consumers[rel].append(step.command)
                if rel not in generated:
                    initial[rel].append((stage, step.command))
        # Within a parallel analysis batch an output is not yet available to a peer.
        generated.update(rel for step in batch for rel in step.outputs)

    for rel in sorted(tracked | generated):
        safe_file(ROOT / relative_path(rel), ROOT)
    reserved = pinned.keys() | reference["sources"].keys() | tracked | generated
    seeds = read_seeds(seed_file, reserved, commands) if seed_file else {}
    seed_pins = {path: entry["sha256"] for path, entry in seeds.items()}
    seed_consumers = {path: entry["consumers"] for path, entry in seeds.items()}
    problems = []
    for rel, readers in initial.items():
        if rel in pinned or (rel in tracked and rel not in MUST_BE_PINNED):
            continue
        if rel in seed_pins and rel not in MUST_BE_PINNED:
            if all(set(reader).isdisjoint(seed_consumers[rel]) for reader in readers):
                problems.append(f"seed consumer mismatch: {rel} ({', '.join(consumers[rel])})")
            continue
        kind = "required snapshot pin" if rel in MUST_BE_PINNED else "required input (pin or seed)"
        exists = safe_file(ROOT / relative_path(rel), ROOT)
        problems.append(
            f"unpinned {kind}: {rel} ({'present' if exists else 'missing'}; "
            f"consumer: {', '.join(dict.fromkeys(command for _, command in readers))})"
        )
    problems.extend(verify_hashes(pinned, consumers, kind="snapshot input"))
    problems.extend(verify_hashes(seed_pins, seed_consumers, kind="seed input"))
    if problems:
        raise ValueError("preflight failed:\n  " + "\n  ".join(problems))
    return seeds, consumers, generated


def same_json(left, right) -> bool:
    # Python considers e.g. True == 1; a manifest metadata type change is a change.
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def check_delta(reference: dict, working: dict, *, after_build: bool) -> list[str]:
    allowed = DERIVED if after_build else set()
    for key in sorted(set(reference) | set(working)):
        if key in {"sha256", "sources"}:
            continue
        if key == "snapshot_date" and after_build:
            if key not in working:
                raise ValueError("working manifest deleted snapshot_date")
            if working[key] != reference.get(key):
                date.fromisoformat(working[key])
        elif (
            key not in reference
            or key not in working
            or not same_json(working[key], reference[key])
        ):
            raise ValueError(f"working manifest changed top-level key {key}")
    delta = set()
    for key in ("sha256", "sources"):
        old, new = reference[key], working[key]
        for path in sorted(old.keys() | new.keys()):
            if path not in new:
                raise ValueError(f"working manifest deleted {key} entry {path}")
            if path not in old or not same_json(old[path], new[path]):
                if path not in allowed:
                    raise ValueError(f"working manifest changed {key} entry {path}")
                delta.add(path)
        if after_build and (missing := DERIVED - new.keys()):
            raise ValueError(f"working manifest missing derived {key} entries: {sorted(missing)}")
    return sorted(delta)


def require_same_reference(path: Path, expected: bytes) -> None:
    if separate_file(path).read_bytes() != expected:
        raise ValueError(f"reference manifest bytes changed: {path}")


def require_unchanged_code(revision: str, generated: set[str]) -> None:
    if git("rev-parse", "HEAD").decode().strip() != revision:
        raise ValueError("checkout HEAD changed during replay")
    changed = os.fsdecode(git("diff", "--name-only", "-z", revision, "--")).split("\0")
    unexpected = set(filter(None, changed)) - generated - {WORKING_MANIFEST}
    if unexpected:
        raise ValueError(f"unexpected tracked changes during replay: {sorted(unexpected)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True, help="disposable checkout root")
    parser.add_argument("--snapshot-manifest", type=Path, required=True)
    parser.add_argument("--seed-manifest", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--run", action="store_true")
    args = parser.parse_args()

    if (
        args.workspace.absolute() != ROOT
        or Path(__file__).absolute() != ROOT / "scripts/replay_snapshot.py"
    ):
        raise ValueError(
            "--workspace must name the checkout containing this replay script (no links)"
        )
    if Path(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\n"))) != ROOT:
        raise ValueError("--workspace must be the Git checkout root")
    for root in ("data", "artifacts"):
        check_tree(ROOT / root)
    reference_file = separate_file(args.snapshot_manifest)
    reference_data = reference_file.read_bytes()
    revision = git("rev-parse", "HEAD").decode().strip()
    if reference_data != git("show", f"{revision}:{WORKING_MANIFEST}"):
        raise ValueError(f"reference bytes differ from HEAD:{WORKING_MANIFEST}")
    working_file = ROOT / WORKING_MANIFEST
    if not safe_file(working_file, ROOT) or reference_data != working_file.read_bytes():
        raise ValueError(
            f"reference bytes differ from working {WORKING_MANIFEST} (or it is missing)"
        )
    reference = read_manifest(reference_data)
    index = os.fsdecode(git("ls-files", "-v", "-z")).split("\0")
    tracked = {entry[2:] for entry in index if entry}
    reference_sha = hashlib.sha256(reference_data).hexdigest()
    print(f"Git revision {revision}; reference manifest sha256={reference_sha}", flush=True)
    seeds, consumers, generated = preflight(reference, tracked, args.seed_manifest)
    if (
        any(not entry.startswith("H ") for entry in index if entry)
        or git("status", "--porcelain", "--untracked-files=no")
        or (args.run and "scripts/replay_snapshot.py" not in tracked)
    ):
        raise ValueError("replay requires a clean checkout of the candidate revision")
    require_same_reference(reference_file, reference_data)
    print(f"Python {platform.python_version()}; installed dependency versions:", flush=True)
    versions = sorted({f"{dist.metadata['Name']}=={dist.version}" for dist in distributions()})
    print("  " + ", ".join(versions), flush=True)
    print("Seeds: " + json.dumps(seeds, sort_keys=True), flush=True)
    print("Preflight passed", flush=True)
    if args.check_only:
        return 0

    env = {**os.environ, "UV_OFFLINE": "1", "UV_LOCKED": "1", "UV_NO_SYNC": "1"}
    if sys.prefix != sys.base_prefix:
        env["UV_PROJECT_ENVIRONMENT"] = sys.prefix
    for name in ("MAKEFLAGS", "MFLAGS", "GNUMAKEFLAGS", "MAKEFILES", "MAKEOVERRIDES"):
        env.pop(name, None)
    build_manifest = None
    for stage in STAGES:
        command = (
            [sys.executable, "scripts/pipeline.py", "run", stage]
            if stage == "replay-inputs"
            else ["make", stage]
        )
        print(f"Replay stage {stage}: start", flush=True)
        code = subprocess.run(command, cwd=ROOT, env=env, check=False).returncode
        if code:
            print(f"Replay stage {stage}: failed (exit {code})", file=sys.stderr)
            return code if code > 0 else 128 - code
        try:
            require_same_reference(reference_file, reference_data)
            if not safe_file(working_file, ROOT):
                raise ValueError(f"working manifest disappeared: {working_file}")
            working = read_manifest(working_file.read_bytes())
            if stage == "build":
                delta = check_delta(reference, working, after_build=True)
                build_manifest = working
            else:
                check_delta(build_manifest or reference, working, after_build=False)
            # Validate the allowed writer immediately and recheck the source bytes
            # after all remaining stages. Small stages only need the metadata check.
            if stage in {"build", "test"}:
                require_unchanged_code(revision, generated)
                expected = {**reference["sha256"], **{p: working["sha256"][p] for p in DERIVED}}
                problems = verify_hashes(expected, consumers, kind="replay input/output")
                problems += verify_hashes(
                    {path: entry["sha256"] for path, entry in seeds.items()},
                    {path: entry["consumers"] for path, entry in seeds.items()},
                    kind="seed input",
                )
                if problems:
                    raise ValueError("\n  ".join(problems))
            if stage == "build":
                print("Verified derived pin delta: " + json.dumps(delta), flush=True)
        except (ValueError, TypeError, OSError) as exc:
            raise ValueError(f"after stage {stage}: {exc}") from exc
        print(f"Replay stage {stage}: passed", flush=True)
    print(f"Replay passed; reference sha256={reference_sha} unchanged", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        sys.exit(f"Replay refused: {exc}")
