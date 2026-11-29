"""Tie the design note's argued figures to the artifacts that produce them.

`docs/explorations/zmrt_national.md` is not in `audit_doc_numbers.COVERED_DOCS`
and the reason is arithmetic rather than principle: the note quotes **742**
result-like numbers, most of them per-row calibration figures, so pinning it to
the claim ledger would mean either hundreds of claim entries or a long allowlist
— and an allowlist covering a whole document checks nothing.

So this checks the figures the note's *arguments* turn on, in the direction that
has actually failed before in this project: an artifact moves, the prose keeps
the old number, and every gate stays green. Each entry names a JSON path and the
precision the prose quotes it at; the number is resolved from the artifact and
must appear in the note. Nothing is hardcoded on the artifact side, so a rebuilt
run that changes a value fails here instead of leaving the prose on the old one,
and a prose edit to a different number fails here too.

This is deliberately weaker than the doc-number audit and says so: it pins
roughly thirty figures, not all of them. The alternative — allowlisting ~700
numbers — would look stricter and check less.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_doc_numbers as audit  # noqa: E402

NOTE = ROOT / "docs/explorations/zmrt_national.md"
ZMRT = ROOT / "artifacts/zmrt_national.json"
CALIB = ROOT / "artifacts/zmrt_calibration.json"

# (label, artifact file, JSON path, scale, decimals quoted, tolerance)
# `scale` is 100 where the prose quotes a rate as a percentage.
CLAIMS: list[tuple[str, Path, tuple[str, ...], float, int, float]] = [
    # The register check: the numbers the single estimate rests on.
    ("register ATT", ZMRT, ("register_quarterly", "att_pct"), 1, 2, 0.005),
    ("register ATT balanced", ZMRT, ("register_quarterly", "balanced", "att_pct"), 1, 2, 0.005),
    ("register TWFE", ZMRT, ("register_quarterly", "twfe", "pct"), 1, 2, 0.005),
    ("register within-comarca", ZMRT, ("register_quarterly", "twfe_comarca", "pct"), 1, 2, 0.005),
    ("register within-comarca t", ZMRT, ("register_quarterly", "twfe_comarca", "t"), 1, 2, 0.005),
    (
        "register mixed comarcas",
        ZMRT,
        ("register_quarterly", "twfe_comarca", "mixed_comarcas"),
        1,
        0,
        0.0,
    ),
    (
        "within-comarca placebo",
        ZMRT,
        ("register_quarterly", "twfe_comarca_placebo", "pct"),
        1,
        2,
        0.005,
    ),
    (
        "within-comarca placebo t",
        ZMRT,
        ("register_quarterly", "twfe_comarca_placebo", "t"),
        1,
        2,
        0.005,
    ),
    # Spillover, both scopes.
    (
        "spillover same-comarca",
        ZMRT,
        ("register_quarterly", "sensitivity", "full", "spillover", "same", "pct"),
        1,
        2,
        0.005,
    ),
    (
        "spillover outside-comarca",
        ZMRT,
        ("register_quarterly", "sensitivity", "full", "spillover", "outside", "pct"),
        1,
        2,
        0.005,
    ),
    (
        "spillover same thinnest cell",
        ZMRT,
        ("register_quarterly", "sensitivity", "full", "spillover", "same", "min_controls"),
        1,
        0,
        0.0,
    ),
    (
        "spillover outside thinnest cell",
        ZMRT,
        ("register_quarterly", "sensitivity", "full", "spillover", "outside", "min_controls"),
        1,
        0,
        0.0,
    ),
    # Matching, market by market, and what it costs.
    (
        "matched 0.10",
        ZMRT,
        ("register_quarterly", "sensitivity", "full", "matching_marketwise", "0.1", "pct"),
        1,
        2,
        0.005,
    ),
    (
        "matched 0.20",
        ZMRT,
        ("register_quarterly", "sensitivity", "full", "matching_marketwise", "0.2", "pct"),
        1,
        2,
        0.005,
    ),
    (
        "matched 0.40",
        ZMRT,
        ("register_quarterly", "sensitivity", "full", "matching_marketwise", "0.4", "pct"),
        1,
        2,
        0.005,
    ),
    (
        "matched 0.10 dropped markets",
        ZMRT,
        (
            "register_quarterly",
            "sensitivity",
            "full",
            "matching_marketwise",
            "0.1",
            "treated_dropped",
        ),
        1,
        0,
        0.0,
    ),
    (
        "matched 0.20 dropped markets",
        ZMRT,
        (
            "register_quarterly",
            "sensitivity",
            "full",
            "matching_marketwise",
            "0.2",
            "treated_dropped",
        ),
        1,
        0,
        0.0,
    ),
    # Persistence, estimated from the register rather than assumed.
    ("residual autocorrelation", ZMRT, ("persistence", "rho_quarterly"), 1, 3, 0.0005),
    ("persistence markets", ZMRT, ("persistence", "markets"), 1, 0, 0.0),
    # Calibration: the instrument's own measured behaviour.
    ("cell SE bias", CALIB, ("results", "headline", "se_bias_cell"), 100, 1, 0.05),
    ("cell coverage", CALIB, ("results", "headline", "coverage_cell"), 100, 1, 0.05),
    ("block SE bias", CALIB, ("results", "headline", "se_bias_block"), 100, 1, 0.05),
    ("shared-arm SE bias", CALIB, ("results", "headline", "se_bias_shared"), 100, 1, 0.05),
    ("shared-arm coverage", CALIB, ("results", "headline", "coverage_shared"), 100, 1, 0.05),
    ("gate false failures", CALIB, ("results", "headline", "pretrend_reject"), 100, 1, 0.05),
    (
        "gate on the nearest window",
        CALIB,
        ("results", "headline", "pretrend_reject_single_window"),
        100,
        1,
        0.05,
    ),
    ("effect test at its own MDE", CALIB, ("results", "at_mde", "detection_rate"), 100, 1, 0.05),
    ("advertised MDE in pp", CALIB, ("results", "at_mde", "claimed_mde"), 100, 2, 0.005),
    ("effect test size at a true zero", CALIB, ("results", "null", "detection_rate"), 100, 1, 0.05),
    (
        "effect test size at twenty controls",
        CALIB,
        ("results", "pool20", "detection_rate"),
        100,
        1,
        0.05,
    ),
    (
        "gate false failures at the artifact's shape",
        CALIB,
        ("results", "artifact_shape_null", "pretrend_reject"),
        100,
        1,
        0.05,
    ),
    (
        "gate power at 0.5 pp/yr",
        CALIB,
        ("results", "artifact_shape_slope_half", "pretrend_reject"),
        100,
        1,
        0.05,
    ),
    (
        "gate power at 1 pp/yr",
        CALIB,
        ("results", "artifact_shape_slope_one", "pretrend_reject"),
        100,
        1,
        0.05,
    ),
    (
        "gate power at 2 pp/yr",
        CALIB,
        ("results", "artifact_shape_slope_two", "pretrend_reject"),
        100,
        1,
        0.05,
    ),
    ("four-region true SD", CALIB, ("results", "four_regions", "true_sd"), 1, 4, 0.00005),
    # The register-shape battery: what each variance route does at the shape the
    # register actually has, which is the table the note's conclusion rests on.
    (
        "register-shape cell SE bias",
        CALIB,
        ("register_shape", "null", "cell", "bias"),
        100,
        1,
        0.05,
    ),
    (
        "register-shape cell coverage",
        CALIB,
        ("register_shape", "null", "cell", "coverage"),
        100,
        1,
        0.05,
    ),
    (
        "register-shape derived bias",
        CALIB,
        ("register_shape", "null", "shared", "bias"),
        100,
        1,
        0.05,
    ),
    (
        "register-shape derived coverage",
        CALIB,
        ("register_shape", "null", "shared", "coverage"),
        100,
        1,
        0.05,
    ),
    (
        "register-shape bootstrap bias",
        CALIB,
        ("register_shape", "null", "block", "bias"),
        100,
        1,
        0.05,
    ),
    (
        "register-shape bootstrap coverage",
        CALIB,
        ("register_shape", "null", "block", "coverage"),
        100,
        1,
        0.05,
    ),
    ("register-shape bound bias", CALIB, ("register_shape", "null", "upper", "bias"), 100, 1, 0.05),
    # ... and with the persistence the register actually has in it.
    (
        "persistent derived bias",
        CALIB,
        ("register_shape", "persistent", "shared", "bias"),
        100,
        1,
        0.05,
    ),
    (
        "persistent derived coverage",
        CALIB,
        ("register_shape", "persistent", "shared", "coverage"),
        100,
        1,
        0.05,
    ),
    (
        "persistent bootstrap coverage",
        CALIB,
        ("register_shape", "persistent", "block", "coverage"),
        100,
        1,
        0.05,
    ),
    # The cluster route, priced and rejected. CR1 bias is quoted as a shortfall,
    # so its magnitude is what the prose prints.
    ("CR1 shortfall", CALIB, ("cluster_inference", "national_pool", "cr1_bias"), -100, 1, 0.05),
    ("CR1 coverage", CALIB, ("cluster_inference", "national_pool", "cr1_coverage"), 100, 1, 0.05),
    (
        "wild bootstrap coverage",
        CALIB,
        ("cluster_inference", "national_pool", "wild_coverage"),
        100,
        1,
        0.05,
    ),
    (
        "wild bootstrap size",
        CALIB,
        ("cluster_inference", "national_pool", "wild_size"),
        100,
        1,
        0.05,
    ),
]


def _value(artifacts: dict[Path, dict], artifact: Path, path: tuple[str, ...]) -> float:
    node = artifacts[artifact]
    for key in path:
        node = node[key]
    return float(node)


def _numbers(text: str) -> list[float]:
    return [value for value, _slack, _group in audit.doc_numbers(text)]


@pytest.fixture(scope="module")
def note_numbers() -> list[float]:
    return _numbers(NOTE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def artifacts() -> dict[Path, dict]:
    return {p: json.loads(p.read_text()) for p in (ZMRT, CALIB)}


def test_the_note_quotes_the_numbers_its_artifacts_produce(note_numbers, artifacts):
    missing = []
    for label, artifact, path, scale, decimals, tol in CLAIMS:
        want = round(_value(artifacts, artifact, path) * scale, decimals)
        if not any(abs(n - want) <= tol for n in note_numbers):
            missing.append(f"{label}: wants {want} from {'.'.join(path)}")
    assert not missing, "the note no longer quotes its own artifact:\n" + "\n".join(missing)


def test_the_pins_are_not_vacuous(note_numbers, artifacts):
    """A number that no artifact produces must not be findable.

    The extractor returns 376 distinct values from this note, so "some number is
    present" would pass trivially; this says the match is doing work.
    """
    assert len(note_numbers) > 100
    assert not any(abs(n - 42.4242) <= 0.005 for n in note_numbers)
    # Every claim must discriminate at its own precision: were the artifact to
    # move by one unit in the last place it quotes, the note would no longer
    # match. Checked on a sample, because the property is about the format.
    for label, _artifact, _path, _scale, decimals, tol in CLAIMS:
        step = 10.0**-decimals
        assert step > tol, f"{label}: tolerance {tol} swallows a {step} step"


def test_the_note_states_the_number_of_figures_this_file_pins():
    """The count in the prose is part of the contract, not a flourish.

    The audit-status paragraph tells a reader how much of the note is gated. If
    this file grows and that sentence does not, the note is overstating its own
    coverage - the same drift, one level up.
    """
    # Wrapped prose, so compare on collapsed whitespace: the claim is about the
    # sentence, not about where the line breaks fall.
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    assert f"**{len(CLAIMS)} figures the arguments here turn on**" in text


def test_the_note_is_still_the_document_these_pins_describe():
    """A guard on the guard: the file and its argued sections must exist."""
    text = NOTE.read_text(encoding="utf-8")
    assert NOTE.is_file()
    for heading in (
        "## Outcome grain and timing: the register check",
        "**Spillover, measured in the direction the threat predicts.**",
        "Amendment A1",
    ):
        assert heading in text, f"the note lost the section these pins describe: {heading}"
