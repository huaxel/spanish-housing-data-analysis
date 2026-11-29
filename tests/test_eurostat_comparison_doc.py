"""Check the provisional Eurostat note against itself, since nothing else can.

`docs/explorations/eurostat_comparison.md` is the one layer doc with no
artifact behind it: `make fetch` cannot run in this environment, so the numbers
were read from the live API through a read-only connector and the fetch script
has never written `artifacts/eurostat_comparison.json` here. There is therefore
nothing to pin the prose *to*.

What can still be checked is arithmetic. Both tables publish an index or a
level and a percentage derived from it, so a sentence edited without its
neighbour, or a row copied from the wrong vintage, shows up as a percentage
that no longer follows from the numbers beside it. That is the failure this
file catches — not whether Eurostat's figures are right, which stays an
external question until someone runs the fetch.

Tolerances follow the printed precision rather than convenience: the HPI indices
are published to two decimals around 100, so a derived percentage is good to
about 0.01; the population levels are shown to two decimals of *millions*, which
leaves roughly 0.1 in a derived percentage.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTE = ROOT / "docs/explorations/eurostat_comparison.md"

NUMBER = re.compile(r"[−-]?\d+(?:[.,]\d+)?")


def _number(cell: str) -> float | None:
    match = NUMBER.search(cell.replace("\u2212", "-"))
    if not match:
        return None
    return float(match.group(0).replace(",", "."))


def _table(header_needle: str) -> list[list[str]]:
    """Cells of the markdown table whose header line contains `header_needle`."""
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.startswith("|") and header_needle in line:
            rows = []
            for row in lines[index + 2 :]:  # skip the header and its dashes
                if not row.startswith("|"):
                    break
                rows.append([cell.strip() for cell in row.strip().strip("|").split("|")])
            return rows
    raise AssertionError(f"no table with header containing {header_needle!r}")


def test_the_house_price_table_derives_its_own_percentages():
    rows = {row[0]: row for row in _table("bust 2010→trough")}
    assert set(rows) == {"Spain", "Portugal", "Ireland", "Greece"}

    for country, expected in (
        ("Spain", (-28.5, 80.6)),
        ("Portugal", (-13.3, 163.9)),
        ("Ireland", (-28.2, 97.2)),
    ):
        row = rows[country]
        base, trough, rebased, latest = (
            _number(row[1]),
            _number(row[2]),
            _number(row[3]),
            _number(row[4]),
        )
        bust, recovery = _number(row[5]), _number(row[6])
        assert rebased == 100, f"{country}: the 2015 rebasing year is not 100"
        # A published percentage is the derived value rounded to one decimal, so
        # the largest legitimate gap is half a unit in that place -- plus float
        # noise, which matters here: 263.85 / 100 - 1 lands exactly on 163.85.
        assert abs(100 * (trough / base - 1) - bust) <= 0.05 + 1e-9, (
            f"{country}: {bust}% does not follow from {base}→{trough}"
        )
        assert abs(100 * (latest / rebased - 1) - recovery) <= 0.05 + 1e-9, (
            f"{country}: {recovery}% does not follow from {rebased}→{latest}"
        )
        assert (bust, recovery) == expected, f"{country}: the published pair moved"

    # Greece has no HPI at all, and the row must keep saying so rather than
    # leaving a plausible number behind.
    assert "no HPI reported" in rows["Greece"][5]
    assert all(_number(rows["Greece"][i]) is None for i in (1, 2, 4))


def test_the_population_table_derives_its_own_change():
    rows = {row[0]: row for row in _table("| 2015 | 2025 | change |")}
    assert set(rows) == {"Spain", "Portugal", "Ireland", "Greece"}
    for country in rows:
        start, end, change = (_number(rows[country][i]) for i in (1, 2, 3))
        derived = 100 * (end / start - 1)
        assert abs(derived - change) <= 0.1 + 1e-9, (
            f"{country}: {change}% does not follow from {start}M→{end}M ({derived:.2f}%)"
        )


def test_the_prose_repeats_the_table_it_summarises():
    """The summary paragraph is where these numbers get quoted, so it is checked."""
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    for phrase in (
        "fell almost identically (−28.5%, −28.2%)",
        "Portugal barely a third as much (−13.3%)",
        "(+163.9% against +80.6%)",
        "(+9.6% against +5.8%)",
        "down 4.1%",
    ):
        assert phrase in text, f"the summary no longer says {phrase!r}"


def test_the_note_still_says_these_figures_are_not_citable():
    """Without an artifact, the status line is the check that matters most."""
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    assert "not yet pinned through the fetch manifest" in text
    assert "These provisional figures should be replaced, not cited." in text
