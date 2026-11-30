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
import subprocess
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

SUMMARY = ROOT / "data" / "external_claims_summary.json"
MARTS = ROOT / "data" / "processed" / "marts.duckdb"


def _facts() -> dict:
    """The audit's published tallies, from the artifact or the committed summary.

    `artifacts/external_claims.json` is git-ignored, so the tests that hold the
    docs to the audit used to skip on a clean checkout — which is to say the
    documented guarantees were checked only on machines that had already built
    the pipeline. `data/external_claims_summary.json` is the same tallies plus
    the record index, deterministic and committed; the artifact is preferred
    when it is there, because it carries the per-check detail the summary
    deliberately does not.
    """
    from collections import Counter

    if ARTIFACT.exists():
        payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        by_piece: dict[str, Counter] = {}
        for record in payload["records"]:
            counts = by_piece.setdefault(record["url"], Counter())
            counts[record["verdict"]] += 1
        return {
            "from_artifact": True,
            "n_claims": len(payload["records"]),
            "verdicts": dict(Counter(r["verdict"] for r in payload["records"])),
            "pieces": Counter(
                (sum(counts.values()), tuple(sorted(counts.items())))
                for counts in by_piece.values()
            ),
            "fractions": Counter(
                r["checks_passed"] for r in payload["records"] if r["verdict"] != "UNVERIFIABLE"
            ),
            "coverage": {key: len(entry["claims"]) for key, entry in payload["coverage"].items()},
            "ledger": {
                entry["label"]: len(entry["claims"]) for entry in payload["missing_inputs"].values()
            },
            "ledger_sources": {
                entry["label"]: (entry["publisher"], entry["where"])
                for entry in payload["missing_inputs"].values()
            },
            "ledger_ids": {
                entry["label"]: sorted(entry["claims"])
                for entry in payload["missing_inputs"].values()
            },
            "accessed": dict(Counter(r["accessed"] for r in payload["records"])),
        }

    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    return {
        "from_artifact": False,
        "n_claims": summary["n_claims"],
        "verdicts": summary["verdicts"],
        "pieces": Counter(
            (count, tuple(sorted((verdict, times) for verdict, times in mix)))
            for count, mix in summary["pieces"]
        ),
        "fractions": Counter({name: times for name, times in summary["fractions"]}),
        "coverage": dict(summary["coverage"]),
        "ledger": {row[0]: len(row[3]) for row in summary["missing_inputs"]},
        "ledger_sources": {row[0]: (row[1], row[2]) for row in summary["missing_inputs"]},
        "ledger_ids": {row[0]: list(row[3]) for row in summary["missing_inputs"]},
        "accessed": dict(summary["accessed"]),
    }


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


@pytest.mark.skipif(not ARTIFACT.exists(), reason="no artifact to regenerate from")
def test_the_committed_summary_is_what_the_audit_writes(tmp_path, monkeypatch):
    """A stale summary would make every clean-checkout guarantee a lie.

    The committed file is the audit's own output over the artifact, so it is
    regenerated here rather than compared field by field: the point is that
    one run produces it, and a run that changes a verdict without refreshing
    it fails this test on the machine that has the marts.
    """
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    monkeypatch.setattr(audit, "SUMMARY", tmp_path / "summary.json")
    audit._write_summary(payload["records"], payload["missing_inputs"], payload["coverage"])
    regenerated = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    committed = json.loads(SUMMARY.read_text(encoding="utf-8"))
    assert regenerated == committed, (
        "data/external_claims_summary.json is stale: run `make audit` and commit it"
    )


def _pass_numbers(text: str) -> list[int]:
    """The ordinal of each pass section, in file order, as integers."""
    words = {
        "first": 1,
        "second": 2,
        "third": 3,
        "fourth": 4,
        "fifth": 5,
        "sixth": 6,
        "seventh": 7,
        "eighth": 8,
        "ninth": 9,
        "tenth": 10,
        "eleventh": 11,
        "twelfth": 12,
        "thirteenth": 13,
        "fourteenth": 14,
        "fifteenth": 15,
        "sixteenth": 16,
        "seventeenth": 17,
        "eighteenth": 18,
        "nineteenth": 19,
        "twentieth": 20,
        "thirtieth": 30,
        "fortieth": 40,
        "fiftieth": 50,
    }
    tens = {
        "twenty": 20,
        "thirty": 30,
        "forty": 40,
        "fifty": 50,
        "sixty": 60,
        "seventy": 70,
        "eighty": 80,
        "ninety": 90,
    }
    # The compound's tail is ordinal: "twenty-first", not "twenty-one".
    units = {
        "first": 1,
        "second": 2,
        "third": 3,
        "fourth": 4,
        "fifth": 5,
        "sixth": 6,
        "seventh": 7,
        "eighth": 8,
        "ninth": 9,
    }

    def ordinal(token: str) -> int | None:
        token = token.lower()
        if token in words:
            return words[token]
        if "-" in token:
            head, _, tail = token.partition("-")
            if head in tens and tail in units:
                return tens[head] + units[tail]
        return None

    numbers = []
    for line in text.splitlines():
        if line.startswith("## First pass"):
            numbers.append(1)
            continue
        if not line.startswith("### The "):
            continue
        match = re.match(r"### The ([\w-]+) pass", line)
        if not match:
            continue
        number = ordinal(match.group(1))
        assert number is not None, f"unreadable pass ordinal: {line!r}"
        numbers.append(number)
    return numbers


def test_the_pass_sections_are_numbered_without_gaps_or_repeats():
    """The doc's own structure is a fact about the file, so it is checked.

    Thirty-one passes accumulate across a month, and the cheap failure is a
    section inserted out of order, written twice, or numbered from the wrong
    place. The capstone heading used to carry the count ("What eleven passes
    establish") and kept saying eleven for twenty passes; the number now lives
    in the headings, where a test can read it.
    """
    numbers = _pass_numbers(DOC.read_text(encoding="utf-8"))
    assert numbers, "no pass sections found"
    assert numbers == list(range(1, len(numbers) + 1)), (
        f"pass sections are not 1..{len(numbers)} in file order: {numbers}"
    )


def test_the_capstone_heading_does_not_name_a_count():
    """A count in a title drifts silently; the sections carry the count instead."""
    text = DOC.read_text(encoding="utf-8")
    assert "## What the passes establish" in text
    assert not re.search(r"^## What (?!the )\w+ passes establish", text, re.MULTILINE)
    roadmap = ROADMAP.read_text(encoding="utf-8")
    assert '"What the passes establish"' in roadmap, "the roadmap points at a stale heading name"


def test_every_record_carries_the_day_its_quote_was_taken():
    """The Limits section promises a per-record access date, so it must exist.

    Before this field the audit had one global constant for the whole pass and
    the document still said "each record carries its access date" — a promise
    the code did not keep. A quote taken on a different day, or re-read a year
    later, is exactly what a reader needs to judge whether a verdict still
    applies.
    """
    for record in audit.RECORDS:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", record.accessed), (
            f"{record.id}: access date {record.accessed!r} is not an ISO day"
        )


def test_the_summary_counts_every_record_by_access_date():
    """The dates are data, so the committed summary counts them like a verdict."""
    facts = _facts()
    assert sum(facts["accessed"].values()) == facts["n_claims"]


def test_the_coverage_report_names_the_claims_resting_on_each_series():
    report = _facts()["coverage"]
    assert set(report) == set(audit.SOURCES)
    for key, count in report.items():
        assert count, f"{key} is declared but no audited claim rests on it"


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


def test_the_refusal_ledger_table_matches_the_audit():
    """The doc's ledger table is pinned to the counts the audit derives."""
    facts = _facts()
    expected = facts["ledger"]
    assert sum(expected.values()) == facts["verdicts"].get("UNVERIFIABLE", 0)
    assert len(expected) == len(audit.MISSING)

    text = DOC.read_text(encoding="utf-8")
    start = text.index("**The missing inputs, as named by the records that needed them**")
    block = text[start:]
    block = block[: block.index("Each is publishable")]
    doc_counts: dict[str, int] = {}
    for line in block.splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 3 or not cells[2].split(":")[0].isdigit():
            continue
        doc_counts[cells[0]] = int(cells[2].split(":")[0])
        assert facts["ledger_sources"][cells[0]][0] == cells[1], (
            f"{cells[0]}: the document names a different publisher than the summary"
        )
        named = re.findall(r"`([^`]+)`", cells[2])
        assert named == facts["ledger_ids"][cells[0]], (
            f"{cells[0]}: the document names different claims than the ledger"
        )
    assert doc_counts == expected


def test_the_docs_report_the_verdict_mix_they_actually_produce():
    """Prose counts drift; the artifact does not.

    `docs/roadmap.md` summarised the audit as "seven published claims — four
    SUPPORTED, one PARTIAL, two UNVERIFIABLE" two records after that stopped
    being true. The counts are now derived from the artifact rather than trusted.
    """
    facts = _facts()
    counts = facts["verdicts"]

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
    # The corpus grows; spelling out to two hundred keeps the check from having
    # to be edited every time a pass adds a claim.
    for number in range(119, 200):
        words[number] = f"one hundred and {words[number - 100]}"
    roadmap = " ".join(ROADMAP.read_text(encoding="utf-8").split())
    assert f"audits {words[facts['n_claims']]} published claims" in roadmap
    for verdict, count in counts.items():
        assert f"{words[count]} `{verdict}`" in roadmap, (
            f"roadmap does not report {count} {verdict}"
        )


def test_the_capstone_piece_table_matches_the_audit():
    """The cross-outlet table in the capstone is pinned to the artifact.

    `docs/claim_audits.md` ends with a per-piece tally - one row per audited
    article, with its record count and verdict mix. The prose around it
    interprets the pattern; the tallies themselves are data, so they are
    checked against `external_claims.json` the same way the roadmap counts
    are: a record that changes verdict, a piece that gains one, or a row
    edited by hand must all show up here as a multiset mismatch.
    """
    from collections import Counter

    artifact_rows = _facts()["pieces"]

    text = DOC.read_text(encoding="utf-8")
    section = text[text.index("## What the passes establish") : text.index("## Limits")]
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


def test_the_table_reports_each_verdict_and_fraction_as_often_as_it_occurs():
    """The doc's per-row verdicts are pinned by multiplicity, not by row order.

    `docs/claim_audits.md` lists every audited claim with its verdict and the
    fraction of components that reproduced. The counts in prose are derived from
    the artifact; the rows were not, so a record that gains a check would leave
    the table quoting `(2/2)` for a claim that now scores 3/3 — the same drift the
    counting test was written for, one level down. Only table lines are read, so
    a fraction quoted in prose cannot satisfy the check by accident.
    """
    # An UNVERIFIABLE claim has no fraction to report: the table names the
    # missing input instead, which is the point of that verdict.
    expected = _facts()["fractions"]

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


def _flat(text: str) -> str:
    """A sentence reduced to what it says, not how the outlet set it.

    Reprints differ in whitespace, quotation marks and closing punctuation;
    those are typography, not a second claim.
    """
    text = text.lower().replace("\u00a0", " ")
    text = re.sub(r"[«»\"'`´‘’“”]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text.rstrip(" .,;:…!?")


def test_no_two_records_print_the_same_quote():
    """«One claim keeps one record however many outlets print it.»

    The rule is in the document, so it is checked here: a second outlet's
    identical print earns a note in the first record's caveats, not a row of
    its own. Two rows for one sentence double its weight in every tally.
    """
    seen: dict[str, str] = {}
    dupes = []
    for record in audit.RECORDS:
        flat = _flat(record.quote)
        if flat in seen:
            dupes.append((seen[flat], record.id))
        seen[flat] = record.id
    assert not dupes, f"records quoting the same sentence: {dupes}"


def test_no_two_records_assert_the_same_proposition():
    """Same sentence is not the only way to duplicate a claim.

    A record whose `proposition` restates another's is the same claim in
    different words, and would be counted twice by every table in the docs.
    """
    seen: dict[str, str] = {}
    dupes = []
    for record in audit.RECORDS:
        flat = _flat(record.proposition)
        if flat in seen:
            dupes.append((seen[flat], record.id))
        seen[flat] = record.id
    assert not dupes, f"records asserting the same proposition: {dupes}"


def test_record_ids_are_unique():
    """Ids are the audit's keys: the docs, the artifact and the ledger use them."""
    ids = [record.id for record in audit.RECORDS]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    assert not dupes, f"duplicate record ids: {dupes}"


def test_the_ledger_prints_every_gap_and_its_claims(capsys):
    """`--ledger` is the refusal agenda: what cannot be decided, and who needs it.

    It is built from the records, not from prose, so a claim added to a pass
    and left undecided shows up here without anyone editing a list.
    """
    results = [
        {"id": r.id, "missing": r.missing, "verdict": "UNVERIFIABLE" if r.missing else "SUPPORTED"}
        for r in audit.RECORDS
    ]
    report = audit.ledger(results)
    audit._print_ledger(report)
    printed = capsys.readouterr().out

    assert set(report) == set(audit.MISSING), "the ledger must carry every declared gap"
    total = sum(len(entry["claims"]) for entry in report.values())
    assert f"refusal ledger ({total} claims over {len(report)} missing inputs):" in printed
    assert total == sum(1 for r in audit.RECORDS if r.missing)
    for key, entry in report.items():
        assert key in printed, f"{key} absent from the printed ledger"
        for claim in entry["claims"]:
            assert claim in printed, f"{claim} absent from the printed ledger"

    # Sorted by pressure: the gap blocking the most claims comes first.
    rows = [line for line in printed.splitlines() if re.match(r"^ +\d+ +\w+:", line)]
    assert len(rows) == len(report)
    printed_counts = [int(row.split()[0]) for row in rows]
    assert printed_counts == sorted(printed_counts, reverse=True)


def test_the_doc_advertises_the_ledger_command():
    text = DOC.read_text(encoding="utf-8")
    assert "--ledger" in text, "the refusal agenda's command is undocumented"
    assert "--ledger" in (ROOT / "scripts" / "audit_external_claims.py").read_text(encoding="utf-8")


ROW = re.compile(r"^\| `([^`]+)` \| (.+) \| (\w+) \| (`[^`]+`|—) \|$")


def _index_rows(text: str) -> list[list[str]]:
    """The document's record index, as the summary stores it."""
    section = text.split("## The record index", 1)
    assert len(section) == 2, "docs/claim_audits.md has no record index"
    rows = []
    for line in section[1].splitlines():
        match = ROW.match(line)
        if match:
            claim, outlet, verdict, refused = match.groups()
            rows.append([claim, outlet, verdict, refused.strip("`") if refused != "—" else ""])
    return rows


def test_the_doc_publishes_the_record_index_the_summary_carries():
    """A verdict in the document must be joinable to its row on any checkout.

    The passes argue by outlet and figure, so the row behind a verdict used to
    live only in the git-ignored artifact. The index is generated from the
    committed summary and compared row by row here: a record added without
    regenerating it, a verdict that moved, or a refusal that changed key all
    fail rather than leaving the document pointing at a row that no longer
    says what the paragraph claims.
    """
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    documented = _index_rows(DOC.read_text(encoding="utf-8"))
    expected = sorted([i, s, v, m or ""] for i, s, v, m in summary["records"])
    assert documented == expected, (
        "the record index is stale: run `make audit` and paste its rows into docs/claim_audits.md"
    )
    assert len(documented) == summary["n_claims"]


def test_the_record_index_covers_every_verdict_in_the_summary():
    """The index is a partition of the verdicts, not a sample of them."""
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    counted: dict[str, int] = {}
    for _, _, verdict, _ in summary["records"]:
        counted[verdict] = counted.get(verdict, 0) + 1
    assert counted == summary["verdicts"]
    # And a refusal in the index names a key the ledger reports.
    labelled = {row[0] for row in summary["missing_inputs"]}
    assert len(labelled) == len(summary["missing_inputs"])


def _result(**overrides) -> dict:
    """A record as `evaluate` returns it, without needing the marts."""
    result = {
        "id": "synthetic",
        "accessed": "2026-11-29",
        "source": "Synthetic Weekly, 2026-11-01",
        "url": "https://example.invalid/piece",
        "quote": "el precio subió un 12,5%",
        "proposition": "El precio subió un 12,5% interanual.",
        "verdict": "SUPPORTED",
        "checks_passed": "1/1",
        "checks": [
            {
                "label": "subida interanual",
                "expected": 12.5,
                "tol": 0.1,
                "pinned": 12.51,
                "ok": True,
                "error": None,
            }
        ],
        "context_checks": [],
        "contrast_checks": [],
        "unverifiable_reason": None,
        "missing": None,
        "sources": ["ipc"],
        "caveats": [],
    }
    result.update(overrides)
    return result


def test_explain_shows_the_case_behind_one_verdict():
    """`--explain` answers for one record: what was claimed, against what, why.

    The run prints every claim in passing, which is unreadable for the one a
    reader came for; the fields a verdict depends on but the run leaves
    implicit — URL, access date, proposition, declared series — are the point.
    """
    text = audit.explain(_result(), audit.ledger([]))
    assert text.splitlines()[0] == "synthetic — SUPPORTED"
    assert "https://example.invalid/piece" in text
    assert "2026-11-29" in text
    assert "El precio subió un 12,5% interanual." in text
    assert "rests on: ipc" in text
    assert "checks (1/1 held)" in text
    assert "subida interanual: claimed 12.5 / pinned 12.51 (±0.1)" in text


def test_explain_names_the_input_a_refusal_waits_on():
    """A refusal's reason is prose; the key is what the ledger counts."""
    result = _result(
        verdict="UNVERIFIABLE",
        checks=[],
        checks_passed="0/0",
        missing="cgpj_dump",
        unverifiable_reason="the 2T2026 dump is not pinned",
        caveats=["the monthly print is consistent with it"],
    )
    report = audit.ledger([{"id": "synthetic", "missing": "cgpj_dump"}])
    text = audit.explain(result, report)
    assert "refused:  " + audit.MISSING["cgpj_dump"].label + " (key `cgpj_dump`)" in text
    assert "checks: none" in text
    assert "why refused: the 2T2026 dump is not pinned" in text
    assert "note: the monthly print is consistent with it" in text


def test_explain_keeps_the_contrasts_out_of_the_verdict():
    """Contrasts are printed beside the claim, and must say they decide nothing."""
    contrast = {
        "label": "nivel nominal",
        "expected": 894.46,
        "tol": 0.01,
        "pinned": 894.46,
        "ok": True,
        "error": None,
    }
    text = audit.explain(_result(contrast_checks=[contrast]), audit.ledger([]))
    assert "contrast (never part of the verdict):" in text
    assert "nivel nominal: pinned 894.46 (expected 894.46)" in text


def test_the_doc_advertises_the_explain_command():
    text = DOC.read_text(encoding="utf-8")
    assert "--explain" in text, "the single-claim query is undocumented"
    assert "--changes" in text, "the checkpoint comparison is undocumented"
    assert "--explain" in (ROOT / "scripts" / "audit_external_claims.py").read_text(
        encoding="utf-8"
    )


@pytest.mark.skipif(not MARTS.exists(), reason="no marts to audit against")
def test_explain_refuses_an_unknown_id_and_suggests_the_nearest():
    """A query that silently prints nothing reads as a claim with no case."""
    run = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "audit_external_claims.py"),
            "--explain",
            "no-such-claim",
        ],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 2
    assert "no record named 'no-such-claim'" in run.stderr
    assert "--ledger" in run.stderr, "a dead end needs a way to the list"
    typo = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "audit_external_claims.py"),
            "--explain",
            "publico-nivel-cat-877",
        ],
        capture_output=True,
        text=True,
    )
    assert typo.returncode == 2
    assert "nearest: publico-nivel-cat-877-81" in typo.stderr
    bare = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "audit_external_claims.py"), "--explain"],
        capture_output=True,
        text=True,
    )
    assert bare.returncode == 2
    assert "needs a record id" in bare.stderr

    # The whole point of the query: one claim, then stop.
    one = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "audit_external_claims.py"),
            "--explain",
            "cgpj-2025-per-day",
        ],
        capture_output=True,
        text=True,
    )
    assert one.returncode == 0
    headers = [
        line
        for line in one.stdout.splitlines()
        if re.match(r"^\S+ — (SUPPORTED|PARTIAL|REFUTED|UNVERIFIABLE)$", line)
    ]
    assert headers == ["cgpj-2025-per-day — SUPPORTED"]
    assert "claims audited:" not in one.stdout, "the query fell through to the full run"
    assert "rests on: desahucios" in one.stdout


def test_changes_names_the_claims_whose_verdict_moved():
    """The counts alone cannot say which paragraph a refreshed pin just broke.

    The committed summary is the checkpoint the document quotes, so a run that
    departs from it has to name the claims: moved, newly mined, or gone.
    """
    previous = [
        ["stable", "Outlet A", "SUPPORTED", ""],
        ["flipped", "Outlet B", "SUPPORTED", ""],
        ["retired", "Outlet C", "PARTIAL", ""],
    ]
    results = [
        {"id": "stable", "verdict": "SUPPORTED"},
        {"id": "flipped", "verdict": "REFUTED"},
        {"id": "fresh", "verdict": "UNVERIFIABLE"},
    ]
    assert audit.changes(results, previous) == [
        "  moved     flipped: SUPPORTED -> REFUTED",
        "  new       fresh: UNVERIFIABLE",
        "  dropped   retired: was PARTIAL",
    ]


def test_changes_is_silent_when_the_run_matches_the_checkpoint():
    """A clean run says nothing, so a noisy line always means a real movement."""
    previous = [["a", "Outlet", "SUPPORTED", ""], ["b", "Outlet", "REFUTED", ""]]
    results = [{"id": "a", "verdict": "SUPPORTED"}, {"id": "b", "verdict": "REFUTED"}]
    assert audit.changes(results, previous) == []


@pytest.mark.skipif(not MARTS.exists(), reason="no marts to audit against")
def test_the_changes_flag_reports_against_the_committed_summary(tmp_path, monkeypatch, capsys):
    """The flag is wired to the checkpoint, not to a second copy of the run."""
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    claim, _, verdict, _ = summary["records"][0]
    flipped = "REFUTED" if verdict != "REFUTED" else "SUPPORTED"
    summary["records"][0][2] = flipped
    checkpoint = tmp_path / "summary.json"
    checkpoint.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(audit, "SUMMARY", checkpoint)
    monkeypatch.setattr(sys, "argv", ["audit_external_claims.py", "--changes"])

    assert audit.main() == 0
    printed = capsys.readouterr().out
    assert "verdicts moved since the committed summary" in printed
    assert f"moved     {claim}: {flipped} -> {verdict}" in printed


def test_tolerance_margins_measure_both_sides_of_the_boundary():
    """A pass near its tolerance and a miss just past it are different news.

    The measurement is only useful if it separates "used most of the
    tolerance" from "printed a different number", so both sides are bucketed
    and exact-match checks are counted apart from them.
    """

    def check(expected, tol, pinned, ok):
        return {"expected": expected, "tol": tol, "pinned": pinned, "ok": ok}

    results = [
        {
            "verdict": "SUPPORTED",
            "checks": [
                check(100.0, 1.0, 100.95, True),  # 0,95 of its tolerance
                check(100.0, 10.0, 103.0, True),  # 0,3
                check(100.0, 0.0, 100.0, True),  # exact pass, no margin
                check(100.0, 1.0, 101.2, False),  # missed by 1,2x
                check(100.0, 0.5, 110.0, False),  # 20x
                check(100.0, 0.0, 99.0, False),  # exact-match miss
            ],
        },
        {"verdict": "UNVERIFIABLE", "checks": []},
    ]
    margins = audit.tolerance_margins(results)
    assert margins["passed"] == 3
    assert margins["exact"] == 1
    assert dict(margins["buckets"]) == {"[0.9,1]": 1, "[0.5,0.9)": 0, "[0.2,0.5)": 1, "<0.2": 0}
    assert margins["would_fail_at_half"] == 1
    assert margins["claims_would_drop_at_half"] == 1
    assert margins["failed_exact"] == 1
    assert dict(margins["misses"]) == {
        "(1,1.5]": 1,
        "(1.5,2]": 0,
        "(2,5]": 0,
        "(5,50]": 1,
        "(50,inf)": 0,
    }


def _tolerance_facts() -> dict:
    return json.loads(SUMMARY.read_text(encoding="utf-8"))["tolerance"]


def test_the_tolerance_table_matches_the_summary():
    """The section's table is a measurement of this corpus, so it is pinned."""
    facts = _tolerance_facts()
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## How much of the green rests on the tolerance", 1)
    assert len(section) == 2, "the tolerance section is gone"
    labels = {
        "[0.9,1]": "within 10% of failing",
        "[0.5,0.9)": "50–90% of the tolerance used",
        "[0.2,0.5)": "20–50% of the tolerance used",
        "<0.2": "under 20% of the tolerance used",
    }
    for key, count in facts["buckets"]:
        assert f"| {labels[key]} | {count} |" in section[1], f"{labels[key]} row is stale"


def test_the_tolerance_prose_quotes_the_numbers_it_measured():
    """The sentences around the table are numbers too, and they drift first."""
    facts = _tolerance_facts()
    with_tolerance = facts["passed"] - facts["exact"]
    failed = sum(count for _, count in facts["misses"]) + facts["failed_exact"]
    near = dict((key, count) for key, count in facts["misses"])
    # Prose wraps; the sentences do not.
    text = re.sub(r"\s+", " ", DOC.read_text(encoding="utf-8"))
    assert (
        f"Of the {facts['passed']} required checks that pass, {facts['exact']} are exact-match"
        in text
    )
    assert f"other {with_tolerance}, ordered by how close" in text
    assert f"{facts['would_fail_at_half']} of those {with_tolerance} would fail" in text
    assert f"{facts['claims_would_drop_at_half']} claims would" in text
    assert (
        f"of the {failed} required checks that fail, {facts['failed_exact']} are exact-match"
        in text
    )
    assert f"{near['(1,1.5]']} miss by less than 1,5×" in text
    assert f"{near['(1.5,2]']} more by less than 2×" in text


def test_the_doc_states_the_three_state_verdict_rule():
    """The rule that decides every verdict is one paragraph, and it must exist.

    Three states, one verdict: an unreadable required check undecides the
    claim rather than failing it, and a mismatch with an error is a regression
    in this repo rather than a finding about the source.
    """
    text = re.sub(r"\s+", " ", DOC.read_text(encoding="utf-8"))
    assert "one unreadable required check makes the claim `UNVERIFIABLE`" in text
    assert "a `False` *with* an error" in text


def test_explain_says_what_it_could_not_read():
    """An undecided claim must show whether the input is missing or the read failed.

    The two refusals are different facts about the world — one is a gap in the
    sources, the other a state of this repo — and the single-claim view is
    where a reader goes to tell them apart.
    """
    result = _result(
        verdict="UNVERIFIABLE",
        checks=[],
        unverifiable_reason=None,
        missing=None,
        unreadable_checks=[{"label": "nivel 4T2025", "error": "artifact unavailable: file absent"}],
    )
    text = audit.explain(result, audit.ledger([]))
    assert "could not read: nivel 4T2025: artifact unavailable: file absent" in text
    assert "refused:" not in text, "no missing input was named, so none should print"


def test_percentages_are_read_in_the_source_s_own_notation():
    """Spanish decimals, a unicode minus and percentage points all parse."""
    assert audit._percentages("un 2,57 % y un −4,4% y 1,5 pp") == [2.57, -4.4, 1.5]
    assert audit._percentages("el 1.140,89 € de 2025") == []
    assert audit._percentages("sin cifras aquí") == []


def _check(expected, tol=0.005):
    return {
        "label": "probe",
        "expected": expected,
        "tol": tol,
        "pinned": expected,
        "ok": True,
        "error": None,
    }


def test_a_percentage_no_check_decides_is_reported():
    """The gap between step two and step four is what this measures."""
    result = _result(
        proposition="Subió un 12,5% y un 3,4% más que el año anterior.",
        checks=[_check(12.5, 0.1)],
    )
    assert audit.unchecked_percentages(result) == [3.4]
    decided = _result(proposition="Subió un 12,5%.", checks=[_check(12.5, 0.1)])
    assert audit.unchecked_percentages(decided) == []


def test_a_fall_written_as_a_magnitude_matches_its_signed_check():
    """ "un 45,4% menos" is the figure the check stores as -45,4."""
    result = _result(
        proposition="4.005 lanzamientos, un 45,4% menos.", checks=[_check(-45.4, 0.15)]
    )
    assert audit.unchecked_percentages(result) == []


def test_prose_coverage_counts_records_and_values():
    results = [
        _result(id="a", proposition="un 1,5% y un 2,5%", checks=[_check(9.0)]),
        _result(id="b", proposition="un 3,5%", checks=[_check(3.5)]),
        _result(id="c", proposition="sin porcentajes", checks=[_check(1.0)]),
    ]
    coverage = audit.prose_coverage(results)
    assert coverage["records"] == 1
    assert coverage["values"] == 2
    assert coverage["unchecked"] == [["a", [1.5, 2.5]]]


def test_the_prose_coverage_doc_matches_the_summary():
    """The section states counts, and they are checked instead of narrated."""
    facts = json.loads(SUMMARY.read_text(encoding="utf-8"))["prose"]
    text = re.sub(r"\s+", " ", DOC.read_text(encoding="utf-8"))
    assert (
        f"The current count is {facts['values']} figures across {facts['records']} records." in text
    )
    # And the split that makes the finding: the rest live inside refusals.
    verdicts = {
        row[0]: row[2] for row in json.loads(SUMMARY.read_text(encoding="utf-8"))["records"]
    }
    refusals = sum(1 for rid, _ in facts["unchecked"] if verdicts[rid] == "UNVERIFIABLE")
    if refusals == facts["records"]:
        assert f"**all {facts['records']} are `UNVERIFIABLE`**" in text
    else:
        assert f"**{refusals} of the {facts['records']} are `UNVERIFIABLE`**" in text
    decided = sorted(rid for rid, _ in facts["unchecked"] if verdicts[rid] != "UNVERIFIABLE")
    assert decided == [], f"a decidable record still restates a figure no check decides: {decided}"
    # The three that used to be here are named in the section, one as a
    # declared threshold and one as a check that had been owed.
    for rid in ("elboletin-tasat-ratxa", "idealista-irav-ratxa", "gibobs-ejemplo-900-euros"):
        assert f"`{rid}`" in text, f"{rid} closed the residue but the section does not say how"


def test_explain_reports_the_percentages_no_check_decides():
    """A reader of a verdict should see where the verdict stops."""
    result = _result(proposition="un 12,5% y un 3,4%", checks=[_check(12.5, 0.1)])
    text = audit.explain(result, audit.ledger([]))
    assert "not decided by any check: 3.4 %" in text


def test_every_outlet_in_the_corpus_is_argued_in_the_prose():
    """A record nobody wrote about is a verdict with no argument behind it.

    The passes are where a claim is justified; the index is where it is named.
    Requiring the outlet label to appear keeps the two in step, so a piece can
    no longer be mined into the artifact and left out of the narrative.
    """
    text = DOC.read_text(encoding="utf-8")
    labels = {r.source.split(",")[0].strip() for r in audit.RECORDS}
    missing = sorted(label for label in labels if label not in text)
    assert not missing, f"outlets in the corpus that the document never mentions: {missing}"


def test_no_quote_is_accessed_before_its_piece_was_published():
    """An access date earlier than the piece is a typo that reads as a mistake.

    Dates are per record since the `accessed` field landed, and a quote taken
    before publication would make the traced claim impossible; where the source
    string carries a date, it is checked against the access date.
    """
    late = []
    for record in audit.RECORDS:
        for year, month, day in re.findall(r"(20\d\d)-(\d\d)-(\d\d)", record.source):
            published = f"{year}-{month}-{day}"
            if published > record.accessed:
                late.append((record.id, published, record.accessed))
    assert not late, f"quotes dated before their piece: {late}"


def test_a_reprint_is_named_with_its_outlet_and_date():
    """A witness without a date cannot be checked, so it is not a witness."""
    prose = re.sub(r"\s+", " ", DOC.read_text(encoding="utf-8"))
    assert "`reprints` is the field rather than a convention" in prose, (
        "the field is not documented where a record is written"
    )
    for record in audit.RECORDS:
        for witness in record.reprints:
            outlet, _, published = witness.partition(",")
            assert outlet.strip(), f"{record.id}: a reprint with no outlet"
            stamp = published.strip()
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp), (
                f"{record.id}: reprint {witness!r} carries no ISO date"
            )
            assert stamp <= record.accessed, (
                f"{record.id}: reprint {witness!r} postdates the quote it belongs to"
            )


def test_a_reprint_never_also_owns_a_record():
    """The rule with teeth: one claim, one record — so the witness cannot be a row.

    If the same outlet and day appear both as a reprint here and as a record's
    own source, the claim is counted twice and every table in the document
    weights it twice.
    """
    owned = [(r.id, r.source) for r in audit.RECORDS]
    for record in audit.RECORDS:
        for witness in record.reprints:
            outlet, _, published = witness.partition(",")
            outlet = outlet.strip()
            day = published.strip()
            clashes = [
                claim for claim, source in owned if source.startswith(outlet) and day in source
            ]
            assert not clashes, (
                f"{record.id} lists {witness!r} as a reprint, but {clashes} already own that piece"
            )
            assert not record.source.startswith(outlet), (
                f"{record.id}: a record cannot reprint its own piece"
            )


def test_explain_names_the_other_outlets():
    """A reader should see who else carried the sentence they are reading."""
    result = _result(reprints=["Europapress, 2026-11-13", "Información, 2026-11-13"])
    text = audit.explain(result, audit.ledger([]))
    assert "also printed: Europapress, 2026-11-13, Información, 2026-11-13" in text
    assert "also printed" not in audit.explain(_result(), audit.ledger([]))


def test_every_gap_says_who_publishes_it_and_where_it_lives():
    """An agenda a stranger cannot act on is a complaint.

    The ledger is the service's list of what it cannot decide. Each row names
    the input, so each row also has to name the publisher and where the thing
    would come from — otherwise the reader learns what is missing without
    learning who could close it.
    """
    for key, gap in audit.MISSING.items():
        assert gap.label.strip(), f"{key}: no label"
        assert len(gap.publisher.strip()) > 5, f"{key}: no publisher"
        assert len(gap.where.strip()) > 20, f"{key}: no indication of where it lives"
        assert not gap.publisher.lower().startswith("todo"), f"{key}: placeholder publisher"


def test_the_ledger_names_the_publisher_for_every_gap(capsys):
    """`--ledger` is the agenda; the publisher travels with the row."""
    audit._print_ledger(audit.ledger([]))
    printed = capsys.readouterr().out
    for key, gap in audit.MISSING.items():
        assert f"published by {gap.publisher} — {gap.where}" in printed, f"{key}: uncited"


def test_a_gap_names_the_claims_it_is_holding_up():
    """The agenda row has to lead somewhere, or it is a count with a story.

    A reader who picks a gap should see the publisher, where the thing lives,
    and the claims waiting on it — by id, so `--explain` can open any of them.
    """
    report = audit.ledger(
        [
            {"id": "one", "missing": "cgpj_dump"},
            {"id": "two", "missing": "cgpj_dump"},
        ]
    )
    results = [
        {"id": "one", "verdict": "UNVERIFIABLE", "source": "Outfit A, 2026-11-01"},
        {"id": "two", "verdict": "UNVERIFIABLE", "source": "Outfit B, 2026-11-02"},
    ]
    text = audit.gap_view("cgpj_dump", report["cgpj_dump"], results)
    assert text.splitlines()[0].startswith("cgpj_dump: the 2T2026 CGPJ dump")
    assert f"published by: {audit.MISSING['cgpj_dump'].publisher}" in text
    assert "waiting on it (2):" in text
    assert "    one — UNVERIFIABLE — Outfit A, 2026-11-01" in text
    assert text.index("one —") < text.index("two —"), "claims print sorted by id"


def test_a_gap_with_no_claims_says_so_rather_than_printing_zero():
    """An unmined gap is visible on purpose; it should read as an invitation."""
    text = audit.gap_view("cbre_btr", audit.ledger([])["cbre_btr"], [])
    assert "nothing yet — no claim mined rests on this gap" in text
    assert "waiting on it (0)" not in text


@pytest.mark.skipif(not MARTS.exists(), reason="no marts to audit against")
def test_the_gap_command_follows_the_ledger():
    """`--gap` is the ledger's second half: one row, and who is waiting."""
    run = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "audit_external_claims.py"),
            "--gap",
            "unsuppressed",
        ],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0
    assert run.stdout.startswith("unsuppressed: the Govern's unsuppressed aggregate")
    assert "published by: Generalitat de Catalunya" in run.stdout
    unknown = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "audit_external_claims.py"),
            "--gap",
            "no_such_gap",
        ],
        capture_output=True,
        text=True,
    )
    assert unknown.returncode == 2
    assert "no missing input named 'no_such_gap'" in unknown.stderr
    bare = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "audit_external_claims.py"), "--gap"],
        capture_output=True,
        text=True,
    )
    assert bare.returncode == 2
    assert "needs a missing input key" in bare.stderr


def test_access_is_a_declared_vocabulary():
    """The mode is a field with three values, not a sentence in a pass.

    "Care, not access, decides most verdicts" cannot be measured while the mode
    is prose: the field is what makes it countable.
    """
    for record in audit.RECORDS:
        assert record.access in ("", "direct", "indexed"), (
            f"{record.id}: access {record.access!r} is outside the vocabulary"
        )


def test_the_access_counts_are_pinned_and_the_section_states_them():
    """The summary counts the modes; the document quotes the counts."""
    facts = json.loads(SUMMARY.read_text(encoding="utf-8"))["access"]
    assert sum(facts.values()) == json.loads(SUMMARY.read_text(encoding="utf-8"))["n_claims"]
    prose = re.sub(r"\s+", " ", DOC.read_text(encoding="utf-8"))
    assert "Today the count is one `direct` and the rest unrecorded" in prose, (
        "the access count in the tolerance section is stale"
    )
    assert facts["direct"] >= 1, "the pass that introduced the field recorded none"
    assert "`access`" in prose, "the field is undocumented"


def test_an_unknown_access_mode_fails_the_run():
    """A fourth value would be a fourth story; the vocabulary refuses it."""
    record = audit.Record(
        id="synthetic",
        source="synthetic",
        url="https://example.invalid",
        quote="q",
        proposition="p",
        access="guessed",
    )
    with pytest.raises(SystemExit) as excinfo:
        audit.evaluate(record, con=None)
    assert "'direct', 'indexed'" in str(excinfo.value)


def test_a_direct_record_must_carry_the_page_characters():
    """`direct` means a page was read, and a page leaves characters behind.

    Without the printed string the assertion is indistinguishable from the
    pinned value retyped, and a check that copies the series it audits can
    never fail.
    """
    record = audit.Record(
        id="synthetic",
        source="synthetic",
        url="https://example.invalid",
        quote="q",
        proposition="p",
        access="direct",
        checks=(audit.Check("celda", "select 1", 1.0),),
    )
    with pytest.raises(SystemExit) as excinfo:
        audit.evaluate(record, con=None)
    assert "printed" in str(excinfo.value)


def test_printed_characters_and_the_assertion_must_agree():
    """A page saying 3,5 and a check asserting 3.4 is the failure worth having."""
    record = audit.Record(
        id="synthetic",
        source="synthetic",
        url="https://example.invalid",
        quote="q",
        proposition="p",
        access="direct",
        checks=(audit.Check("celda", "select 1", 3.4, 0.055, "3,5"),),
    )
    with pytest.raises(SystemExit) as excinfo:
        audit.evaluate(record, con=None)
    assert "the page and the assertion disagree" in str(excinfo.value)


@pytest.mark.parametrize(
    ("printed", "expected"),
    [("2,14", 2.14), ("2,40", 2.40), ("4,9", 4.9), ("1.234,5", 1234.5), ("7 %", 7.0)],
)
def test_printed_is_read_as_a_spanish_number(printed, expected):
    """Comma decimals, dot thousands and a stray per cent all survive the read."""
    check = audit.Check("celda", "select 1", expected, 0.0, printed)
    assert audit._printed_number(check, "synthetic") == pytest.approx(expected)


def test_every_printed_string_appears_in_the_transcript():
    """The transcript and the checks are two readings of one page.

    If a printed value is not in the proposition, one of the two was edited on
    its own — and the reader has no way to tell which.
    """
    record = next(r for r in audit.RECORDS if r.id == "alquigest-irav-tabla-2026")
    # Whole tokens, not substrings: "2,4" occurs inside "2,40", and a page that
    # printed 2,40 cannot be reported as having printed 2,4.
    tokens = set(re.findall(r"\d+,\d+", record.proposition))
    absent = [c.printed for c in record.checks if c.printed not in tokens]
    assert not absent, f"printed values the transcript does not contain: {absent}"
    assert len(record.checks) == 20
    assert all(c.printed for c in record.checks)


def test_no_record_asserts_a_value_its_own_page_contradicts():
    """The rule applies to the corpus, not only to the record that motivated it."""
    for record in audit.RECORDS:
        for check in record.checks:
            if check.printed:
                audit._printed_number(check, record.id)


def test_the_quote_reading_survives_spanish_numbers():
    """Thousands, commas, a per cent sign and a Unicode minus, read one way."""
    assert audit.quoted_values("24.540 lanzamientos, 18.317 por impago") == {24540.0, 18317.0}
    assert audit.quoted_values("74,6% del total") == {74.6}
    assert audit.quoted_values("descendió un 45,4%") == {45.4}
    assert audit.quoted_values("cayó \u22123,7 puntos") == {3.7}


def test_a_number_the_quote_prints_is_marked_quoted():
    """The flag is computed from the characters, not asserted by the record."""
    printed = audit.Record(
        id="synthetic",
        source="synthetic",
        url="https://example.invalid",
        quote="Se practicaron 24.540 lanzamientos, un 74,6% por impago.",
        proposition="p",
        checks=(
            audit.Check("impar", "select 1", 24540.0),
            audit.Check("combination", "select 1", 13.5),
        ),
    )
    rows = audit.evaluate(printed, con=None)["checks"]
    assert [row["quoted"] for row in rows] == [True, False]


def test_the_quoted_counts_are_pinned_and_recomputable():
    """The committed counts are a measurement of the records, not a tally typed in."""
    facts = json.loads(SUMMARY.read_text(encoding="utf-8"))["quoted"]
    fresh = sum(
        1
        for record in audit.RECORDS
        for check in record.checks
        if abs(check.expected) in audit.quoted_values(record.quote)
    )
    assert facts["in_quote"] == fresh
    assert facts["checks"] == sum(len(record.checks) for record in audit.RECORDS)
    assert facts["in_quote"] < facts["checks"], "every number in its own quote is not credible"
    assert len(facts["records_with_gaps"]) == len(set(facts["records_with_gaps"]))
    # An elided quote is named, not excused: each listed record really has one.
    quotes = {record.id: record.quote for record in audit.RECORDS}
    assert all("\u2026" in quotes[record_id] for record_id in facts["records_elided"])


def test_the_doc_states_the_quote_measure():
    prose = re.sub(r"\s+", " ", DOC.read_text(encoding="utf-8"))
    facts = json.loads(SUMMARY.read_text(encoding="utf-8"))["quoted"]
    counts = {
        "in_quote": facts["in_quote"],
        "checks": facts["checks"],
        "records_all_quoted": facts["records_all_quoted"],
        "records_elided": len(facts["records_elided"]),
        "records_with_gaps": len(facts["records_with_gaps"]),
        "records": 119,
    }
    words = {
        165: "one hundred and sixty-five",
        229: "two hundred and twenty-nine",
        93: "ninety-three",
        119: "hundred and nineteen",
        26: "twenty-six",
        19: "Nineteen",
    }
    assert counts["in_quote"] == 165 and counts["checks"] == 229
    for key, value in counts.items():
        assert words[value] in prose, f"the document does not state {key} ({value})"
    assert "How much of a verdict is on the page" in prose


def test_a_fall_the_quote_states_in_words_is_still_quoted():
    """«descendió un 45,4%» prints 45,4; the record asserts −45,4.

    The sign lives in the verb, not in the characters, so the comparison is on
    magnitudes. Without that, every fall the corpus audits would report as
    unquoted while the sentence sat in front of the reader.
    """
    record = audit.Record(
        id="synthetic",
        source="synthetic",
        url="https://example.invalid",
        quote="La cifra ha descendido un 45,4% respecto al año anterior.",
        proposition="p",
        checks=(audit.Check("variación %", "select 1", -45.4),),
    )
    assert audit.evaluate(record, con=None)["checks"][0]["quoted"] is True


def test_a_declared_input_must_be_in_the_restatement():
    """`inputs` cannot be a bin for figures the source never wrote.

    A threshold a record applies is still a number the sentence asserted; the
    declaration says what role it plays, not that it is exempt.
    """
    record = audit.Record(
        id="synthetic",
        source="synthetic",
        url="https://example.invalid",
        quote="q",
        proposition="Un 5% de subida.",
        inputs=(2.0,),
        checks=(audit.Check("subida %", "select 1", 5.0),),
    )
    with pytest.raises(SystemExit) as excinfo:
        audit.evaluate(record, con=None)
    assert "a declaration cannot excuse a figure nobody asserted" in str(excinfo.value)


def test_a_declared_input_leaves_the_coverage_measure():
    """What the record applies is subtracted; what it asserts stays counted."""
    result = _result(id="a", proposition="un 2% de tope y un 5% de subida", checks=[_check(9.0)])
    assert audit.unchecked_percentages(result) == [2.0, 5.0]
    result["inputs"] = [2.0]
    assert audit.unchecked_percentages(result) == [5.0]


def test_every_declared_input_is_declared_in_its_own_restatement():
    """The corpus rule behind the field, recomputed rather than trusted."""
    for record in audit.RECORDS:
        for value in record.inputs:
            assert any(
                abs(abs(value) - abs(restated)) <= 1e-9
                for restated in audit._percentages(record.proposition)
            ), f"{record.id}: input {value} is not in its restatement"
