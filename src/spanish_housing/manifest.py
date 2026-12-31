"""SHA-256 input manifest: record what was fetched, verify before building.

Mirrors the four-prices discipline on a smaller scale: every raw input is
pinned by bytes; build_marts refuses to run on unpinned or changed inputs
(re-run make fetch to re-pin — there is deliberately no --refresh-manifest
escape hatch).
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Defined here rather than imported from .data_paths: importing data_paths
# creates data/raw and data/processed at import time, and a staged
# verification on a checkout with no live data/ must not create one.
MANIFEST = ROOT / "data" / "input_manifest.json"

# Pins that live outside data/ are code/checkout inputs, not archive members.
# A staged candidate may still be checked against them, but only these.
OUTSIDE_DATA_PINS = frozenset({"evidence/static/geo/sevilla_barrios.geojson"})


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path | None = None) -> dict:
    manifest_path = path if path is not None else MANIFEST
    if not manifest_path.exists():
        return {"snapshot_date": None, "sha256": {}, "sources": {}}
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def record(relative_path: str, source: dict, *, derived: bool = False) -> None:
    """Pin one file: hash its current bytes and store its source metadata.

    By default this records a publisher fetch and moves snapshot_date to
    today. Pass derived=True for a file rebuilt from already-pinned inputs:
    its hash and source are updated but snapshot_date is left unchanged
    (and stays missing/None if absent).

    sort_keys makes regeneration byte-identical regardless of the order
    fetch scripts run in; without it the committed manifest's byte order
    silently depends on fetch sequence.
    """
    import datetime

    man = load()
    if not derived:
        man["snapshot_date"] = datetime.date.today().isoformat()
    full = Path(__file__).resolve().parents[2] / relative_path
    man.setdefault("sha256", {})[relative_path] = sha256(full)
    man.setdefault("sources", {})[relative_path] = source
    MANIFEST.write_text(
        json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def snapshot_age_days(man: dict, today: date | None = None) -> int | None:
    """Age of the manifest snapshot in days; None if missing/unparseable."""
    snap = man.get("snapshot_date")
    if not snap:
        return None
    try:
        return ((today or date.today()) - date.fromisoformat(snap)).days
    except ValueError:
        return None


def check(expected: dict[str, str], data_root: Path | None = None) -> tuple[list[str], list[str]]:
    """Return (missing, mismatched) relative paths vs current bytes.

    With data_root (a staged candidate's data directory), data/ pins resolve
    against it; pins outside data/ resolve against the repo root and only if
    listed in OUTSIDE_DATA_PINS. Absolute paths and escapes are rejected.
    """
    missing, mismatched = [], []
    root = Path(__file__).resolve().parents[2]
    for rel, digest in expected.items():
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"unsafe manifest pin: {rel!r}")
        if data_root is not None and (rel == "data" or rel.startswith("data/")):
            p = data_root / Path(rel).relative_to("data")
        elif data_root is not None:
            if rel not in OUTSIDE_DATA_PINS:
                raise ValueError(f"manifest pin outside data/ is not allowed: {rel!r}")
            p = root / rel
        else:
            p = root / rel
        if not p.exists():
            missing.append(rel)
        elif sha256(p) != digest:
            mismatched.append(rel)
    return missing, mismatched
