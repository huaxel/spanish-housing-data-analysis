#!/usr/bin/env bash
# Repeatable browser checks for the Evidence dashboard.
# Waits deterministically for chart hydration, asserts canvas counts and key
# content per page, and fails on page errors. Requires the global
# playwright-cli (headless by default). Complements scripts/smoke_dashboard.sh.
# Usage: bash scripts/smoke_browser.sh [BASE_URL]
set -euo pipefail

BASE="${1:-http://127.0.0.1:3000}"
SESSION="housing-browser-smoke"

if ! command -v playwright-cli >/dev/null; then
	echo "SKIP browser checks: playwright-cli not installed"
	exit 0
fi

check_page() { # check_page <path> <min canvases> <snippet> [snippet...]
	local path="$1" min_canvases="$2"; shift 2
	local snippets_json
	snippets_json="$(printf '%s\n' "$@" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read().splitlines()))')"
	local result
	result="$(playwright-cli -s="$SESSION" run-code "async (page) => {
		const errs = [];
		page.on('pageerror', (e) => errs.push(String(e && e.message || e)));
		await page.goto('$BASE$path', { waitUntil: 'domcontentloaded' });
		await page.waitForFunction(
			(n) => document.querySelectorAll('canvas').length >= n && (document.querySelector('h1')?.innerText.length ?? 0) > 0,
			$min_canvases, { timeout: 30000 });
		// The editorial figures render data as text, independently of canvas hydration.
		await page.waitForFunction(ss => ss.every(s => document.body.innerText.includes(s)),
			$snippets_json, { timeout: 30000 }).catch(() => {});
		const text = await page.evaluate(() => document.body.innerText);
		const canvases = await page.evaluate(() => document.querySelectorAll('canvas').length);
		const missing = $snippets_json.filter((s) => !text.includes(s));
		return { canvases, missing, errs };
	}" 2>/dev/null | sed -n '/^### Result/,/^### Ran/p' | sed '1d;$d')"
	python3 - "$path" "$result" <<'PY'
import json, sys
path, result = sys.argv[1], json.loads(sys.argv[2])
problems = []
if result["errs"]:
    problems.append(f"page errors: {result['errs']}")
if result["missing"]:
    problems.append(f"missing content: {result['missing']}")
if problems:
    print(f"FAIL browser {path} (canvases={result['canvases']}): " + "; ".join(problems))
    sys.exit(1)
print(f"OK   browser {path} (canvases={result['canvases']})")
PY
}

check_editorial_journey() {
	local output
	output="$(playwright-cli -s="$SESSION" run-code "async (page) => {
		const viewport = page.viewportSize();
		const waitForSection = async (path, id, viewportFraction = 0.5) => {
			await page.waitForURL(url => url.pathname === path && decodeURIComponent(url.hash.slice(1)) === id);
			await page.locator('canvas').first().waitFor();
			await page.waitForFunction(({ id, viewportFraction }) => {
				const heading = document.getElementById(id)?.getBoundingClientRect();
				return heading && heading.bottom > 0 && heading.top < innerHeight * viewportFraction;
			}, { id, viewportFraction }, { timeout:15000 });
		};
		try {
			await page.setViewportSize({width:390,height:844});
			await page.goto('$BASE/', { waitUntil:'domcontentloaded' });
			const read = page.getByRole('link', { name:'Leer el reportaje →', exact:true });
			const box = await read.boundingBox();
			if (!box || box.y < 0 || box.y + box.height > 844) throw Error('Reportaje link is below the fold');
			await read.click();
			await page.waitForURL('**/reportaje/');
			await page.locator('canvas').first().waitFor();
			await page.getByRole('link', { name:'serie histórica de viviendas por hogar' }).click();
			await waitForSection('/nacional/', 'stock-y-hogares');
			await page.goto('$BASE/europa/', { waitUntil:'domcontentloaded' });
			await page.locator('canvas').first().waitFor();
			await page.getByRole('link', { name:'detalle de España', exact:true }).click();
			await waitForSection('/nacional/', 'el-precio-cae-el-stock-por-habitante-no');
			await page.goto('$BASE/europa/', { waitUntil:'domcontentloaded' });
			await page.locator('canvas').first().waitFor();
			await page.getByRole('link', { name:'¿Qué pasó antes de 2015?', exact:true }).click();
			await page.waitForURL('**/europa/autorizaciones/');
			await page.getByRole('link', { name:/Volver a Construir/ }).click();
			await page.waitForURL('**/europa/#*');
			await page.waitForFunction(() => document.querySelectorAll('canvas').length >= 8);
			await waitForSection('/europa/', 'cuántas-viviendas-se-autorizan-mientras-cambia-el-número-de-hogares', 1);
			return 'All three sections reached';
		} finally {
			if (viewport) await page.setViewportSize(viewport);
		}
	}")"
	if grep -q '^### Error' <<<"$output" || ! grep -A1 '^### Result' <<<"$output" | grep -q 'All three sections reached'; then
		printf 'FAIL mobile editorial journey\n%s\n' "$output"
		return 1
	fi
	echo 'OK   mobile editorial journeys to both national sections and back to Construir'
}

check_map() { # check_map <path> [min_polygons]: Leaflet container + polygons, no page errors
	local path="$1" min_paths="${2:-3000}"
	local result
	result="$(playwright-cli -s="$SESSION" run-code "async (page) => {
		const errs = [];
		page.on('pageerror', (e) => errs.push(String(e && e.message || e)));
		await page.goto('$BASE$path', { waitUntil: 'domcontentloaded' });
		await page.waitForFunction(
			() => document.querySelectorAll('.leaflet-container').length >= 1,
			null, { timeout: 30000 });
		await page.waitForTimeout(5000);
		return {
			leaflet: await page.evaluate(() => document.querySelectorAll('.leaflet-container').length),
			paths: await page.evaluate(() => document.querySelectorAll('.leaflet-container svg path').length),
			errs
		};
	}" 2>/dev/null | sed -n '/^### Result/,/^### Ran/p' | sed '1d;$d')"
	python3 - "$path" "$result" "$min_paths" <<'PY'
import json, sys
path, result, min_paths = sys.argv[1], json.loads(sys.argv[2]), int(sys.argv[3])
problems = []
if result["errs"]:
    problems.append(f"page errors: {result['errs']}")
if result["leaflet"] < 1:
    problems.append("no leaflet container")
if result["paths"] < min_paths:
    problems.append(f"too few polygons: {result['paths']} < {min_paths}")
if problems:
    print(f"FAIL map {path}: " + "; ".join(problems))
    sys.exit(1)
print(f"OK   map {path} (polygons={result['paths']})")
PY
}

trap 'playwright-cli -s="$SESSION" close >/dev/null 2>&1 || true' EXIT

# Open with retry: playwright-cli can race the session bootstrap; a cold
# open occasionally fails and poisons every later $result with empty JSON.
for _ in 1 2 3; do
	if playwright-cli -s="$SESSION" open "$BASE/" >/dev/null 2>&1; then
		break
	fi
	sleep 2
done

fail=0
check_page "/"           0 "Cuenta viviendas, no viviendas disponibles" "Asturias" "Comunitat Valenciana" "Leer el reportaje" || fail=1
check_editorial_journey || fail=1
check_page "/nacional/"   8 "precios, stock y población" "Datos y cobertura" "Sigue la historia" "El dato de 2021 cambia a ECP" || fail=1
check_page "/europa/" 8 "España en el tiempo" "Países de referencia" "Año de comparación" "Grecia" || fail=1
check_page "/ccaa/"      7 "Comunidades autónomas" "Madrid, Comunidad de" || fail=1
# NOTE: dev renders query-inspector chrome ('N records ...') that static
# builds omit — assert shipped content only, valid against both.
check_page "/comparar/"  7 "Resumen del periodo" "comunitat valenciana" || fail=1
check_page "/municipios/" 5 "la capital se despega" "Santa Coloma de Gramenet" || fail=1
check_page "/renta/"      2 "Renta municipal" "SERPAVI" || fail=1
check_page "/renta-ingresos/" 2 "Cuánta renta municipal se va en firmar un contrato" "tasa de sobrecarga" "SERPAVI" || fail=1
check_page "/alquiler/"   4 "no absorbe esa caída" "45.709" "Qué no se puede concluir" || fail=1
check_page "/vacancia/"   1 "Vivienda vacía" "consumo eléctrico" "no una inspección de habitabilidad" "proporción clasificada como vacía" || fail=1
check_page "/acceso/" 2 "Stock no es acceso" "Por quintil de ingresos" "Hacinamiento por quintil de ingresos" "Módulo ECV 2025" || fail=1
check_page "/compra/" 1 "efectivo inicial y cuota" "Supuestos editables" || fail=1
check_page "/incertidumbre/" 0 "No detectar no es demostrar ausencia" "Tamaño y precisión" || fail=1
check_page "/stock/" 8 "Qué vivienda existe y dónde" "distribución ponderada" "Capitales andaluzas" "Provincia de Sevilla" || fail=1
check_page "/reportaje/" 5 "Más viviendas; más hogares todavía" "Aumento neto de hogares" "Menor renta" "El parque creció. El acceso no se reparte por igual." || fail=1
check_page "/perfil/" 3 "Tu municipio: qué sabemos y qué falta" "Un dato ausente no es cero" "no es una tasa de sobrecarga" || fail=1
check_page "/deficit/" 4 "Depende de qué restes" "Una celda ausente no es cero" "cota superior del saldo" "PROH" || fail=1
check_page "/comparar-municipios/" 1 "Dos municipios, los mismos años" "un dato ausente no es cero" "una instantánea separada" || fail=1
check_page "/politica/" 5 "zonas tensionadas en Cataluña" "Trayectoria trimestral por ola" "Qué sí y qué no prueban estos datos" || fail=1
check_page "/microsimulacion/" 2 "Microsimulación distributiva" "Tres hallazgos inmediatos" "Impacto por quintil" || fail=1
check_page "/afirmaciones/" 0 "Registro de afirmaciones" "Veredicto por afirmación" "Puentes metodológicos" || fail=1
check_map "/vacancia/" || fail=1
check_map "/renta-ingresos/" 1500 || fail=1
exit $fail
