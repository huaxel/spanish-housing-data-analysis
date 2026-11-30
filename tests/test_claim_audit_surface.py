"""The claim audit's declared surface has to match the surface it uses.

A service that says "the pinned series decide it" is worth nothing if the list
of pinned series can grow, shrink, or go unused without anyone noticing. These
checks hold `SOURCES` to `RECORDS`: no record may lean on a series the service
does not declare, no declared series may stand with no claim behind it, and the
document that advertises the surface may not omit a declared series.

They need no marts: they are structural, and they run on a bare checkout.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DOC = ROOT / "docs" / "claim_audits.md"
ROADMAP = ROOT / "docs" / "roadmap.md"
ARTIFACT = ROOT / "artifacts" / "external_claims.json"


def _load():
    spec = importlib.util.spec_from_file_location(
        "audit_external_claims_surface", ROOT / "scripts" / "audit_external_claims.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


audit = _load()


def test_no_record_leans_on_a_series_the_service_does_not_declare():
    unknown = {(r.id, key) for r in audit.RECORDS for key in r.sources if key not in audit.SOURCES}
    assert not unknown, f"records audit undeclared series: {sorted(unknown)}"


def test_every_record_declares_what_it_rests_on():
    undeclared = [r.id for r in audit.RECORDS if not r.sources]
    assert not undeclared, f"records with no declared source: {undeclared}"


def test_no_declared_series_stands_without_a_claim():
    """A declared series with no claim behind it is a promise, not a capability.

    This is the check that stops the surface being padded: adding a row for a
    series the audit has never actually used would advertise coverage the
    service cannot demonstrate.
    """
    used = {key for r in audit.RECORDS for key in r.sources}
    unused = sorted(set(audit.SOURCES) - used)
    assert not unused, f"declared but unused series: {unused}"


def test_each_series_says_what_it_cannot_settle():
    """The `cannot` column is the load-bearing half of the declaration."""
    for key, series in audit.SOURCES.items():
        assert series.settles.strip(), f"{key}: no stated capability"
        assert series.cannot.strip(), f"{key}: no stated limit"
        assert series.source.strip(), f"{key}: no pinned source named"
        # A limit that is shorter than a clause is usually a placeholder.
        assert len(series.cannot) > 20, f"{key}: limit is not a statement"


def test_the_doc_advertises_every_declared_series():
    text = DOC.read_text(encoding="utf-8")
    missing = [key for key in audit.SOURCES if f"`{key}`" not in text]
    assert not missing, f"declared series absent from docs/claim_audits.md: {missing}"
    # And the command it points at has to exist.
    assert "--coverage" in text
    assert "--coverage" in (ROOT / "scripts" / "audit_external_claims.py").read_text(
        encoding="utf-8"
    )


@pytest.mark.skipif(not ARTIFACT.exists(), reason="external claims not audited yet")
def test_the_coverage_report_names_the_claims_resting_on_each_series():
    report = json.loads(ARTIFACT.read_text(encoding="utf-8"))["coverage"]
    assert set(report) == set(audit.SOURCES)
    for key, entry in report.items():
        assert entry["claims"], f"{key} is declared but no audited claim rests on it"
        assert entry["cannot"] == audit.SOURCES[key].cannot


@pytest.mark.skipif(not ARTIFACT.exists(), reason="external claims not audited yet")
def test_the_refusal_ledger_is_a_vocabulary_every_unverifiable_claim_names():
    """Every UNVERIFIABLE claim names exactly one input, by key in `MISSING`.

    The ledger's counts are derived from these keys, so the two things this
    check stops are the drifts prose always suffers: a refused claim that
    names no input (an excuse by omission) and an input declared with no
    claim behind it (a promise).
    """
    for record in audit.RECORDS:
        if record.unverifiable is None:
            assert record.missing is None, (
                f"{record.id}: a claim that was decided names a missing input"
            )
        else:
            assert record.missing in audit.MISSING, (
                f"{record.id}: missing input {record.missing!r} is not in the vocabulary"
            )
    unused = set(audit.MISSING) - {r.missing for r in audit.RECORDS if r.missing}
    assert not unused, f"declared but unused missing inputs: {sorted(unused)}"


@pytest.mark.skipif(not ARTIFACT.exists(), reason="external claims not audited yet")
def test_the_refusal_ledger_table_matches_the_artifact():
    """The doc's ledger table is pinned to the counts the artifact derives."""
    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    expected = {
        entry["label"]: len(entry["claims"]) for entry in artifact["missing_inputs"].values()
    }
    unverifiable = [record for record in artifact["records"] if record["verdict"] == "UNVERIFIABLE"]
    assert sum(expected.values()) == len(unverifiable)
    named = {record["missing"] for record in unverifiable}
    assert len(named) == len(expected)

    text = DOC.read_text(encoding="utf-8")
    start = text.index("**The missing inputs, as named by the records that needed them**")
    block = text[start:]
    block = block[: block.index("Each is publishable")]
    doc_counts: dict[str, int] = {}
    for line in block.splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 2 or not cells[1].isdigit():
            continue
        doc_counts[cells[0]] = int(cells[1])
    assert doc_counts == expected


def test_the_docs_report_the_verdict_mix_they_actually_produce():
    """Prose counts drift; the artifact does not.

    `docs/roadmap.md` summarised the audit as "seven published claims — four
    SUPPORTED, one PARTIAL, two UNVERIFIABLE" two records after that stopped
    being true. The counts are now derived from the artifact rather than trusted.
    """
    records = json.loads(ARTIFACT.read_text(encoding="utf-8"))["records"]
    counts: dict[str, int] = {}
    for record in records:
        counts[record["verdict"]] = counts.get(record["verdict"], 0) + 1

    # The roadmap spells its counts out, so the check reads them the same way.
    words = {
        1: "one",
        2: "two",
        3: "three",
        4: "four",
        5: "five",
        6: "six",
        7: "seven",
        8: "eight",
        9: "nine",
        10: "ten",
        11: "eleven",
        12: "twelve",
        13: "thirteen",
        14: "fourteen",
        15: "fifteen",
        16: "sixteen",
        17: "seventeen",
        18: "eighteen",
        19: "nineteen",
        20: "twenty",
        21: "twenty-one",
        22: "twenty-two",
        23: "twenty-three",
        24: "twenty-four",
        25: "twenty-five",
        26: "twenty-six",
        27: "twenty-seven",
        28: "twenty-eight",
        29: "twenty-nine",
        30: "thirty",
        31: "thirty-one",
        32: "thirty-two",
        33: "thirty-three",
        34: "thirty-four",
        35: "thirty-five",
        36: "thirty-six",
        37: "thirty-seven",
        38: "thirty-eight",
        39: "thirty-nine",
        40: "forty",
        41: "forty-one",
        42: "forty-two",
        43: "forty-three",
        44: "forty-four",
        45: "forty-five",
        46: "forty-six",
        47: "forty-seven",
        48: "forty-eight",
        49: "forty-nine",
        50: "fifty",
        51: "fifty-one",
        52: "fifty-two",
        53: "fifty-three",
        54: "fifty-four",
        55: "fifty-five",
        56: "fifty-six",
        57: "fifty-seven",
        58: "fifty-eight",
        59: "fifty-nine",
        60: "sixty",
        61: "sixty-one",
        62: "sixty-two",
        63: "sixty-three",
        64: "sixty-four",
        65: "sixty-five",
        66: "sixty-six",
        67: "sixty-seven",
        68: "sixty-eight",
        69: "sixty-nine",
        70: "seventy",
        71: "seventy-one",
        72: "seventy-two",
        73: "seventy-three",
        74: "seventy-four",
        75: "seventy-five",
        76: "seventy-six",
        77: "seventy-seven",
        78: "seventy-eight",
        79: "seventy-nine",
        80: "eighty",
        81: "eighty-one",
        82: "eighty-two",
        83: "eighty-three",
        84: "eighty-four",
        85: "eighty-five",
        86: "eighty-six",
        87: "eighty-seven",
        88: "eighty-eight",
        89: "eighty-nine",
        90: "ninety",
        91: "ninety-one",
        92: "ninety-two",
        93: "ninety-three",
        94: "ninety-four",
        95: "ninety-five",
        96: "ninety-six",
        97: "ninety-seven",
        98: "ninety-eight",
        99: "ninety-nine",
        100: "one hundred",
        101: "one hundred and one",
        102: "one hundred and two",
        103: "one hundred and three",
        104: "one hundred and four",
        105: "one hundred and five",
        106: "one hundred and six",
        107: "one hundred and seven",
        108: "one hundred and eight",
        109: "one hundred and nine",
        110: "one hundred and ten",
        111: "one hundred and eleven",
        112: "one hundred and twelve",
        113: "one hundred and thirteen",
        114: "one hundred and fourteen",
        115: "one hundred and fifteen",
        116: "one hundred and sixteen",
        117: "one hundred and seventeen",
        118: "one hundred and eighteen",
    }
    roadmap = " ".join(ROADMAP.read_text(encoding="utf-8").split())
    assert f"audits {words[len(records)]} published claims" in roadmap
    for verdict, count in counts.items():
        assert f"{words[count]} `{verdict}`" in roadmap, (
            f"roadmap does not report {count} {verdict}"
        )


@pytest.mark.skipif(not ARTIFACT.exists(), reason="external claims not audited yet")
def test_the_capstone_piece_table_matches_the_artifact():
    """The cross-outlet table in the capstone is pinned to the artifact.

    `docs/claim_audits.md` ends with a per-piece tally - one row per audited
    article, with its record count and verdict mix. The prose around it
    interprets the pattern; the tallies themselves are data, so they are
    checked against `external_claims.json` the same way the roadmap counts
    are: a record that changes verdict, a piece that gains one, or a row
    edited by hand must all show up here as a multiset mismatch.
    """
    from collections import Counter, defaultdict

    records = json.loads(ARTIFACT.read_text(encoding="utf-8"))["records"]
    by_piece: dict[str, Counter] = defaultdict(Counter)
    for record in records:
        by_piece[record["url"]][record["verdict"]] += 1
    artifact_rows = Counter(
        (sum(counts.values()), tuple(sorted(counts.items()))) for counts in by_piece.values()
    )

    text = DOC.read_text(encoding="utf-8")
    section = text[text.index("## What eleven passes establish") : text.index("## Limits")]
    doc_rows = Counter()
    for line in section.splitlines():
        if not line.startswith("| ") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 3 or not cells[1].isdigit():
            continue
        counts: Counter = Counter()
        for verdict, mult in re.findall(r"`(\w+)`(?: ×(\d+))?", cells[2]):
            counts[verdict] = int(mult) if mult else 1
        doc_rows[(int(cells[1]), tuple(sorted(counts.items())))] += 1

    assert doc_rows == artifact_rows, (
        "the capstone's per-piece table and the artifact disagree:\n"
        f"doc only: {doc_rows - artifact_rows}\n"
        f"artifact only: {artifact_rows - doc_rows}"
    )


@pytest.mark.skipif(not ARTIFACT.exists(), reason="external claims not audited yet")
def test_the_table_reports_each_verdict_and_fraction_as_often_as_it_occurs():
    """The doc's per-row verdicts are pinned by multiplicity, not by row order.

    `docs/claim_audits.md` lists every audited claim with its verdict and the
    fraction of components that reproduced. The counts in prose are derived from
    the artifact; the rows were not, so a record that gains a check would leave
    the table quoting `(2/2)` for a claim that now scores 3/3 — the same drift the
    counting test was written for, one level down. Only table lines are read, so
    a fraction quoted in prose cannot satisfy the check by accident.
    """
    records = json.loads(ARTIFACT.read_text(encoding="utf-8"))["records"]
    expected: dict[str, int] = {}
    for record in records:
        # An UNVERIFIABLE claim has no fraction to report: the table names the
        # missing input instead, which is the point of that verdict.
        if record["verdict"] == "UNVERIFIABLE":
            continue
        expected[record["checks_passed"]] = expected.get(record["checks_passed"], 0) + 1

    rows = [
        line
        for line in DOC.read_text(encoding="utf-8").splitlines()
        if line.startswith("| ") and "`" in line
    ]
    for fraction, count in expected.items():
        in_table = [row for row in rows if f"({fraction})" in row]
        assert len(in_table) == count, (
            f"the table quotes ({fraction}) {len(in_table)} times, the artifact has {count}"
        )
