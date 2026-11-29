"""Tests for Spain's Housing Claim Ledger builder and outputs."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def test_claim_ledger_artifact_integrity():
    path = ROOT / "artifacts/claim_ledger.json"
    if not path.is_file():
        return
    data = json.loads(path.read_text())
    claims = data["claims"]
    bridges = data["bridges"]
    assert len(claims) == 8
    assert len(bridges) >= 10
    claim_ids = {c["claim_id"] for c in claims}
    assert len(claim_ids) == 8
    for c in claims:
        assert c["public_claim"]
        assert c["verdict"]
        assert c["pinned_finding"]
        assert c["deep_dive_path"].startswith("/")
    exempt = data.get("bridge_exempt", {})
    assert set(exempt) <= claim_ids
    for claim_id, reason in exempt.items():
        assert reason and len(reason) > 20, f"exemption needs a reason: {claim_id}"
    bridged = {b["claim_id"] for b in bridges}
    assert bridged | set(exempt) == claim_ids, (
        f"claims with neither bridge nor exemption: {claim_ids - bridged - set(exempt)}"
    )
    for b in bridges:
        assert b["claim_id"] in claim_ids
        assert isinstance(b["value_num"], (int, float))
        assert b["unit"]
        assert b["why_it_differs"]


def test_the_rent_cap_claim_says_it_does_not_declare_the_causal_verb():
    """The public claim may not imply an attribution this project cannot price.

    The register result is `DIRECTIONAL_ONLY` under amendment A1: a design whose
    cohorts are also its clusters cannot price its own variance, so the sign and
    the magnitude stand and the causal verb does not. That belongs on the claim
    itself, not only in the design note - a reader who sees "-3,79% a -6,19%"
    on the public page is one step from reading it as "el tope provocó".
    """
    path = ROOT / "artifacts/claim_ledger.json"
    if not path.is_file():
        return
    claims = {c["claim_id"]: c for c in json.loads(path.read_text())["claims"]}
    caveat = claims["C6_catalonia_rent_cap"]["what_breaks_claim"]
    assert "DIRECTIONAL_ONLY" in caveat, "the claim no longer states its own verdict"
    assert "A1" in caveat, "the caveat must name the amendment that causes it"
    assert "provocó" in caveat, "the claim must name the verb it declines"


def test_the_rent_cap_claim_carries_four_readings_of_one_register():
    """The public claim reconciles the Catalan designs with the national one.

    C6 used to quote Designs A, B and D from `catalonia_rent_control` only. The
    same register is now read four more ways — group-time ATT, balanced panel,
    market-by-market matching, within-comarca FE — so a reader facing "-3.79%"
    and "-7.56%" can see which specification each belongs to and what it costs.
    Every row is re-derived from the artifact here, so a rebuilt zmrt run cannot
    leave the public ledger quoting the previous one.
    """
    ledger = ROOT / "artifacts/claim_ledger.json"
    artifact = ROOT / "artifacts/zmrt_national.json"
    if not ledger.is_file() or not artifact.is_file():
        return
    zmrt = json.loads(artifact.read_text())["register_quarterly"]
    rows = {
        b["definition"]: b
        for b in json.loads(ledger.read_text())["bridges"]
        if b["claim_id"] == "C6_catalonia_rent_cap"
    }
    expected = {
        "grupo-tiempo ATT(g,t)": zmrt["att_pct"],
        "muestra equilibrada": zmrt["balanced"]["att_pct"],
        "mercado a mercado": zmrt["sensitivity"]["full"]["matching_marketwise"]["0.2"]["pct"],
        "FE comarca": zmrt["twfe_comarca"]["pct"],
    }
    for needle, value in expected.items():
        hits = [b for definition, b in rows.items() if needle in definition]
        assert len(hits) == 1, f"{needle}: {len(hits)} bridge rows"
        assert hits[0]["value_num"] == value, f"{needle} is stale against the artifact"
        assert hits[0]["unit"] == "%"
    # The matching row has to say what matching cost, not just what it found.
    matched = next(b for d, b in rows.items() if "mercado a mercado" in d)
    dropped = zmrt["sensitivity"]["full"]["matching_marketwise"]["0.2"]["treated_dropped"]
    assert str(dropped) in matched["why_it_differs"]


NUMBERS_ES = {5: "cinco", 6: "seis", 7: "siete", 8: "ocho", 9: "nueve", 10: "diez"}


def test_the_public_page_states_the_number_of_claims_it_renders():
    """The page said "siete" while the ledger carried eight claims."""
    path = ROOT / "artifacts/claim_ledger.json"
    if not path.is_file():
        return
    claims = json.loads(path.read_text())["claims"]
    page = (ROOT / "evidence/pages/afirmaciones.md").read_text()
    word = NUMBERS_ES[len(claims)]
    assert f"las {word} afirmaciones" in page, (
        f"the ledger has {len(claims)} claims ({word}) but the page does not say so"
    )
    assert f"de {word} afirmaciones" in page, "the evidence panel definition is stale"
    rows = int(re.search(r"<DataTable[^>]*rows=(\d+)", page).group(1))
    assert rows >= len(claims), f"DataTable shows {rows} rows for {len(claims)} claims"
