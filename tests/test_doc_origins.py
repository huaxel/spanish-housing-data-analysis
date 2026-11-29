"""The origin table must stay honest about what it checks and what it waives.

`ORIGINS` is what makes the doc-number audit attributional: a figure must match
a claim from a group the doc declares, not merely any claim in the ledger
(54.5% of the 3-decimal range in [-1, 1] matches *some* claim). The table is
generated from the corpus, so these assertions keep it from drifting away from
the thing it describes:

- a newly covered doc must declare its groups instead of inheriting a pass;
- a group name must exist, so a typo cannot quietly widen a doc's permission;
- a doc may only be waived when it quotes widely, which is the condition that
  makes an origin list stop discriminating.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_doc_numbers as audit  # noqa: E402


def test_every_covered_doc_declares_its_groups():
    missing = sorted(set(audit.COVERED_DOCS) - set(audit.ORIGINS))
    assert not missing, f"covered docs with no ORIGINS entry: {missing}"


def test_no_group_name_is_a_typo():
    known = {group for _, _, group in audit.claim_groups()}
    declared = {group for groups in audit.ORIGINS.values() for group in groups}
    unknown = sorted(declared - known - {audit.ANY})
    assert not unknown, f"ORIGINS names groups that no claim carries: {unknown}"


def test_a_doc_is_only_waived_when_it_quotes_widely():
    groups = audit.claim_groups()
    claims = audit.claim_expectations()
    for rel in audit.COVERED_DOCS:
        text = (audit.ROOT / rel).read_text(encoding="utf-8")
        if rel in audit.SPANISH_THOUSANDS:
            text = audit.join_spanish_thousands(text)
        allowed = [v for v, _ in audit.ALLOW.get(rel, [])]
        quoted = set()
        for value, slack, _ in audit.doc_numbers(text):
            if value == int(value) and 1990 <= value <= 2100:
                continue
            if any(abs(value - v) <= 1e-9 for v in allowed):
                continue
            if not any(abs(value - e) <= t + slack for e, t in claims):
                continue
            quoted |= {g for e, t, g in groups if abs(value - e) <= t + slack}
        declared = audit.ORIGINS[rel]
        if audit.ANY in declared:
            assert len(quoted) > audit.ORIGIN_LIMIT, (
                f"{rel} is declared ANY but quotes only {len(quoted)} groups; "
                "give it an explicit origin list"
            )
        else:
            assert set(declared) >= quoted, (
                f"{rel} quotes groups it does not declare: {sorted(quoted - set(declared))}"
            )
