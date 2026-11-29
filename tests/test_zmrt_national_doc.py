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
import math
import re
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


def _table(header_needle: str) -> list[list[str]]:
    """Cells of the markdown table whose header line contains `header_needle`."""
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.startswith("|") and header_needle in line:
            rows = []
            for row in lines[index + 2 :]:  # skip the header and its dashes
                if not row.startswith("|"):
                    break
                rows.append([cell.strip().strip("*") for cell in row.strip().strip("|").split("|")])
            return rows
    raise AssertionError(f"no table with header containing {header_needle!r}")


def _first_number(cell: str) -> float:
    match = re.search(r"[−-]?\d+(?:[.,]\d+)?", cell.replace("\u2212", "-"))
    assert match, f"no number in cell {cell!r}"
    return float(match.group(0).replace(",", ""))


def test_the_spillover_table_matches_the_battery_row_by_row():
    """Six rows, three numbers each, all resolved from `sensitivity.spillover`.

    Hand-listed claims pin a value; this pins the *table*, so a row that keeps
    the right estimate under the wrong control pool fails.
    """
    block = json.loads(ZMRT.read_text())["register_quarterly"]["sensitivity"]
    pools = {
        # The full sample's row calls this the headline; the balanced sample's
        # row does not, which is the only difference between them.
        "within CCAA (headline)": "baseline",
        "within CCAA": "baseline",
        "same comarca only": "same",
        "other comarcas only": "outside",
    }
    samples = {"all active": "full", "balanced": "balanced"}
    rows = _table("| Sample | Control pool | ATT | t | thinnest cell |")
    assert len(rows) == 6
    seen = set()
    for row in rows:
        sample_label, pool_label = row[0], row[1]
        att, t, thinnest = _first_number(row[2]), _first_number(row[3]), _first_number(row[4])
        sample, pool = samples[sample_label], pools[pool_label]
        seen.add((sample, pool))
        source = block[sample]["spillover"][pool]
        assert att == pytest.approx(source["pct"], abs=0.005), f"{sample_label} / {pool_label} ATT"
        assert t == pytest.approx(source["t"], abs=0.005), f"{sample_label} / {pool_label} t"
        assert thinnest == source["min_controls"], f"{sample_label} / {pool_label} thinnest cell"
    assert seen == {(s, p) for s in samples.values() for p in pools.values()}


def test_the_base_quarter_table_matches_the_battery_row_by_row():
    """Both columns per sample are `100·(exp(att) − 1)`, including the placebo.

    The artifact stores the post ATT pre-converted as `pct` and the placebo as a
    raw log point; an earlier version of this table converted the first and not
    the second, which is what a table-level check catches and a value-level one
    would not.
    """
    block = json.loads(ZMRT.read_text())["register_quarterly"]["sensitivity"]
    rows = _table("| Base quarter | All active markets | Placebo | Balanced | Placebo |")
    assert len(rows) == 4
    for index, row in enumerate(rows, start=1):
        assert _first_number(row[0]) == index, f"row {index} is labelled {row[0]!r}"
        for column, sample in ((1, "full"), (3, "balanced")):
            source = block[sample]["base_period"][str(index)]
            treat, placebo = row[column], row[column + 1]
            # ATT and its bootstrap t.
            assert _first_number(treat) == pytest.approx(source["pct"], abs=0.005)
            assert _first_number(treat.split("(")[1]) == pytest.approx(source["t_boot"], abs=0.005)
            assert _first_number(treat) == pytest.approx(
                100 * (math.exp(source["att"]) - 1), abs=0.006
            )
            # The placebo column, which is where the conversion bug lived: the
            # artifact keeps it as a log point, so the table has to convert it.
            placebo_pct = 100 * (math.exp(source["placebo"]["att"]) - 1)
            assert _first_number(placebo) == pytest.approx(placebo_pct, abs=0.006), (
                f"{sample} g-{index} placebo is not the converted log point"
            )
            assert _first_number(placebo.split("(")[1]) == pytest.approx(
                source["placebo_t_boot"], abs=0.005
            )


def test_the_matching_table_matches_the_artifact_row_by_row():
    block = json.loads(ZMRT.read_text())["register_quarterly"]["sensitivity"]
    rows = _table("| Band (log points) | Cohort median | Market by market |")
    assert [row[0] for row in rows] == ["0.10", "0.20", "0.40"]
    for row in rows:
        band = f"{float(row[0]):.1f}"
        median = block["full"]["matching"][band]
        market = block["full"]["matching_marketwise"][band]
        assert _first_number(row[1]) == pytest.approx(median["pct"], abs=0.005)
        assert _first_number(row[1].split("(")[1]) == pytest.approx(median["t"], abs=0.005)
        assert _first_number(row[2]) == pytest.approx(market["pct"], abs=0.005)
        assert _first_number(row[2].split("(")[1]) == pytest.approx(market["t"], abs=0.005)
        assert _first_number(row[3]) == market["bins"], f"band {row[0]}: bins"
        assert _first_number(row[4]) == market["treated_dropped"], f"band {row[0]}: dropped markets"
        assert _first_number(row[5]) == pytest.approx(market["placebo"]["t"], abs=0.005)


def test_the_aggregate_se_table_matches_the_artifact_row_by_row():
    overall = json.loads(ZMRT.read_text())["register_quarterly"]["att_overall"]
    rows = {row[0]: row for row in _table("| Blocks | Clusters | SE (pp) | t |")}
    expected = {
        "shared cohort arm, ρ = ½ (derived)": ("se_shared_arm", "t_shared_arm"),
        "shared cohort arm, ρ = 1 (bound)": ("se_shared_arm_upper", "t_shared_arm_upper"),
        "cell SE (ρ = 0)": ("se", "t_stat"),
    }
    for label, (se_key, t_key) in expected.items():
        row = rows[label]
        assert _first_number(row[2]) == pytest.approx(100 * overall[se_key], abs=0.005), label
        assert _first_number(row[3]) == pytest.approx(overall[t_key], abs=0.05), label


def test_the_note_states_the_number_of_figures_this_file_pins():
    """The count in the prose is part of the contract, not a flourish.

    The audit-status paragraph tells a reader how much of the note is gated. If
    this file grows and that sentence does not, the note is overstating its own
    coverage - the same drift, one level up.
    """
    # Wrapped prose, so compare on collapsed whitespace: the claim is about the
    # sentence, not about where the line breaks fall.
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    assert f"**{len(CLAIMS)} hand-listed figures**" in text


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
