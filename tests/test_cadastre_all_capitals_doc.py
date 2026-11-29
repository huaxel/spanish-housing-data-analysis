"""Pin what the cadastral-capitals note claims about its own layer.

`docs/explorations/cadastre_all_capitals.md` is one of the three docs
`scripts/audit_doc_numbers.py` deliberately leaves outside `make audit-docs`,
because the layer was a pilot and pinning it would have encoded numbers the
first full fetch could replace. The numbers it *does* claim are narrow and
checkable from the artifact, though — four capitals, one total, one coverage
range — so they are pinned here against the artifact rather than against a
reviewer's attention.

The doc rounds dwelling counts to thousands ("Sevilla 327k"), so the pins round
the same way; the exact figures stay in the artifact, and the point of the check
is that the two readings cannot drift apart.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_doc_numbers as audit  # noqa: E402

NOTE = ROOT / "docs/explorations/cadastre_all_capitals.md"
ARTIFACT = ROOT / "artifacts/cadastre_all_capitals.json"

# Every check here resolves a figure from the artifact, and artifacts/ is
# git-ignored: on a fresh checkout the contract is unverified, not satisfied,
# so these skip rather than fail.
pytestmark = pytest.mark.skipif(not ARTIFACT.exists(), reason="artifact not built (make analysis)")

# The four feeds the offline smoke test pins, by INE municipality.
PILOT = {
    "41091": "Sevilla",
    "29067": "Málaga",
    "14021": "Córdoba",
    "18087": "Granada",
}


def _doc_numbers() -> list[float]:
    return [value for value, _slack, _group in audit.doc_numbers(NOTE.read_text(encoding="utf-8"))]


def _capitals() -> dict[str, dict]:
    data = json.loads(ARTIFACT.read_text())
    return {
        cap["ine_municipality"]: cap for cap in data["capitals"] if cap["ine_municipality"] in PILOT
    }


def test_the_note_quotes_the_totals_its_artifact_produces():
    numbers = _doc_numbers()
    capitals = _capitals()
    assert set(capitals) == set(PILOT), "the artifact lost one of the four pilot capitals"

    total = sum(cap["records"] for cap in capitals.values())
    assert any(abs(n - total) <= 0.5 for n in numbers), f"the note no longer quotes {total} records"

    # Dwelling counts, rounded to thousands exactly as the prose rounds them.
    for ine, name in PILOT.items():
        thousands = round(capitals[ine]["dwelling_properties"] / 1000)
        assert any(abs(n - thousands * 1000) <= 0.5 for n in numbers), (
            f"the note no longer quotes {name}'s {thousands}k dwellings"
        )


def test_the_note_quotes_the_coverage_range_its_artifact_produces():
    numbers = _doc_numbers()
    coverage = [cap["year_start_coverage_pct"] for cap in _capitals().values()]
    for endpoint in (min(coverage), max(coverage)):
        assert any(abs(n - endpoint) <= 0.05 for n in numbers), (
            f"the coverage range in the note no longer contains {endpoint}%"
        )


def test_the_pins_are_not_vacuous():
    """The note carries 16 distinct values, so presence alone proves nothing."""
    numbers = _doc_numbers()
    assert len(set(numbers)) >= 10
    assert not any(abs(n - 42.4242) <= 0.005 for n in numbers)
