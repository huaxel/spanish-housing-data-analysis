"""Offline build-meta contracts: descriptions, social cards, tag injection."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fix_build_meta as fb  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8" />\n'
    '<meta property="og:title" content="Alquiler e ingresos">\n'
    '<meta name="twitter:card" content="summary_large_image">\n'
    '<meta name="twitter:site" content="@evidence_dev"></head></html>'
)


def test_descriptions_cover_every_page():
    pages = {p.stem for p in (ROOT / "evidence/pages").glob("*.md") if not p.stem.startswith("_")}
    described = {
        (Path(rel).parent.name if rel != "index.html" else "index") for rel in fb.DESCRIPTIONS
    }
    assert pages - described == set(), f"pages without meta description: {pages - described}"


def test_card_for_routes_to_existing_assets():
    assert fb.card_for("renta-ingresos/index.html").endswith("/social/renta-ingresos.png")
    assert fb.card_for("reportaje/index.html").endswith("/social/reportaje.png")
    assert fb.card_for("acceso/index.html").endswith("/social/default.png")
    assert fb.card_for("index.html").endswith("/social/default.png")


def test_front_door_states_one_year_span_everywhere():
    """The Spain section heading, the three footers and the meta descriptions carry the same span.

    `make verify` pins that span to the marts; this pins the prose copies to each
    other so a partial edit fails without needing built data.
    """
    index = (ROOT / "evidence/pages/nacional.md").read_text(encoding="utf-8")
    match = re.search(r"^## España: precios, stock y población \((\d{4}–\d{4})\)$", index, re.M)
    assert match, "Spain section no longer states a year span"
    span = match[1]
    assert f'coverage="cobertura nacional {span}"' in index, "footer and Spain section drift"
    for name in ("index.md", "nacional.md", "ccaa.md", "comparar.md"):
        text = (ROOT / "evidence/pages" / name).read_text(encoding="utf-8")
        footers = [line for line in text.splitlines() if line.startswith("<SnapshotFooter")]
        assert len(footers) == 1, f"{name} does not carry exactly one generated footer"
        assert span in footers[0], f"{name} footer coverage drifts from {span}"
    for route in ("index.html", "nacional/index.html", "ccaa/index.html"):
        assert span in fb.DESCRIPTIONS[route], f"{route} meta description drifts from {span}"


def test_every_year_bearing_description_is_classified():
    """A description stating years must either state the national span or declare a window.

    Only `index`/`nacional`/`ccaa` state the national span, and `make verify` pins
    that to the marts. Every other year-bearing description names a shorter window
    in prose; without this, adding one silently opts out of the window check.
    """
    index = (ROOT / "evidence/pages/nacional.md").read_text(encoding="utf-8")
    span = re.search(r"^## España: precios, stock y población \((\d{4}–\d{4})\)$", index, re.M)[1]
    year_range = re.compile(r"\d{4}[–-]\d{4}")
    unclassified = {
        route: desc
        for route, desc in fb.DESCRIPTIONS.items()
        if year_range.search(desc) and span not in desc and route not in fb.DESCRIPTION_WINDOWS
    }
    assert not unclassified, (
        f"meta descriptions state a year window but declare no source table: {sorted(unclassified)}"
    )


def test_description_windows_reference_real_routes_and_databases():
    for route, spec in fb.DESCRIPTION_WINDOWS.items():
        assert route in fb.DESCRIPTIONS, f"window declared for unknown route {route}"
        assert len(spec) == 3, f"{route}: expected (database, relation, column), got {spec!r}"
        db, relation, column = spec
        assert db in fb.WINDOW_DATABASES, f"{route}: unknown database {db!r}"
        assert relation and column, f"{route}: empty relation/column in {spec!r}"


def test_window_descriptions_agree_with_their_page_footer():
    """The description's window must also be the window the page's footer states.

    `DESCRIPTION_WINDOWS` ties the description to data; this ties it to the
    reader-facing footer, the copy a hand edit is most likely to miss. Data-free,
    so it fails in a checkout with no marts.
    """
    for route in fb.DESCRIPTION_WINDOWS:
        page = Path(route).parent.name + ".md"
        windows = re.findall(r"\d{4}–\d{4}", fb.DESCRIPTIONS[route])
        assert len(windows) == 1, (
            f"{route}: expected one stated window to compare, found {windows}; "
            "split the description or extend this test"
        )
        text = (ROOT / "evidence/pages" / page).read_text(encoding="utf-8")
        footers = [line for line in text.splitlines() if line.startswith("<SnapshotFooter")]
        assert len(footers) == 1, f"{page} does not carry exactly one generated footer"
        assert windows[0] in footers[0], (
            f"{page} footer coverage drifts from its meta description "
            f"({windows[0]}): {footers[0].strip()}"
        )


def test_fix_page_injects_social_tags_and_drops_wrong_handle(tmp_path):
    build = tmp_path / "build"
    page = build / "renta-ingresos" / "index.html"
    page.parent.mkdir(parents=True)
    page.write_text(SAMPLE, encoding="utf-8")
    real_build = fb.BUILD
    fb.BUILD = build
    try:
        assert fb.fix_page(page, "Test description.")
        html = page.read_text(encoding="utf-8")
        # Idempotent: second run changes nothing.
        assert not fb.fix_page(page, "Test description.")
    finally:
        fb.BUILD = real_build
    html = page.read_text(encoding="utf-8")
    assert '<html lang="es">' in html
    assert '<meta name="description" content="Test description." />' in html
    assert '<meta property="og:description" content="Test description." />' in html
    assert '<meta name="twitter:description" content="Test description." />' in html
    assert "og:image" in html and "/social/renta-ingresos.png" in html
    assert "@evidence_dev" not in html
