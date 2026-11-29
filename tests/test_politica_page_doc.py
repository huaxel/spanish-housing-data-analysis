"""Pin the public policy page's headline figures to the artifact behind them.

`evidence/pages/politica.md` passes the origin-gate audit because the values it
quotes happen to match claims in the ledger — but nothing tied that page to
`artifacts/catalonia_rent_control.json`, the artifact that produces them. A
re-run of the Catalan designs could move every number in the "Lectura principal"
block while the page still passed, which is the drift the design note now has a
test against.

So this reads the page the way the doc-number audit does (same extractor, so
Spanish decimal commas and unicode minus signs are handled identically) and
requires each quoted range to be the ranges the artifact produces *over the
designs the page names*: all four designs for rents, the two cleanest for
contracts, and the Ola 1 designs for the seasonal share. Naming the set is the
whole point — "the cleanest designs" is a claim about which designs those are.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_doc_numbers as audit  # noqa: E402

PAGE = ROOT / "evidence/pages/politica.md"
ARTIFACT = ROOT / "artifacts/catalonia_rent_control.json"

# Every check here resolves a figure from the artifact, and artifacts/ is
# git-ignored: on a fresh checkout the contract is unverified, not satisfied,
# so these skip rather than fail.
pytestmark = pytest.mark.skipif(not ARTIFACT.exists(), reason="artifact not built (make analysis)")

# The page's three quoted ranges, and the designs each is taken over.
# - rents: "en los cuatro diseños cuasi-experimentales" — A, B, C and D.
# - contracts: "en los diseños más limpios" — the two with the tightest
#   comparison (Ola 1 vs Ola 2, and the within-comarca specification).
# - seasonal share: "en la Ola 1" — the three designs that compare wave 1 or the
#   staggered pair against untreated markets.
RANGES = {
    "rents": (("A_w1_vs_w2", "B_w1_vs_never", "C_w2_vs_never", "D_within_comarca"), "log_rent"),
    "contracts": (("A_w1_vs_w2", "D_within_comarca"), "log_contracts"),
    "temporada": (("A_w1_vs_w2", "B_w1_vs_never", "D_within_comarca"), "temporada_share"),
}


def _prose() -> str:
    """Page text with blockquote markers removed and whitespace collapsed.

    The headline block is a markdown blockquote, so a naive join leaves a ">"
    between the words of every wrapped line — which is exactly the kind of thing
    that makes a phrase check pass or fail for the wrong reason.
    """
    lines = (line.lstrip("> ").strip() for line in PAGE.read_text(encoding="utf-8").splitlines())
    return " ".join(line for line in lines if line)


def _numbers() -> list[float]:
    return [value for value, _slack, _group in audit.doc_numbers(PAGE.read_text(encoding="utf-8"))]


def _effects() -> dict[tuple[str, str], float]:
    data = json.loads(ARTIFACT.read_text())
    return {
        (row["design_id"], row["outcome_id"]): float(row["effect_display"])
        for row in data["did_summary"]
    }


def _quoted(value: float, numbers: list[float], dp: int = 1) -> bool:
    return any(abs(n - round(value, dp)) <= 0.05 + 1e-9 for n in numbers)


def test_the_page_quotes_the_ranges_its_artifact_produces():
    effects = _effects()
    numbers = _numbers()
    for label, (designs, outcome) in RANGES.items():
        values = [effects[(design, outcome)] for design in designs]
        missing = [v for v in (min(values), max(values)) if not _quoted(v, numbers)]
        assert not missing, (
            f"{label}: the page no longer quotes the endpoint(s) {missing} of "
            f"{min(values):+.2f} to {max(values):+.2f} over {designs}"
        )


def test_the_page_names_the_designs_its_ranges_are_taken_over():
    """A range over unnamed designs cannot be checked at all."""
    text = _prose()
    for phrase in (
        "los cuatro diseños cuasi-experimentales",
        "en los diseños más limpios",
        "en la Ola 1",
    ):
        assert phrase in text, f"the page stopped naming the set: {phrase!r}"


def test_the_page_still_declines_the_causal_verb():
    """The page may describe the comparison; it may not claim the attribution."""
    text = _prose()
    assert "Qué no se declara:** la atribución causal" in text
    assert "DIRECTIONAL_ONLY" in text
    assert "enmienda A1" in text


def test_the_pins_are_not_vacuous():
    numbers = _numbers()
    assert len(set(numbers)) > 20
    assert not any(abs(n - 42.4242) <= 0.005 for n in numbers)
    # Every endpoint must be distinguishable at the precision the page prints.
    effects = _effects()
    for designs, outcome in RANGES.values():
        values = [effects[(d, outcome)] for d in designs]
        assert round(max(values), 1) != round(min(values), 1) or len(values) == 1
