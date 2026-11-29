"""Pin the Catalan methods note's design table to its artifact, row by row.

`docs/explorations/catalonia_rent_control.md` is the methods note behind
`/politica/`, and it is declared ANY in the doc-number audit because it quotes
widely. That waiver is honest — it matches many claim groups — but it means
nothing ties this table to `artifacts/catalonia_rent_control.json`. Re-running the
four designs could move every cell while the note kept passing, which is the same
gap the design note and the policy page each had closed.

So this reads the table the way the audit reads prose (its own extractor, so
Spanish decimal commas and unicode minus signs behave identically) and compares
every cell with the artifact: the effect and its wild p for three outcomes across
four designs, the two placebo t's, and the active-market counts the sample
sentence quotes. Cells the note emphasises in bold are parsed the same way as the
rest — emphasis is presentation, not evidence.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_doc_numbers as audit  # noqa: E402

NOTE = ROOT / "docs/explorations/catalonia_rent_control.md"
ARTIFACT = ROOT / "artifacts/catalonia_rent_control.json"

# Every check here resolves a figure from the artifact, and artifacts/ is
# git-ignored: on a fresh checkout the contract is unverified, not satisfied,
# so these skip rather than fail.
pytestmark = pytest.mark.skipif(not ARTIFACT.exists(), reason="artifact not built (make analysis)")

DESIGNS = {
    "A": "A_w1_vs_w2",
    "B": "B_w1_vs_never",
    "C": "C_w2_vs_never",
    "D": "D_within_comarca",
}

# Column index in the table -> (outcome_id, unit matched loosely).
COLUMNS = {2: "log_rent", 3: "log_contracts", 4: "temporada_share"}

NUMBER = re.compile(r"[−+-]?\d+(?:[.,]\d+)?")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table_rows() -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for line in NOTE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| **"):
            continue
        cells = _cells(line)
        label = cells[0].strip("*").split(":")[0].strip()
        rows[label] = cells
    return rows


def _first_number(text: str) -> float:
    cleaned = text.replace("**", "").replace("\u2212", "-")
    match = NUMBER.search(cleaned)
    assert match, f"no number in {text!r}"
    return float(match.group(0).replace(",", "."))


def _wild_p(cell: str) -> float:
    match = re.search(r"wild_p=([\d.]+)", cell)
    assert match, f"no wild p in {cell!r}"
    return float(match.group(1))


def _summary() -> dict[tuple[str, str], dict]:
    data = json.loads(ARTIFACT.read_text())
    return {(row["design_id"], row["outcome_id"]): row for row in data["did_summary"]}


def test_the_design_table_matches_the_artifact_cell_by_cell():
    summary = _summary()
    rows = _table_rows()
    assert set(rows) == set(DESIGNS), f"the table no longer holds A-D: {sorted(rows)}"

    for letter, design_id in DESIGNS.items():
        cells = rows[letter]
        for index, outcome in COLUMNS.items():
            source = summary[(design_id, outcome)]
            cell = cells[index]
            effect, p = _first_number(cell), _wild_p(cell)
            assert effect == round(source["effect_display"], 2), (
                f"design {letter} {outcome}: table says {effect}, "
                f"artifact {source['effect_display']}"
            )
            assert p == round(source["wild_p"], 3), (
                f"design {letter} {outcome}: table says wild_p={p}, artifact {source['wild_p']}"
            )
        # The placebo column carries rent and contracts t, in that order.
        placebo_cells = cells[5].split("/")
        assert len(placebo_cells) == 2, f"design {letter}: placebo column {cells[5]!r}"
        for cell, outcome in zip(placebo_cells, ("log_rent", "log_contracts"), strict=True):
            want = summary[(design_id, outcome)]["placebo_t"]
            assert _first_number(cell) == round(want, 2), (
                f"design {letter} {outcome}: placebo t {cell.strip()} vs artifact {want}"
            )


def test_the_sample_sentence_matches_the_artifact_counts():
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    data = json.loads(ARTIFACT.read_text())
    meta = data["meta"]
    counts = meta["active_munis_by_wave"]
    assert f"{counts['1']} Wave 1" in text, f"the note lost Wave 1's {counts['1']} active markets"
    assert f"{counts['2']} Wave 2" in text
    assert f"{counts['0']} never-treated" in text
    # The note never prints the total, so the check is that the three shares it
    # does print are the artifact's and that they account for all of it.
    assert sum(int(v) for v in counts.values()) == meta["active_munis_total"]
    # The bootstrap the p-values come from, and its seed, are claims too.
    assert f"{meta['wild_reps']}-replicate" in text
    assert f"seed={meta['seed']}" in text


def test_the_note_still_carries_its_own_caveats():
    """The table is the note's strongest surface; the limits must survive it."""
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    assert "No independent external review yet" in text
    assert "should be treated as an auditable quasi-experimental working paper" in text


def test_the_pins_are_not_vacuous():
    summary = _summary()
    effects = {round(row["effect_display"], 2) for row in summary.values()}
    assert len(effects) >= 8, "the artifact's effects collapsed to a handful of values"
    numbers = [
        value for value, _slack, _group in audit.doc_numbers(NOTE.read_text(encoding="utf-8"))
    ]
    assert len(set(numbers)) > 20
    assert not any(abs(n - 42.4242) <= 0.005 for n in numbers)
