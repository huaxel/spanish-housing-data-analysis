"""Every housing table referenced by an explorer page needs a source export."""

import re
import unicodedata
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1] / "evidence"


def test_page_housing_references_have_source_exports():
    sources = {p.name for p in (ROOT / "sources").iterdir() if p.is_dir()}
    pattern = rf"\b({'|'.join(sorted(sources))})\.(\w+)"
    referenced = set()
    for page in (ROOT / "pages").glob("*.md"):
        referenced.update(re.findall(pattern, page.read_text()))
    exported = {(source.parent.name, source.stem) for source in (ROOT / "sources").glob("*/*.sql")}
    assert referenced - exported == set(), f"Missing source exports: {referenced - exported}"


def test_every_page_input_is_declared_on_the_same_page():
    # A query reads ${inputs.x.value} and the widget above it registers `x`; a
    # renamed input leaves the table silently empty with every other test green.
    for page in sorted((ROOT / "pages").glob("*.md")):
        text = page.read_text()
        used = set(re.findall(r"\$\{inputs\.([a-z_0-9]+)", text))
        declared = set(re.findall(r"\bname=[\"']?([a-z_0-9]+)", text))
        assert used <= declared, f"{page.name}: inputs without a widget: {sorted(used - declared)}"


def test_every_page_footer_links_the_document_it_cites():
    # SnapshotFooter's doc= used to default to docs/methods.md on pages whose own
    # prose names a more specific document (/renta/ pointed at a doc with no
    # mention of SERPAVI). The generic methods doc stays the one allowed default.
    generic = "docs/methods.md"
    for page in sorted((ROOT / "pages").glob("*.md")):
        text = page.read_text()
        footers = [line for line in text.splitlines() if line.startswith("<SnapshotFooter")]
        assert len(footers) == 1, f"{page.name}: {len(footers)} generated footers"
        doc = re.search(r'doc="([^"]+)"', footers[0])
        if not doc:
            continue
        target = doc[1].split("#")[0]
        assert (ROOT.parent / target).is_file(), f"{page.name}: footer links missing {target}"
        if target != generic:
            body = text.replace(footers[0], "")
            assert target in body, f"{page.name}: footer links {target} but the page never cites it"


def test_doc_anchor_links_point_at_a_real_heading():
    # Renaming a heading leaves every `#anchor` pointing nowhere, and nothing
    # renders the 404: the GitHub slug rule is lowercased, punctuation stripped,
    # spaces and dots to hyphens.
    def slug(heading):
        chars = []
        for char in heading.strip().lower():
            if char.isalnum() or char in "-_":
                chars.append(char)
            elif char.isspace():
                chars.append("-")
            elif unicodedata.category(char).startswith("M"):
                chars.append(char)
        return "".join(chars).strip("-")

    sources = [*sorted((ROOT / "pages").glob("*.md")), *(ROOT / "components").glob("*.svelte")]
    broken = []
    for source in sources:
        for target, anchor in re.findall(
            r"blob/main/(docs/[^\"')\s>#]+\.md)#([^\"')\s>]+)", source.read_text(encoding="utf-8")
        ):
            doc = ROOT.parent / target
            if not doc.is_file():
                broken.append(f"{source.name} -> {target} (file missing)")
                continue
            headings = {
                slug(line.lstrip("#"))
                for line in doc.read_text(encoding="utf-8").splitlines()
                if line.startswith("#")
            }
            if anchor not in headings:
                broken.append(f"{source.name} -> {target}#{anchor}")
    assert broken == [], f"doc anchors point nowhere: {broken}"


def test_in_page_anchors_point_at_a_heading_on_that_page():
    # The landing page links between its own sections; a renamed heading there
    # lands the reader at the top of the page with no error to notice.
    def slug(heading):
        chars = []
        for char in heading.strip().lower():
            if char.isalnum() or char in "-_":
                chars.append(char)
            elif char.isspace():
                chars.append("-")
            elif unicodedata.category(char).startswith("M"):
                chars.append(char)
        return "".join(chars).strip("-")

    broken = []
    for page in sorted((ROOT / "pages").glob("*.md")):
        text = page.read_text(encoding="utf-8")
        targets = {
            slug(line.lstrip("#")) for line in text.splitlines() if line.startswith("#")
        } | set(re.findall(r"\bid=[\"']([^\"']+)", text))
        for anchor in re.findall(r"\]\(#([^)\"\s]+)\)", text):
            if anchor not in targets:
                broken.append(f"{page.name} -> #{anchor}")
    assert broken == [], f"in-page anchors point nowhere: {broken}"


def test_no_page_title_is_a_mart_series_label():
    """Frontmatter `title` reaches <title>, og:title, twitter:title and a visible h1.

    The landing page shipped `title: Nacional` — the label of the
    `mart_ccaa_anual` series, not a page name — so the site's tab, search and
    social title read "Nacional" and the page opened with that word as its
    first heading. "Nacional" is a data value, never a page title.
    """
    titles = {}
    for page in sorted((ROOT / "pages").glob("*.md")):
        if page.stem.startswith("_"):
            continue
        match = re.search(r"^title:\s*(\S.*)$", page.read_text(encoding="utf-8"), re.M)
        assert match, f"evidence/pages/{page.name} has no frontmatter title"
        titles[page.name] = match[1].strip()
    assert "index.md" in titles
    assert titles["index.md"] != "Nacional", (
        "the landing page title is the mart series label again; use a page name"
    )
    offenders = sorted(name for name, title in titles.items() if title == "Nacional")
    assert not offenders, f"pages titled with the series label: {offenders}"


def test_barrio_and_municipal_income_connections_extract_distinct_databases(tmp_path):
    # The existing /stock/ income source must not be repointed at the new
    # municipal sidecar: that compiles SQL contracts but breaks extraction.
    datasets = [
        ("income", "income.duckdb", "barrios_income"),
        ("profile_income", "profile_income.duckdb", "municipal"),
    ]
    processed = tmp_path / "data/processed"
    processed.mkdir(parents=True)
    for namespace, filename, table in datasets:
        with duckdb.connect(str(processed / filename)) as con:
            con.execute(f"create table {table}(marker varchar)")
            con.execute(f"insert into {table} values (?)", [namespace])
    for namespace, _, table in datasets:
        source = ROOT / "sources" / namespace
        config = (source / "connection.yaml").read_text()
        relative = re.search(r"filename:\s*['\"]([^'\"]+)['\"]", config).group(1)
        configured = tmp_path / "evidence/sources" / namespace / relative
        with duckdb.connect(str(configured.resolve()), read_only=True) as con:
            assert con.execute((source / f"{table}.sql").read_text()).fetchall() == [(namespace,)]


def test_serpavi_district_source_exports_only_the_page_measure():
    sql = (ROOT / "sources/housing/serpavi_distritos.sql").read_text().lower()
    assert "where medida = 'alqm2_lv_m_vc'" in sql
    assert "select *" not in sql
