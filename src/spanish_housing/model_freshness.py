"""Freshness-gate contract: which data each model output must have pinned.

Pure helpers — no duckdb, no filesystem access at import — so unit tests can
import this module without the marts database that scripts/audit_claims.py
opens at import time. The audit trusts an artifact's own `data_sha` only
after these checks confirm the artifact declared exactly the inputs its
producer is expected to consume.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping


def validate_data_sha(meta: Mapping, expected: Iterable[str]) -> list[str]:
    """Check that meta's `data_sha` is a dict whose key set equals `expected`.

    Returns human-readable problems (empty when valid). A missing or non-dict
    `data_sha` is rejected; an empty dict is valid only when `expected` is
    empty (synthetic outputs must still declare the empty map explicitly).
    Compares key sets only — never touches the filesystem.
    """
    problems: list[str] = []
    data_sha = meta.get("data_sha") if isinstance(meta, Mapping) else None
    if data_sha is None:
        problems.append(
            "missing 'data_sha' — declare the producer's inputs "
            "(an empty dict for synthetic outputs)"
        )
        return problems
    if not isinstance(data_sha, dict):
        problems.append(f"'data_sha' must be a mapping, got {type(data_sha).__name__}")
        return problems
    want = set(expected)
    got = set(data_sha)
    for rel in sorted(want - got):
        problems.append(f"missing required input {rel}")
    for rel in sorted(got - want):
        problems.append(f"unexpected input {rel}")
    return problems


def check_input_hashes(
    meta: Mapping,
    expected: Iterable[str],
    exists: Callable[[str], bool],
    digest: Callable[[str], str],
) -> list[str]:
    """Validate the data_sha shape, then verify each pinned hash.

    `exists`/`digest` are repo-relative-path callbacks so callers keep their
    own missing/changed-file behavior and SHA semantics; tests can stub them.
    """
    problems = validate_data_sha(meta, expected)
    if problems:
        return problems
    for rel in sorted(meta["data_sha"]):
        if not exists(rel):
            problems.append(f"input {rel} absent")
        elif digest(rel) != meta["data_sha"][rel]:
            problems.append(f"input {rel} changed since output")
    return problems


def contract_coverage_problems(
    registered_outputs: Iterable[str], expected_by_output: Mapping[str, Iterable[str]]
) -> list[str]:
    """Check the expected-inputs contract covers exactly the registered outputs.

    Every registered artifact path must have a declared tuple and the mapping
    must not declare extras. Repeated registrations of the same output share
    one key, so they agree by construction. Returns human-readable problems.
    """
    registered = set(registered_outputs)
    problems: list[str] = []
    for rel in sorted(registered - set(expected_by_output)):
        problems.append(f"registered output {rel} has no expected-inputs declaration")
    for rel in sorted(set(expected_by_output) - registered):
        problems.append(f"expected-inputs declaration for {rel} is not a registered output")
    return problems
