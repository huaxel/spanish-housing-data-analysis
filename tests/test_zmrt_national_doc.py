"""Tie the design note's argued figures to the artifacts that produce them.

`docs/explorations/zmrt_national.md` is not in `audit_doc_numbers.COVERED_DOCS`
and the reason is arithmetic rather than principle: the note quotes over nine
hundred result-like numbers, most of them per-row calibration figures, so pinning
it to the claim ledger would mean either hundreds of claim entries or a long
allowlist — and an allowlist covering a whole document checks nothing.

So this checks the figures the note's *arguments* turn on, in the direction that
has actually failed before in this project: an artifact moves, the prose keeps
the old number, and every gate stays green. Each entry names a JSON path and the
precision the prose quotes it at; the number is resolved from the artifact and
must appear in the note. Nothing is hardcoded on the artifact side, so a rebuilt
run that changes a value fails here instead of leaving the prose on the old one,
and a prose edit to a different number fails here too.

This is deliberately weaker than the doc-number audit and says so: it pins the
figures the arguments turn on, not all of them. The alternative — allowlisting
every number in the file — would look stricter and check less.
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

# Every check here resolves a figure from an artifact, and artifacts/ is
# git-ignored, so a fresh checkout has nothing to compare against. Skipping is
# honest: the contract is unverified there, not satisfied.
pytestmark = pytest.mark.skipif(
    not ZMRT.exists() or not CALIB.exists(),
    reason="artifacts not built (make analysis)",
)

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
    # The national shape: seventeen clusters, Cataluña holding most of the treated
    # markets. These are the numbers that forecast the verdict before the fetch.
    ("national shape ATT", CALIB, ("results", "national_shape", "mean_att"), 100, 2, 0.005),
    (
        "national shape A1 coverage",
        CALIB,
        ("results", "national_shape", "a1_coverage_mean"),
        100,
        1,
        0.05,
    ),
    (
        "national shape block coverage",
        CALIB,
        ("results", "national_shape", "coverage_block"),
        100,
        1,
        0.05,
    ),
    (
        "national shape cell coverage",
        CALIB,
        ("results", "national_shape", "coverage_cell"),
        100,
        0,
        0.5,
    ),
    (
        "national shape block shortfall",
        CALIB,
        ("results", "national_shape", "se_bias_block"),
        -100,
        1,
        0.05,
    ),
    (
        "national shape cell shortfall",
        CALIB,
        ("results", "national_shape", "se_bias_cell"),
        -100,
        1,
        0.05,
    ),
    (
        "national shape directional",
        CALIB,
        ("results", "national_shape", "verdicts", "DIRECTIONAL_ONLY"),
        1,
        0,
        0.0,
    ),
    (
        "national shape pretrend",
        CALIB,
        ("results", "national_shape", "verdicts", "NOT_IDENTIFIABLE_PRETREND"),
        1,
        0,
        0.0,
    ),
    # The ladder at the national shape: which route holds there, and which do not.
    (
        "national shape derived bias",
        CALIB,
        ("results", "national_shape", "rho_curve", "0.5", "bias"),
        100,
        1,
        0.05,
    ),
    (
        "national shape derived coverage",
        CALIB,
        ("results", "national_shape", "rho_curve", "0.5", "coverage"),
        100,
        1,
        0.05,
    ),
    (
        "national shape quarter-rho coverage",
        CALIB,
        ("results", "national_shape", "rho_curve", "0.25", "coverage"),
        100,
        1,
        0.05,
    ),
    (
        "national shape between coverage",
        CALIB,
        ("results", "national_shape", "coverage_between"),
        100,
        1,
        0.05,
    ),
    # Amendment A2 measured on the rule itself, not only on the interval. The
    # gate is part of the rule, so its failure count is pinned here too: the
    # first version of this measurement left the gate block-priced and reported
    # 49 failures as if pricing could not move them.
    (
        "A2 detections at a true zero",
        CALIB,
        ("results", "national_shape_a2_null", "verdicts_a2", "ESTIMATE_DETECTED"),
        1,
        0,
        0.0,
    ),
    (
        "A2 gate failures",
        CALIB,
        ("results", "national_shape_a2_null", "verdicts_a2", "NOT_IDENTIFIABLE_PRETREND"),
        1,
        0,
        0.0,
    ),
    (
        "rule gate failures, block priced",
        CALIB,
        ("results", "national_shape", "pretrend_reject_block"),
        100,
        1,
        0.05,
    ),
    (
        "gate false failures, derived priced",
        CALIB,
        ("results", "national_shape", "pretrend_reject_shared"),
        100,
        1,
        0.05,
    ),
    (
        "A2 detections at the block MDE",
        CALIB,
        ("results", "national_shape_a2_at_block_mde", "verdicts_a2", "ESTIMATE_DETECTED"),
        1,
        0,
        0.0,
    ),
    (
        "A2 detections at its own MDE",
        CALIB,
        ("results", "national_shape_a2_at_own_mde", "verdicts_a2", "ESTIMATE_DETECTED"),
        1,
        0,
        0.0,
    ),
    (
        "A2 own MDE",
        CALIB,
        ("results", "national_shape_a2_at_own_mde", "derived_mde_80pct_power"),
        100,
        2,
        0.005,
    ),
    (
        "A2 derived SE, which is also the shared-arm SE",
        CALIB,
        ("results", "national_shape_a2_at_own_mde", "mean_derived_se"),
        100,
        1,
        0.05,
    ),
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


def _assert_cell(cell: str, expected: float, dp: int, label: str) -> None:
    """One table cell: the number printed must be `expected` at `dp` decimals."""
    want = round(expected, dp)
    got = _first_number(cell)
    assert abs(got - want) <= 0.5 * 10.0**-dp + 1e-9, f"{label}: {got} is not {want}"


def test_the_calibration_tables_match_the_artifact_row_by_row():
    """The calibration section's five tables, row by row against `results.*`.

    These are the numbers that decide whether the instrument measures anything,
    and they are quoted once per design. Pinning them as a table means a row
    copied from the wrong design fails here, which no list of values can catch.
    """
    results = json.loads(CALIB.read_text())["results"]

    # True effect row: the same panel with tau = 0, -3% and -7%.
    for row in _table("| True effect | Bias | True SD |"):
        design = {"0": "null", "−3.0%": "small", "−7.0%": "headline"}[row[0].replace("-", "−")]
        source = results[design]
        _assert_cell(row[1], source["bias"], 4, f"{design} bias")
        _assert_cell(row[2], source["true_sd"], 5, f"{design} true SD")
        _assert_cell(row[3], source["mean_cell_se"], 5, f"{design} cell SE")
        _assert_cell(row[4], source["mean_block_se"], 5, f"{design} block SE")
        cell_cov, block_cov = row[5].split("/")
        _assert_cell(cell_cov, 100 * source["coverage_cell"], 0, f"{design} cell coverage")
        _assert_cell(block_cov, 100 * source["coverage_block"], 0, f"{design} block coverage")
        _assert_cell(row[6], 100 * source["pretrend_reject"], 0, f"{design} gate")

    # The gate, priced three ways.
    gate_rows = {row[0]: row[1] for row in _table("| Gate | P(fail) on a flat pre-period |")}
    for label, key in (
        ("pooled placebo, cell SE", "pretrend_reject"),
        ("pooled placebo, cluster bootstrap SE", "pretrend_reject_block"),
        ("one window per cohort (nearest the base), cell SE", "pretrend_reject_single_window"),
    ):
        _assert_cell(gate_rows[label], 100 * results["headline"][key], 0, label)

    # Thin against thick control pools.
    for row in _table("| Controls per region | Cell SE vs true SD |"):
        design = {"5": "headline", "20": "pool20"}[row[0]]
        source = results[design]
        _assert_cell(row[1], 100 * source["se_bias_cell"], 1, f"{design} cell bias")
        _assert_cell(row[2], 100 * source["se_bias_block"], 1, f"{design} block bias")
        cell_cov, block_cov = row[3].split("/")
        _assert_cell(cell_cov, 100 * source["coverage_cell"], 0, f"{design} cell coverage")
        _assert_cell(block_cov, 100 * source["coverage_block"], 0, f"{design} block coverage")
        _assert_cell(row[4], 100 * source["pretrend_reject"], 1, f"{design} gate")
        # The size column is measured at a true zero effect, so it comes from the
        # tau = 0 design at the same control thickness, not from `source`.
        size_design = {"5": "null", "20": "pool20"}[row[0]]
        _assert_cell(row[5], 100 * results[size_design]["detection_rate"], 1, f"{design} size")

    # Four designs, including the two that isolate the cause of the gate's excess.
    designs = {
        "5 controls, 2 cohorts": "headline",
        "20 controls, 2 cohorts": "pool20",
        "20 controls, noiseless control arm": "pool20_noiseless_controls",
        "20 controls, 4 independent cohorts": "pool20_four_cohorts",
    }
    for row in _table("| Design | Cell SE vs true SD | Block SE vs true SD |"):
        source = results[designs[row[0]]]
        _assert_cell(row[1], 100 * source["se_bias_cell"], 1, f"{row[0]} cell bias")
        _assert_cell(row[2], 100 * source["se_bias_block"], 1, f"{row[0]} block bias")
        cell_cov, block_cov = row[3].split("/")
        _assert_cell(cell_cov, 100 * source["coverage_cell"], 0, f"{row[0]} cell coverage")
        _assert_cell(block_cov, 100 * source["coverage_block"], 0, f"{row[0]} block coverage")
        _assert_cell(row[4], 100 * source["pretrend_reject"], 1, f"{row[0]} gate")

    # Between-cell pricing, under a constant effect and under heterogeneity.
    # The constant-effect row is the twenty-control, three-cohort design; the
    # heterogeneity row holds the cohort sizes and effects fixed and varies only
    # whether the effect is constant. Naming them the wrong way round is the
    # mistake this mapping exists to make impossible.
    between = {
        "constant effect": "pool20_three_cohorts",
        "effects differ (−3%, −6%, −9%)": "hetero_three_cohorts",
    }
    for row in _table("| Design | Cell SE vs true | Between-cell SE vs true |"):
        source = results[between[row[0].replace("-", "−")]]
        _assert_cell(row[1], 100 * source["se_bias_cell"], 1, f"{row[0]} cell")
        _assert_cell(row[2], 100 * source["se_bias_between"], 1, f"{row[0]} between")
        _assert_cell(row[3], 100 * source["se_bias_block"], 1, f"{row[0]} block")
        cell_cov, between_cov, block_cov = row[4].split("/")
        _assert_cell(cell_cov, 100 * source["coverage_cell"], 0, f"{row[0]} cell coverage")
        _assert_cell(between_cov, 100 * source["coverage_between"], 0, f"{row[0]} between coverage")
        _assert_cell(block_cov, 100 * source["coverage_block"], 0, f"{row[0]} block coverage")


TAU_ZERO_DESIGNS = (
    # The fourteen designs run at a true zero effect: the twelve-region battery,
    # the four-region shape, and the artifact's own one-CCAA shape. Designs with
    # a pre-slope are deliberately absent — their gate rate is power, not size.
    "null",
    "small",
    "headline",
    "at_mde",
    "pool20",
    "pool20_noiseless_controls",
    "pool20_four_cohorts",
    "pool20_three_cohorts",
    "hetero_three_cohorts",
    "unequal_cohorts",
    "pool20_ar08",
    "lone_cohort",
    "four_regions",
    "artifact_shape_null",
)

RHO_GATE_KEYS = {
    "0": "pretrend_reject",
    "½": "pretrend_reject_shared",
    "1": "pretrend_reject_shared_upper",
}


def _assert_endpoints(printed: list[str], low: float, high: float, dp: int, label: str) -> None:
    """A printed range must be the range, whichever way round it is written."""
    assert len(printed) == 2, f"{label}: {printed}"
    values = [_first_number(cell) for cell in printed]
    tolerance = 0.5 * 10.0**-dp + 1e-9
    forward = (
        abs(values[0] - round(low, dp)) <= tolerance
        and abs(values[1] - round(high, dp)) <= tolerance
    )
    backward = (
        abs(values[1] - round(low, dp)) <= tolerance
        and abs(values[0] - round(high, dp)) <= tolerance
    )
    assert forward or backward, (
        f"{label}: printed {values} but the artifact spans {low:.3f} to {high:.3f}"
    )


def test_the_rho_table_ranges_span_the_designs_they_claim_to():
    """A range is only as current as the designs it was computed over.

    The note's ρ table quotes a worst case per pricing; this recomputes each
    endpoint from the fourteen tau = 0 designs, so a design joining the battery
    without the range moving fails here instead of quietly narrowing the claim.
    """
    results = json.loads(CALIB.read_text())["results"]
    for design in TAU_ZERO_DESIGNS:
        assert design in results, f"the ρ scope names a design the artifact lost: {design}"

    rows = {
        row[0].split(" (")[0]: row for row in _table("| Within-group correlation | vs true SD |")
    }
    expected_rows = {"ρ = 0": "0", "ρ = ½": "½", "ρ = 1": "1"}
    assert set(rows) == set(expected_rows), sorted(rows)

    for label, key in expected_rows.items():
        rows_label = next(k for k in rows if k.strip("*") == label)
        row = [cell.replace("*", "") for cell in rows[rows_label]]
        gate_key = RHO_GATE_KEYS[key]
        rho_key = {"0": "0.0", "½": "0.5", "1": "1.0"}[key]
        biases = [100 * results[d]["rho_curve"][rho_key]["bias"] for d in TAU_ZERO_DESIGNS]
        coverages = [100 * results[d]["rho_curve"][rho_key]["coverage"] for d in TAU_ZERO_DESIGNS]
        gates = [
            100 * results[d][gate_key]
            for d in TAU_ZERO_DESIGNS
            if results[d].get(gate_key) is not None
        ]
        # The printed order differs by row (a negative range is written from the
        # smaller magnitude), so the pair is compared as a set of endpoints.
        _assert_endpoints(row[1].split(" to "), min(biases), max(biases), 1, f"{label} bias")
        _assert_endpoints(row[2].split("–"), min(coverages), max(coverages), 0, f"{label} coverage")
        _assert_endpoints(row[3].split("–"), min(gates), max(gates), 1, f"{label} gate")


def test_the_cohort_median_matching_table_matches_the_artifact_row_by_row():
    block = json.loads(ZMRT.read_text())["register_quarterly"]["sensitivity"]
    for row in _table("| Band (log points) | All active markets | t | Controls/cell |"):
        band = f"{float(row[0]):.1f}"
        source = block["full"]["matching"][band]
        _assert_cell(row[1], source["pct"], 2, f"band {band} ATT")
        _assert_cell(row[2], source["t"], 1, f"band {band} t")
        _assert_cell(row[3], source["mean_controls"], 0, f"band {band} controls")
        _assert_cell(row[4], source["placebo"]["pct"], 2, f"band {band} placebo")
        _assert_cell(row[4].split("(")[1], source["placebo"]["t"], 1, f"band {band} placebo t")
        _assert_cell(row[5], block["balanced"]["matching"][band]["pct"], 2, f"band {band} balanced")


def test_the_pre_fetch_forecast_is_the_arithmetic_it_says_it_is():
    """The forecast for the national run is a cluster-count calculation.

    It says a draw omits a given region with probability (1 − 1/17)^17 = 36.3%,
    so a region that designates alone is absent from a third of draws and the
    coverage floor is not cleared. That claim is checkable arithmetic, not a
    simulation, and this holds the note to the number.
    """
    clusters = 17  # Spain's CCAA
    omitted = (1 - 1 / clusters) ** clusters
    # The number in the note is the omission probability, not its complement:
    # writing 36.3% here first is what the check is for.
    assert round(100 * omitted, 1) == 35.7
    assert round(100 * (1 - omitted), 1) == 64.3

    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    assert "17 CCAA" in text
    assert "(1 − 1/17)^17 = 35.7%" in text
    assert "it appears in 64.3% of" in text
    # The forecast must be attributed to arithmetic rather than to a run.
    assert "arithmetic on the cluster count, not a simulation result" in text
    # And it must stay conditional: a balanced national register weakens it.
    assert "the forecast weakens in proportion" in text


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


def test_the_note_still_carries_the_census_it_claims():
    """The census sentence is a magnitude claim, and it has to stay true.

    Stated as bounds rather than an exact count on purpose: this note changes on
    every pass, and a figure that must be edited each time is a figure readers
    stop trusting. A bound can only be falsified by the document shrinking below
    what it claims, which would mean the sentence is describing a different file.
    """
    numbers = audit.doc_numbers(NOTE.read_text(encoding="utf-8"))
    distinct = {round(n, 6) for n, _slack, _group in numbers}
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    assert "over 900 numeric" in text
    assert "more than 400 of them distinct" in text
    assert len(numbers) > 900, len(numbers)
    assert len(distinct) > 400, len(distinct)


def test_the_a2_table_cannot_be_satisfied_by_a_stray_number():
    """The A2 table's cells are pinned by their whole row, not by a bare number.

    The general claim list asks whether a value appears *somewhere* in a
    nine-hundred-token document, which is the right question for a figure like
    −6.83 but the wrong one for `8 of 200`: a stray "8" satisfies it, and an
    independent reviewer showed exactly that by editing the cell to `3 of 200`
    and watching every test stay green. So these rows are matched as rows,
    assembled from the artifact, and a cell edited to any other number fails.
    """
    results = json.loads(CALIB.read_text(encoding="utf-8"))["results"]
    national = results["national_shape"]
    sims = national["sims"]
    null = results["national_shape_a2_null"]["verdicts_a2"]
    at_block = results["national_shape_a2_at_block_mde"]["verdicts_a2"]
    at_own = results["national_shape_a2_at_own_mde"]["verdicts_a2"]

    def rate(count: int) -> str:
        return f"{100 * count / sims:.1f}%"

    own_mde = results["national_shape_a2_at_own_mde"]["derived_mde_80pct_power"]
    block_fails = round(national["pretrend_reject_block"] * sims)
    gate_fails = null["NOT_IDENTIFIABLE_PRETREND"]

    def row(label: str, count: int) -> str:
        return f"| {label} | {count} of {sims} ({rate(count)}) |"

    text = NOTE.read_text(encoding="utf-8")
    rows = [
        row("`ESTIMATE_DETECTED` at a true zero", null["ESTIMATE_DETECTED"]),
        row("`ESTIMATE_DETECTED` at −2.18 pp, the block SE's MDE", at_block["ESTIMATE_DETECTED"]),
        row("`ESTIMATE_DETECTED` at −2.56 pp, A2's own MDE", at_own["ESTIMATE_DETECTED"]),
        f"| pre-trend failures, gate priced by ρ = ½ | {gate_fails} of {sims},"
        f" against {block_fails} under the block gate |",
        f"| A2's own 80%-power MDE | **{100 * own_mde:.2f} pp** |",
        f"| the refused block SE's MDE | {100 * national['claimed_mde']:.2f} pp |",
    ]
    missing = [row for row in rows if row not in text]
    assert not missing, "the A2 table no longer states what its artifact produces:\n" + "\n".join(
        missing
    )

    # The prose also reports the false-detection rate among the panels that pass
    # the gate: the number a reader who cares about the gate wants, and the one
    # the marginal 4.0% can hide.
    passing = null["ESTIMATE_DETECTED"] + null["ESTIMATE_NULL"]
    assert (
        f"{100 * null['ESTIMATE_DETECTED'] / passing:.1f}% of the panels that pass the gate" in text
    )
