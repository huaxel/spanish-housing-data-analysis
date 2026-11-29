"""The audit's own claim counter must describe the loops it counts.

`total` drives the "N/N claims hold" headline, and nothing recomputed it from
the loops, so a `total +=` could be left pointing at the wrong block: the
2026-11-28 sweep bumped `cadastre_era_quality` to 22 for a 14-entry loop and
left `availability_split` at 14 for a 22-entry one. The two errors cancelled,
so the headline stayed right while every block's contribution was wrong — the
failure mode the audit exists to prevent, in the audit itself.

This derives each block's size from its iterable rather than trusting the
literal, so editing the claims in a block fails here until its `total +=`
follows. Loops with no `total +=` are left alone: `deficit_vivienda`'s
list-integrity checks are printed and counted in `failures` but deliberately
outside the value-claim denominator, as the comment above them says.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts/audit_claims.py"


def _list_sizes(tree: ast.Module) -> dict[str, int]:
    """Module-level `NAME = [...]` claim lists, by element count."""
    sizes = {}
    for node in tree.body:
        targets = []
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if not isinstance(value, (ast.List, ast.Tuple)):
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                sizes[target.id] = len(value.elts)
    return sizes


def _iterable_size(node: ast.For, sizes: dict[str, int]) -> int | None:
    """Size of a loop's iterable, or None when it cannot be known statically."""
    if isinstance(node.iter, (ast.Tuple, ast.List)):
        return len(node.iter.elts)
    if isinstance(node.iter, ast.Name):
        return sizes.get(node.iter.id)
    return None


def _declared_size(node: ast.AugAssign, sizes: dict[str, int]) -> int | None:
    """The N in `total += N`, resolving `len(NAME)` against the same table."""
    value = node.value
    if isinstance(value, ast.Constant) and isinstance(value.value, int):
        return value.value
    if (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "len"
        and len(value.args) == 1
        and isinstance(value.args[0], ast.Name)
    ):
        return sizes.get(value.args[0].id)
    return None


def _is_total(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.AugAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "total"
    )


def mismatches(source: Path) -> list[str]:
    """Every `total +=` that disagrees with the loop it follows."""
    tree = ast.parse(source.read_text(encoding="utf-8"))
    sizes = _list_sizes(tree)
    main = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"
    )

    problems: list[str] = []

    def scan(block: list[ast.stmt]) -> None:
        for index, statement in enumerate(block):
            if isinstance(statement, (ast.For, ast.While)):
                for field in ("body", "orelse"):
                    scan(getattr(statement, field, []))
            if not isinstance(statement, ast.For):
                continue
            # The convention is one `total +=` immediately after its loop, so
            # only the next statement counts; searching further would pair a
            # loop with a later block's counter.
            following = block[index + 1] if index + 1 < len(block) else None
            declared = following if following is not None and _is_total(following) else None
            if declared is None:
                continue
            expected = _iterable_size(statement, sizes)
            counted = _declared_size(declared, sizes)
            if expected is None or counted is None:
                continue
            if expected != counted:
                problems.append(
                    f"line {declared.lineno}: loop at {statement.lineno} has {expected} "
                    f"entries but `total += {counted}` ({counted - expected:+d})"
                )

    scan(main.body)
    return problems


def test_every_total_increment_matches_the_loop_it_counts():
    assert mismatches(SOURCE) == []


def test_the_check_catches_a_miscounted_block(tmp_path):
    # The 2026-11-28 state: the two counters swapped, so they cancelled.
    text = SOURCE.read_text(encoding="utf-8")
    era_ok = '    total += 14\n\n    es = _model_output("artifacts/cadastre_era_surface.json")'
    av_ok = '    total += 22\n\n    ratio = _model_output("artifacts/ratio_ccaa.json")'
    assert era_ok in text and av_ok in text, "anchors must identify the two counters"
    broken_text = text.replace(era_ok, era_ok.replace("+= 14", "+= 22")).replace(
        av_ok, av_ok.replace("+= 22", "+= 14")
    )
    assert broken_text != text, "fixture must change the counters"
    broken = tmp_path / "audit_claims.py"
    broken.write_text(broken_text, encoding="utf-8")
    problems = mismatches(broken)
    assert len(problems) == 2, problems
