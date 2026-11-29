"""The public claims page states a count the ledger decides.

`evidence/pages/afirmaciones.md` opens by telling the reader it contrasts "las
ocho afirmaciones más habituales" and then renders the live count from the
ledger beside it. Both of those are the same fact stated twice, and only one of
them is computed: if the ledger gains a claim, the prose keeps saying eight while
the number two lines below says nine, on the page whose entire purpose is that
figures can be checked.

So the spelled-out count is resolved from the ledger here. This is deliberately
narrow - it does not check the page's Spanish, its SQL or its verdict cells - and
says so: it guards the one place where the page describes itself in words.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

PAGE = ROOT / "evidence" / "pages" / "afirmaciones.md"
LEDGER = ROOT / "artifacts" / "claim_ledger.json"

WORDS = {
    1: "una",
    2: "dos",
    3: "tres",
    4: "cuatro",
    5: "cinco",
    6: "seis",
    7: "siete",
    8: "ocho",
    9: "nueve",
    10: "diez",
    11: "once",
    12: "doce",
    13: "trece",
    14: "catorce",
    15: "quince",
}

pytestmark = pytest.mark.skipif(
    not LEDGER.exists(), reason="claim ledger not built (make analysis)"
)


def test_the_page_spells_out_the_number_of_claims_the_ledger_holds():
    claims = json.loads(LEDGER.read_text(encoding="utf-8"))["claims"]
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    expected = WORDS.get(len(claims))
    assert expected, f"no spelled-out word for {len(claims)} claims: add it to WORDS"
    # The page states the count twice: in the opening sentence and in the panel
    # metadata that a reader sees before the table. Both are prose, so both are
    # checked - a guard that covered one would leave the other free to drift.
    patterns = (
        r"las (\w+) afirmaciones más habituales",
        r"Contrastación directa de (\w+) afirmaciones",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        assert match, f"the page no longer describes how many claims it lists: {pattern}"
        spelled = match.group(1)
        assert spelled == expected, (
            f"the page says '{spelled}' and the ledger holds {len(claims)} claims"
        )


def test_the_count_is_also_rendered_from_the_ledger():
    """The prose is a summary; the query is the fact. Both have to be there.

    A page that dropped the query and kept the sentence would be back to a
    hardcoded number with nothing to check it against - which is what the test
    above exists to prevent, and it could not do its job alone.
    """
    page = PAGE.read_text(encoding="utf-8")
    assert "claim_ledger.claims" in page
    assert "n_afirmaciones" in page
