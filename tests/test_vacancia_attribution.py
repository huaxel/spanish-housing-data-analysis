"""Each signed figure on /vacancia/ stays attached to the label it describes.

`audit_doc_numbers.py` checks that a prose number equals *some* audited claim,
which leaves attribution free: with 1,273 claim expectations, 54.5% of the
3-decimal values in [-1, 1] pass, so a figure moved to the neighbouring label
is invisible. Exchanging the tourist (+0.397) and residual (-0.700)
correlations inverted the sentence's meaning and the doc audit stayed green —
both numbers are legitimate claims, just not for those words.

This pins the pairings the page actually argues with: the value under each label
must equal the artifact field that produces it, which also fixes its sign. A
rewording that drops an anchor fails here and asks for a deliberate update,
rather than silently loosening the check.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "evidence/pages/vacancia.md"
ARTIFACT = ROOT / "artifacts/availability_split.json"

# (anchor, artifact path per captured group, name)
PAIRINGS: list[tuple[str, list[str], str]] = [
    (
        r"porcentaje turístico se asocia positivamente al precio de \d{4} \(([-+]?\d+\.\d+)\)",
        ["correlations.price_vs_tourist_non_primary"],
        "tourist stock vs price",
    ),
    (
        r"resto no principal, en cambio, se concentra donde el precio es más bajo "
        r"\(([-+]?\d+\.\d+)\)",
        ["correlations.price_vs_residual_non_primary"],
        "residual stock vs price",
    ),
    (
        r"cae al ponderar [—]?([-+]?\d+\.\d+) de rangos sin ponderar, ([-+]?\d+\.\d+) por parque "
        r"y ([-+]?\d+\.\d+) por población",
        [
            "weighting.province_tourist.spearman",
            "weighting.province_tourist.weighted_dwellings",
            "weighting.province_tourist.weighted_population",
        ],
        "tourist weighting series",
    ),
    (
        r"la del resto no principal se mantiene \(([-+]?\d+\.\d+) ponderada por población\)",
        ["weighting.province_residual.weighted_population"],
        "residual weighted by population",
    ),
    (
        r"ordenan las provincias casi igual \(([-+]?\d+\.\d+)\)",
        ["correlations.vacancy_2011_vs_2021"],
        "vacancy persistence 2011-2021",
    ),
    (
        r"(\d+) de las 50 provincias perdieron población",
        ["population_growth.provinces_declining"],
        "provinces losing population",
    ),
    (
        r"resto no principal se concentra donde cae \(([-+]?\d+\.\d+); ([-+]?\d+\.\d+) "
        r"ponderada por población\)",
        [
            "population_growth.residual",
            "population_growth.residual_weighted_population",
        ],
        "residual vs population growth",
    ),
    (
        r"turística se sitúa donde crece \(([-+]?\d+\.\d+), que baja a ([-+]?\d+\.\d+) "
        r"al ponderar\)",
        [
            "population_growth.tourist",
            "population_growth.tourist_weighted_population",
        ],
        "tourist vs population growth",
    ),
    (
        r"renta mediana más baja \(([-+]?\d+\.\d+); y ([-+]?\d+\.\d+) si se pondera por viviendas",
        [
            "correlations.municipal_rent_vs_vacancy",
            "weighting.municipal_vacancy.weighted_dwellings",
        ],
        "vacancy vs rent",
    ),
    (
        r"uso esporádico apunta en el mismo sentido y con menos fuerza \(([-+]?\d+\.\d+)\)",
        ["correlations.municipal_rent_vs_sporadic"],
        "sporadic use vs rent",
    ),
]


def normalise(text: str) -> str:
    """Collapse whitespace and fold the typographic minus the page uses."""
    return re.sub(r"\s+", " ", text.replace("\u2212", "-"))


def artifact_value(artifact: dict, path: str) -> float:
    node = artifact
    for part in path.split("."):
        node = node[part]
    return float(node)


def problems(text: str, artifact: dict) -> list[str]:
    """Every anchor that is missing or whose figure disagrees with the artifact."""
    flat = normalise(text)
    found: list[str] = []
    for pattern, targets, name in PAIRINGS:
        match = re.search(pattern, flat)
        if match is None:
            found.append(f"{name}: anchor not found in evidence/pages/vacancia.md")
            continue
        if len(match.groups()) != len(targets):
            found.append(
                f"{name}: anchor has {len(match.groups())} figures, {len(targets)} targets"
            )
            continue
        for group, target in enumerate(targets, start=1):
            quoted = float(match.group(group))
            expected = artifact_value(artifact, target)
            if abs(quoted - expected) > 0.001:
                found.append(f"{name}: page says {quoted:+g} where {target} is {expected:+g}")
    return found


def load_artifact() -> dict:
    if not ARTIFACT.is_file():
        pytest.skip("artifacts/availability_split.json missing; run make analysis")
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def test_every_signed_figure_sits_under_its_own_label():
    assert problems(PAGE.read_text(encoding="utf-8"), load_artifact()) == []


def test_the_check_catches_a_swapped_figure():
    # The near-miss: every number still a real claim, meaning inverted.
    text = PAGE.read_text(encoding="utf-8").replace("+0.397", "+0.700", 1)
    swapped = text.replace("\u22120.700", "\u22120.397", 1)
    assert swapped != text, "fixture must swap the two figures"
    found = problems(swapped, load_artifact())
    assert len(found) == 2, found
    assert all("page says" in item for item in found), found
