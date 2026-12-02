#!/usr/bin/env bash
# Repeatable health check for the Evidence dashboard (local + Tailscale).
# Dev mode serves a client-rendered shell, so HTTP checks assert liveness
# only; page content is asserted against the prerendered static build.
# Usage: bash scripts/smoke_dashboard.sh [TAILNET_IP=...]
set -euo pipefail

if [ -z "${TAILNET_IP:-}" ]; then
	TAILNET_IP="$(tailscale ip -4 2>/dev/null | head -1 || true)"
fi
if [ -z "$TAILNET_IP" ]; then
	echo "FAIL tailnet: no address (is tailscaled running? or set TAILNET_IP=...)"
	exit 1
fi
LOCAL="http://127.0.0.1:3000"
fail=0

alive() { # alive <label> <url>
	local label="$1" url="$2" code
	code="$(curl --max-time 15 -s -o /dev/null -w '%{http_code}' "$url" || true)"
	if [ "$code" != "200" ]; then
		echo "FAIL $label: HTTP $code ($url)"; fail=1
	else
		echo "OK   $label ($url)"
	fi
}

content() { # content <label> <file> <snippet>
	if [ ! -f "$1" ]; then
		echo "FAIL $2: missing $1 (run: make evidence-build)"; fail=1; return
	fi
	if ! grep -q "$3" "$1"; then
		echo "FAIL $2: '$3' not in $1 (stale build? run: make evidence-build)"; fail=1
	else
		echo "OK   $2"
	fi
}

alive "dev portada"       "$LOCAL/"
alive "dev nacional"      "$LOCAL/nacional/"
alive "dev comunidades"   "$LOCAL/ccaa/"
alive "dev comparar"      "$LOCAL/comparar/"
alive "dev municipios"    "$LOCAL/municipios/"
alive "dev renta"         "$LOCAL/renta/"
alive "dev alquiler"      "$LOCAL/alquiler/"
alive "dev renta-ingresos" "$LOCAL/renta-ingresos/"
alive "dev vacancia"      "$LOCAL/vacancia/"
alive "dev acceso"        "$LOCAL/acceso/"
alive "dev compra"        "$LOCAL/compra/"
alive "dev incertidumbre" "$LOCAL/incertidumbre/"
alive "dev stock"         "$LOCAL/stock/"
alive "dev politica"      "$LOCAL/politica/"
alive "dev afirmaciones"  "$LOCAL/afirmaciones/"
alive "dev prensa"       "$LOCAL/prensa/"
alive "dev microsimulacion" "$LOCAL/microsimulacion/"
alive "tailnet comparar"  "http://$TAILNET_IP:3000/comparar/"

content evidence/build/index.html          "build portada"      "Más viviendas por habitante en España"
content evidence/build/nacional/index.html "build nacional"     "precios, stock y población"
content evidence/build/ccaa/index.html     "build comunidades"  "Comunidades aut"
content evidence/build/comparar/index.html "build comparar"     "Resumen del periodo"
content evidence/build/municipios/index.html "build municipios" "la capital se despega"
content evidence/build/renta/index.html    "build renta"        "Renta municipal"
content evidence/build/alquiler/index.html "build alquiler: fianzas vs stock" "alquiler-bcn-saldo-vs-stock"
content evidence/build/alquiler/index.html "build alquiler: viviendas turísticas" "alquiler-cat-vut-banda"
content evidence/build/renta-ingresos/index.html "build renta-ingresos" "Cuánta renta municipal se va en firmar un contrato"
content evidence/build/vacancia/index.html "build vacancia"     "Vivienda vacía"
content evidence/build/acceso/index.html   "build acceso"       "Stock no es acceso"
content evidence/build/compra/index.html   "build compra"       "efectivo inicial y cuota"
content evidence/build/incertidumbre/index.html "build incertidumbre" "No detectar no es demostrar ausencia"
content evidence/build/stock/index.html    "build stock"        "Qué vivienda existe"
content evidence/build/politica/index.html "build politica"     "Zonas tensionadas en Cataluña"
content evidence/build/afirmaciones/index.html "build afirmaciones" "Registro de afirmaciones públicas"
content evidence/build/prensa/index.html "build prensa: registro de la prensa" "La prensa del alquiler, auditada"
content evidence/build/prensa/index.html "build prensa: la regla del servicio" "nombrado, no excusado"
content evidence/build/prensa/index.html "build prensa: el libro de lo que falta" "El libro de lo que falta"
content evidence/build/microsimulacion/index.html "build microsimulacion" "Microsimulación distributiva"

# Footers are generated from provenance.generated.json, so compare the rendered
# date with the generation: the pre-migration pages carried hand-written dates and
# still matched the label alone, so a stale build passed this check.
snapshot="$(sed -n 's/.*"snapshot_date": "\([^"]*\)".*/\1/p' evidence/components/provenance.generated.json)"
if [ -z "$snapshot" ]; then
	echo "FAIL build footer: provenance.generated.json has no snapshot_date"
	fail=1
fi
footer_pages=0
footer_bad=0
while IFS= read -r page; do
	footer_pages=$((footer_pages + 1))
	dated="$(grep -o 'Instantánea de datos: [0-9]\{4\}-[0-9]\{2\}-[0-9]\{2\}' "$page" | head -1 | cut -d' ' -f4 || true)"
	if [ "$dated" != "$snapshot" ]; then
		echo "FAIL build footer ${page#evidence/build/}: dated '${dated:-missing}', generation is '$snapshot' (stale build? run: make evidence-build)"
		footer_bad=$((footer_bad + 1))
		fail=1
	fi
done < <(find evidence/build -name index.html | sort)
if [ "$footer_bad" -eq 0 ]; then
	echo "OK   build footers dated $snapshot on $footer_pages pages"
fi

# Panel and footer links point at docs/ files in this repo, so a mistyped or
# renamed target fails here instead of 404ing on the published site. The count
# floor stops the check passing vacuously if the footer stops emitting links.
doc_links=0
missing_docs=""
while IFS= read -r target; do
	doc_links=$((doc_links + 1))
	[ -f "$target" ] || missing_docs="$missing_docs $target"
done < <(grep -rho --include=index.html 'blob/main/docs[^"#]*\.md' evidence/build | sed 's|blob/main/||' | sort -u)
if [ "$doc_links" -lt 10 ]; then
	echo "FAIL build doc links: found $doc_links distinct targets, expected at least 10 (footers gone?)"
	fail=1
elif [ -n "$missing_docs" ]; then
	echo "FAIL build doc links missing:$missing_docs"
	fail=1
else
	echo "OK   build panel and footer doc links resolve ($doc_links targets)"
fi

if ! tailscale serve status 2>/dev/null | grep -q 'tcp://.*:3000'; then
	echo "FAIL tailscale: no TCP :3000 proxy configured"; fail=1
else
	echo "OK   tailscale TCP :3000 proxy configured"
fi

if [ ! -f evidence/.evidence/template/static/data/manifest.json ]; then
	echo "FAIL sources: no extracted source manifest (run: cd evidence && npm run sources)"; fail=1
else
	echo "OK   sources manifest present"
fi

exit $fail
