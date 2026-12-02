"""Post-process Evidence build HTML: lang=es + per-route meta descriptions.

Evidence renders `<html lang="en">` from its own app template (which build
regenerates, so editing the template does not stick). Run after every
`evidence-build` (wired in the Makefile) and before deploy.
Idempotent: skips files already fixed.
"""

from __future__ import annotations

from pathlib import Path

BUILD = Path(__file__).resolve().parents[1] / "evidence" / "build"
STATIC = Path(__file__).resolve().parents[1] / "evidence" / "static" / "social"
SITE = "https://vivienda.juanbenjumea.me"
DEFAULT_CARD = "default.png"

DESCRIPTIONS = {
    "index.html": (
        "Vivienda en España y Europa: cómo cambió el parque por habitante en las "
        "17 comunidades (2007–2025), con datos municipales y comparaciones europeas."
    ),
    "nacional/index.html": "Precios, parque de viviendas y población en España, 2007–2025.",
    "europa/index.html": (
        "Compara vivienda en la UE con Eurostat: precios de compra, autorizaciones, "
        "hogares y sobrecarga de costes en el alquiler de mercado."
    ),
    "europa/autorizaciones/index.html": (
        "Viviendas autorizadas por cada 1.000 habitantes en España, Portugal, Irlanda y "
        "Grecia: la caída tras el auge y la recuperación, 2005–2025."
    ),
    "alquiler/index.html": (
        "Registro del alquiler en España: contratos declarados en el IRPF (SERPAVI "
        "2011–2024) frente a altas y bajas de fianzas (INCASÒL), con sus límites."
    ),
    "ccaa/index.html": (
        "Detalle por comunidades autónomas: precios, stock por habitante, "
        "esfuerzo de renta y crédito hipotecario 2007–2025."
    ),
    "comparar/index.html": (
        "Compara dos territorios españoles en precios, stock, esfuerzo de renta, "
        "población joven e hipotecas para el periodo que elijas."
    ),
    "comparar-municipios/index.html": (
        "Compara dos municipios con la misma medida y años publicados para ambos. "
        "Alquiler, ingresos y proxy por separado, con huecos y contexto censal explícitos."
    ),
    "deficit/index.html": (
        "Qué significa déficit de vivienda: hogares, parque neto y viviendas terminadas. "
        "Compara ventanas y provincias, con fechas y cobertura explícitas; no casas necesarias."
    ),
    "perfil/index.html": (
        "Tu municipio: población y viviendas censales, alquiler e ingresos. "
        "Código INE, años, unidades y cobertura explícitos; sin puntuación de asequibilidad."
    ),
    "municipios/index.html": (
        "Grano municipal en Madrid y Barcelona: valor tasado, población "
        "y vivienda vacía por municipio 2005–2025."
    ),
    "renta/index.html": (
        "Renta de alquiler por municipio (SERPAVI 2011–2024): niveles, "
        "esfuerzo y relación con la vivienda vacía."
    ),
    "incertidumbre/index.html": (
        "Incertidumbre del panel municipal de turismo: coeficientes, rangos "
        "normales aproximados y pruebas wild-bootstrap, sin equivalencia causal."
    ),
    "compra/index.html": (
        "Escenarios hipotéticos de compra: entrada, gastos iniciales, "
        "cuotas hipotecarias y sensibilidad a tipos bajo supuestos editables."
    ),
    "acceso/index.html": (
        "Acceso a la vivienda en Madrid, Barcelona y la costa valenciana: "
        "stock, disponibilidad, esfuerzo medio y sensibilidad descriptiva."
    ),
    "stock-2021/index.html": (
        "Sevilla municipal con referencia 2021: viviendas y hogares censales, "
        "alquiler anual y contexto de uso eléctrico, con fechas y cobertura explícitas."
    ),
    "stock/index.html": (
        "Stock físico catastral de Sevilla: huellas, fechas constructivas y "
        "superficies por barrio, con unidades y cobertura espacial explícitas."
    ),
    "vacancia/index.html": (
        "Vivienda vacía por consumo eléctrico (Censo 2021): mapa municipal, y por "
        "qué el 30% no principal no es una cartera disponible."
    ),
    "reportaje/index.html": (
        "En España crecieron más los hogares que el parque. En 2025, más de una de cada cuatro "
        "personas del quinto con menor renta sufría sobrecarga de vivienda."
    ),
    "renta-ingresos/index.html": (
        "Alquiler de firma frente a renta neta municipal (SERPAVI + ADRH, "
        "2015–2023): la mediana es plana, las grandes ciudades suben. "
        "Proxy de mercado, no tasa de sobrecarga."
    ),
    "politica/index.html": (
        "Evaluación cuasi-experimental de las zonas tensionadas en Cataluña "
        "(Ley 12/2023): rentas contractuales, contratos habituales y temporada (INCASÒL)."
    ),
    "afirmaciones/index.html": (
        "Registro auditable de afirmaciones públicas sobre vivienda en España: "
        "veredictos fijados por SHA-256 y puentes metodológicos por definición."
    ),
    "prensa/index.html": (
        "Afirmaciones publicadas sobre el alquiler, auditadas número a número "
        "contra las series fijadas: veredictos, comprobaciones y lo que el "
        "servicio se niega a decidir."
    ),
    "microsimulacion/index.html": (
        "Microsimulación distributiva de primera ronda sobre microdatos INE ECV 2025: "
        "Bono Joven, ayudas focalizadas Q1–Q2, tope al alquiler y escudo de esfuerzo 30%."
    ),
}


WINDOW_DATABASES = ("marts", "access")

# Descriptions that state a narrower window than the national span, mapped to the
# relation that decides it: (database, relation, year column). Prose cannot be
# trusted to track a data refresh, and these used to be unchecked entirely, so
# `make verify` compares each stated window to the table behind the page.
DESCRIPTION_WINDOWS = {
    "alquiler/index.html": ("marts", "serpavi_municipal", "anyo"),
    "municipios/index.html": ("marts", "valor_municipal_madrid", "anyo"),
    "renta/index.html": ("marts", "serpavi_municipal", "anyo"),
    "renta-ingresos/index.html": ("access", "rent_income", "anyo"),
}


def card_for(rel: str) -> str:
    """Social image URL: per-route card when the asset exists, else the default."""
    stem = Path(rel).parent.name if rel != "index.html" else "index"
    name = f"{stem}.png" if stem != "index" else DEFAULT_CARD
    if not (STATIC / name).exists():
        name = DEFAULT_CARD
    return f"{SITE}/social/{name}"


def fix_page(page: Path, desc: str) -> bool:
    html = page.read_text(encoding="utf-8")
    updated = html.replace('<html lang="en">', '<html lang="es">')
    anchor = '<meta charset="utf-8" />'
    if anchor not in updated:
        raise SystemExit(f"{page}: charset anchor missing, template changed?")
    rel = str(page.relative_to(BUILD))
    tags = [
        f'<meta name="description" content="{desc}" />',
        f'<meta property="og:description" content="{desc}" />',
        f'<meta name="twitter:description" content="{desc}" />',
        f'<meta property="og:image" content="{card_for(rel)}" />',
        f'<meta name="twitter:image" content="{card_for(rel)}" />',
    ]
    for tag in tags:
        if tag not in updated:
            updated = updated.replace(anchor, f"{anchor}\n\t\t{tag}", 1)
    # The template ships a wrong twitter:site handle; drop it.
    updated = updated.replace('<meta name="twitter:site" content="@evidence_dev">\n\t\t', "")
    updated = updated.replace('<meta name="twitter:site" content="@evidence_dev">', "")
    if updated != html:
        page.write_text(updated, encoding="utf-8")
        return True
    return False


def main() -> None:
    if not BUILD.is_dir():
        raise SystemExit(f"no build dir at {BUILD} — run make evidence-build first")
    if not (STATIC / DEFAULT_CARD).exists():
        raise SystemExit(f"missing default social card at {STATIC / DEFAULT_CARD}")
    fixed = 0
    for rel, desc in DESCRIPTIONS.items():
        page = BUILD / rel
        if not page.exists():
            print(f"SKIP {rel}: not in build")
            continue
        if fix_page(page, desc):
            fixed += 1
    print(f"build meta: {fixed} pages updated (lang=es + description + social)")


if __name__ == "__main__":
    main()
