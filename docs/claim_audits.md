# Auditing other people's housing claims

`scripts/audit_external_claims.py` is the outward-facing twin of
`scripts/audit_claims.py`. The internal audit pins *our* documents to *our*
data; this one takes a claim published elsewhere, quotes it verbatim, and
recomputes it from the pinned marts. It runs inside `make audit`.

The point is not to score debates. It is that a claim about Spanish housing
is usually arithmetic on a public series, and the series is already pinned
here — so the difference between "45 al día" and "67 al día" is a denominator
someone can check, not a matter of emphasis.

## Protocol

1. **Quote verbatim.** The sentence, not a paraphrase, with source, URL and
   access date — and how the text was obtained, in `access`: `direct` if the
   page answered an automated fetch, `indexed` if it was pinned from a search
   index because the site refused one. A claim you cannot quote is a claim you
   cannot audit, and the record says which way it was quoted. A `direct` record
   also carries the page's own characters for every number it asserts, in
   `printed`: `2,40`, not `2.4`. Without that string the assertion is
   indistinguishable from the pinned value retyped from the series being
   audited, and a check that copies its own source can never fail.
2. **Restate as a proposition.** One sentence, in the source's own terms,
   listing every number it asserts. Ambiguity that survives the restatement
   goes in the caveats rather than being resolved in the auditor's favour.
3. **Name the pinned data.** The mart and column that decides it. If no
   pinned data decides it, the verdict is `UNVERIFIABLE` and the reason names
   the missing input — never a hand-wave.
4. **One check per asserted number**, with a tolerance you can defend. An
   exact integer from a discrete series gets tolerance 0; a share carried to
   one decimal gets the rounding it was printed with.
5. **Record the denominator.** "Al día" is meaningless without 365 vs 90 vs
   working days, and quarterly-vs-quarterly is not annual-vs-annual.
6. **Put the contrast beside it.** A `contrast_check` is a pinned measurement
   the source does not assert but a reader needs: paid contract rents behind an
   asking-price headline, real growth behind a nominal one. Contrasts never
   change a verdict — but they are this repo's own statements, so a mismatch is
   a regression, not a footnote. A contrast is either a `Check` (SQL against the
   marts) or an `ArtifactCheck` (a dotted path into `artifacts/`), because this
   repo's own estimate of a policy is an artifact rather than a mart, and
   retyping it in Python would create a second copy free to drift. A claim about
   the *effect* of rent control gets its contrast from the register DiD and
   never a `SUPPORTED`: the DiD is a counterfactual for a different estimand and
   window than the figure quoted, so it belongs beside the claim, not in its
   verdict.
7. **Separate verdict from implication.** Reproducing an arithmetical figure
   says nothing about whether the situation it describes is good, bad, or
   causal. Verdicts cover the sentence only.

Verdicts: `SUPPORTED` (every component reproduces), `PARTIAL` (some do),
`REFUTED` (none do), `UNVERIFIABLE` (pinned data cannot decide it; reason
recorded).

Three states, one verdict rule. A required check is `True` (matches), `False`
(a mismatch) or `None` (could not be read: an absent `artifacts/` file, a mart
not built, a query that returned nothing). `None` carries no evidence either
way, so one unreadable required check makes the claim `UNVERIFIABLE` however
many of its other checks matched — it is not a failure to be outvoted. Two
mismatches are kept apart for the same reason: a `False` with no error is the
source being wrong, and a `False` *with* an error is this repo's own artifact
having lost the path the record points at — a rename or a schema change here,
which fails the gate as a regression instead of being filed as a disagreement
with the outlet. The distinction was worth making executable: counting `None`
as a failure had quietly turned an unbuilt mart into a `REFUTED` verdict about
a newspaper, which the suite now refuses.

Two rules keep it a service rather than an opinion column:

- **A third party being wrong never fails the gate.** A `REFUTED` claim exits
  0 — publishing a correction is not a build error. Only a *pinned-data
  regression* fails the gate: a `context_check` or a `contrast_check` that has
  stopped matching, because that means this repo's own measurement moved under a
  record. The check result is three-state, and the distinction matters: `True`
  matches, `False` is a regression, and `None` means the check could not be
  evaluated at all — an unbuilt marts database, an absent artifact. Treating
  "could not read" as "mismatch" would fail the gate on a fresh checkout;
  treating it as "fine" would let a renamed artifact key detach a contrast
  silently. Neither is allowed.
- **No upgrades.** Nothing here converts a correct number into a causal or
  evaluative claim about rent control, evictions or supply.

## First pass (2026-11-29)

| Claim | Source | Verdict |
| --- | --- | --- |
| 2025: 24.540 lanzamientos, 18.317 LAU (74,6%), 4.346 hipotecarios, 1.877 otros | Antena 3 | `SUPPORTED` (5/5) |
| "67 al día en 2025" | Electomanía | `SUPPORTED` (1/1) — 67,23 on 365 days |
| 1T2026: 4.005 lanzamientos, 44,5/día, −45,4% vs 1T2025 | Antena 3 | `SUPPORTED` (3/3) |
| "Los desahucios caen un 11% en 2025, hasta los 25.540" | Forbes España | `PARTIAL` (1/2) |
| "310 ámbitos en 4 CCAA … 271 en Cataluña, el 89% del total nacional" | Filtrent, citing BOE-A-2026-9175 | `UNVERIFIABLE` |
| "el precio medio del alquiler ha aumentado un 94% … de 6,97 a 13,54 €/m²" | Fotocasa | `SUPPORTED` (2/2) |
| "28,5% acumulado 2015–2022 (10,8% real)" | Banco de España, DO 2432 | `UNVERIFIABLE` |
| "rebaja del 3,7% / 3,3% / 6,4% … ha provocado" | Ministerio de Vivienda + Generalitat balance, via idealista/news | `SUPPORTED` (3/3) |
| "27.716 contratos, −19,7%, el peor dato desde 2010" | idealista/news | `PARTIAL` (2/3) |
| "108.057 contratos en 2025, −35,6% vs 2021, la cifra más baja desde 2009" | El Liberal, citing ON Economía | `SUPPORTED` (5/5) |
| "1T2026: 28.079 contratos, +331, +1,2%" | El Liberal | `PARTIAL` (3/4) |
| "precio −4,67% en Cataluña y −8,9% en Barcelona; temporada +52%" | EFE | `SUPPORTED` (2/2) |
| "la renta media de los contratos nuevos en la ciudad ha caído un 4,4% desde marzo de 2024. Ahora rondaría los 1.140 €" | Xataka Magnet | `SUPPORTED` (2/2) |
| "las rentas han subido un 0,7% [en los municipios tensionados]; en los que quedan fuera, un 11%" | Xataka Magnet | `PARTIAL` (1/2) |
| "los contratos de larga duración activos pasaron de unos 206.400 a unos 212.400" | Xataka Magnet | `UNVERIFIABLE` |
| "26.449 contratos [habituales] firmados, 23.937 extinguidos, saldo 2.512 a favor" | Xataka Magnet, quoting the Generalitat | `SUPPORTED` (3/3) |
| "1.233 contratos de temporada menos en 4T2025, el primer descenso desde el tope" | El Economista | `SUPPORTED` (2/2) |
| "saldo positivo de 1.882 contratos habituales en 4T2025, 1.495 en municipios tensionados" | El Economista | `SUPPORTED` (2/2) |
| "precios: −2,7% en Barcelona, +1,6% en zonas tensionadas, +9,4% sin tope" | El Economista | `PARTIAL` (2/3) |
| "el precio medio mensual en 4T2025 se situó en 884,19 € en Cataluña" | El Economista | `UNVERIFIABLE` |
| "inflación acumulada del 4,1% en Cataluña desde 1T2024 hasta el cierre de 2025" | El Economista | `SUPPORTED` (1/1) |
| "los precios del alquiler han seguido una senda más contenida" | El Economista | `SUPPORTED` (3/3) |
| "Barcelona: precios −8,9% (1.087 €/mes), contratos −22,5%" | El País | `SUPPORTED` (3/3) |
| "140 municipios tensionados: −4,9% (866 €/mes), contratos −21%" | El País | `PARTIAL` (2/3) |
| "los contratos de temporada han crecido un 56% en un año" | El País, quoting Paneque | `PARTIAL` (1/2) |
| "temporada: del 6,1% de lo firmado en 1T2024 al 11% en 1T2025" | El País | `SUPPORTED` (2/2) |
| "el parque de alquiler creció en 3.112 contratos vigentes" | El País, quoting Paneque | `UNVERIFIABLE` |
| "temporada: del 3% de las nuevas altas en 2023 al 28,1% en 2025" | El País | `PARTIAL` (1/4) |
| "en Barcelona, una vivienda media costaba casi 1.100 euros" | El País | `REFUTED` (0/1) |
| "en las zonas con topes los precios han subido un 0,8% durante la vigencia de la norma" | El País | `SUPPORTED` (1/1) |
| "temporada: del 2%-5% de los contratos nuevos antes de 2024 al 24% en la segunda mitad de ese año" | Xataka, quoting Cigna | `REFUTED` (0/2) |
| "anuncios de alquiler −22,2% en la provincia de Barcelona; 462 contactos por anuncio" | Xataka, quoting Fedea | `UNVERIFIABLE` |
| "los pisos alquilados en Barcelona miden de media 71,1 m², un 5,2% menos" | Xataka, quoting Crónica Global | `UNVERIFIABLE` |
| "los contratos de temporada cayeron un 40,2% en 2T2026; en 1T2026, una bajada del 32%" | eldiario.es | `REFUTED` (0/2) |
| "los alquileres de temporada caen un 40% en Catalunya" | eldiario.es (titular) | `SUPPORTED` (1/1) |
| "se han registrado 963 contratos de temporada menos en el conjunto de Catalunya" | eldiario.es | `SUPPORTED` (1/1) |
| "la crecida de precios ha sido de un 2,6% interanual en las zonas tensionadas" | eldiario.es, quoting the Govern | `SUPPORTED` (1/1) |
| "la inflación, que se sitúa en el 3,2%" | eldiario.es, quoting the Govern | `PARTIAL` (1/2) |
| "en Barcelona, la subida es del 0,5%" | eldiario.es, quoting the Govern | `SUPPORTED` (1/1) |
| "en el conjunto de las zonas no tensionadas, ha sido del 11%" | eldiario.es, quoting the Govern | `REFUTED` (0/1) |
| "el precio medio es de 877 euros en Catalunya" | eldiario.es, quoting the Govern | `UNVERIFIABLE` |
| "y de 1.140 en Barcelona" | eldiario.es, quoting the Govern | `REFUTED` (0/1) |
| "el tope ha conseguido que los precios sean entre un 8,9% y un 10,6% menores de lo que habrían sido" | eldiario.es, quoting the Govern | `UNVERIFIABLE` |
| "el precio por m² es 11 € menor en Barcelona; 13 en Girona; 9 en Tarragona y 22 en Lleida" | eldiario.es, quoting the Govern | `UNVERIFIABLE` |
| "en los dos años en vigor, 23.506 contratos más" | eldiario.es, quoting Paneque | `REFUTED` (0/1) |
| "unas 2.000 viviendas más en el mercado" | eldiario.es, quoting Paneque | `UNVERIFIABLE` |
| "el precio medio fue de 877,81 € en Catalunya, +2,7% interanual y ocho euros más que en 1T2024" | Público | `UNVERIFIABLE` |
| "en Barcelona el precio ha caído un 4,4% desde el tope y ahora es de 1.140,9 €" | Público | `SUPPORTED` (2/2) |
| "en las zonas tensionadas las rentas han subido un 0,7%, hasta los 894 €" | Público | `SUPPORTED` (2/2) |
| "en las zonas sin tope las rentas han pasado de 584 a 648,2 € (+11%)" | Público | `UNVERIFIABLE` |
| "el parque de alquiler ha aumentado en 23.512 contratos" | Público, quoting Territorio | `REFUTED` (0/1) |
| "el parque de alquiler supera las 800.000 viviendas" | Público, quoting Territorio | `UNVERIFIABLE` |
| "saldo positivo de 2.512 contratos firmados en 2T2026" | Público | `SUPPORTED` (1/1) |
| "los contratos de temporada han caído un 40,5% en este semestre" | Público | `REFUTED` (0/1) |
| "se han reducido 963 contratos de temporada, el tercer trimestre consecutivo" | Público | `SUPPORTED` (2/2) |
| "45 expedientes por 1,3 millones, 600 inspecciones, 50 inspectores" | Público, quoting Territorio | `UNVERIFIABLE` |
| "el esfuerzo de compra: 33% del salario en Catalunya; 39%→42,2% en Madrid" | Público, quoting Territorio | `UNVERIFIABLE` |
| "el coste de compra por m² subió un 17,6% en Barcelona y un 34,5% en Madrid" | Público, quoting Territorio | `UNVERIFIABLE` |
| "los pisos en venta en Catalunya han aumentado un 18% desde 3T2023" | Público, quoting Territorio | `UNVERIFIABLE` |
| "en Barcelona: 7.845 altas, 7.757 bajas, saldo +88, la cifra más baja en un 2T desde 2019" | ABC | `PARTIAL` (3/4) |
| "los terceros trimestres ya dan saldos negativos: −244 en 2025 y −58 en 2024" | ABC | `SUPPORTED` (3/3) |
| "el incremento interanual es del 2,62% en zonas tensionadas y del 4,14% en las no tensionadas" | ABC, quoting the Govern | `UNVERIFIABLE` |
| "2.600 lanzamientos por impago del alquiler (64,9%, −53,9%); hipotecarios, el 24,24% (−18,3%)" | Europa Press | `SUPPORTED` (5/5) |
| "Cataluña lidera con 921 (el 23%); siguen C. Valenciana (741), Andalucía (616) y Madrid (582)" | Europa Press | `SUPPORTED` (6/6) |
| "por impago del alquiler: C. Valenciana lidera con 513; Cataluña (489), Madrid (454), Andalucía (355)" | Europa Press | `SUPPORTED` (5/5) |
| "3.703 ejecuciones hipotecarias sobre viviendas habituales; 7.141 ejecuciones iniciadas en 2T2026" | Europa Press, citing INE | `UNVERIFIABLE` |
| "140 municipios en marzo… hasta un total de 261 territorios catalanes" | idealista/news | `PARTIAL` (1/2) |
| "el 64% de la oferta de alquiler en Barcelona era temporal a cierre de 2025 (el 34% en marzo de 2024)" | idealista/data | `UNVERIFIABLE` |
| "Barcelona: 23,4 €/m² en febrero de 2026, −2,4% mensual y −1,2% anual" | idealista | `UNVERIFIABLE` |
| "Tarragona: repunte del 15,9% (de 10,1 a 11,7 €/m²)" | idealista | `REFUTED` (0/1) |
| "todas las ciudades presentan rentas más altas que frente a marzo de 2024 (Tarragona +15,9%, Barcelona +12,9%…)" | idealista | `UNVERIFIABLE` |
| "tasa de esfuerzo del 38% en España; 46% en Barcelona y Badalona, 41% en Hospitalet" | idealista | `UNVERIFIABLE` |
| "la demanda se disparó un 57% en Barcelona; 65 familias por cada anuncio" | idealista/data | `UNVERIFIABLE` |
| "2T2026: 4.474 lanzamientos, un 35,7% menos que un año antes" | Moncloa.com | `UNVERIFIABLE` |
| "de los 4.474: 2.244 por LAU (el 50,1%), 1.109 hipotecarios (el 24,78%), 1.121 otras causas" | Moncloa.com | `PARTIAL` (1/3) |
| "los LAU cayeron un 57,7% interanual y los hipotecarios un 8,9%" | Moncloa.com | `UNVERIFIABLE` |
| "Cataluña concentra 983 lanzamientos (el 21,9%); Madrid (778), Andalucía (737), C. Valenciana (629)" | Moncloa.com | `UNVERIFIABLE` |
| "6.886 ejecuciones hipotecarias (−28,6%), Cataluña a la cabeza (2.270)" | Moncloa.com | `UNVERIFIABLE` |
| "2T2026: 26.449 arrendamientos nuevos en Catalunya frente a 29.311 en 2T2024 — 2.862 menos, un −9,8%" | Moncloa.com | `SUPPORTED` (5/5) |
| "el descenso es del 9,3% en las zonas tensionadas, del 1,2% en Barcelona y del 16% en el resto de municipios afectados, con el 10% de las operaciones" | Moncloa.com | `PARTIAL` (2/4) |
| "los nuevos arrendamientos en Barcelona subieron un 6% respecto al mismo periodo de 2025" | Moncloa.com | `SUPPORTED` (3/3) |
| "récord de 17,13 €/m² en Barcelona; la superficie media de los pisos arrendados cae un 5,2%" | Moncloa.com | `UNVERIFIABLE` |
| "dos años y medio después de que Catalunya declarara 302 municipios zona tensionada" | Moncloa.com | `UNVERIFIABLE` |
| "en 2025 se movilizaron 45 millones de euros en built-to-rent en Catalunya (CBRE)" | Moncloa.com | `UNVERIFIABLE` |
| "la oferta temporal cae un 40,5% interanual en 2T2026, tercera caída consecutiva (−65,3% en 4T2025, −32,7% en 1T2026)" | El Mundo | `SUPPORTED` (4/4) |
| "el m² de Barcelona marca récord en 17,13 €/m², tras crecer interanualmente un 3,4%" | El Mundo | `UNVERIFIABLE` |
| "antes de la norma de temporada la oferta temporal se había disparado un 58% y menguaba un 56% la de larga duración (Idealista)" | El Mundo | `UNVERIFIABLE` |
| "2T2026: 877,81 € en Catalunya; 894,05 € en zonas tensionadas; 648,22 € en las no tensionadas" | Catalunya Press, quoting Paneque | `UNVERIFIABLE` |
| "la regulación no ha reducido la oferta: los contratos vigentes crecen +2.512 en 2T y +23.506 desde la declaración, pero la rotación disminuyó" | Metrópoli Abierta | `SUPPORTED` (3/3) |
| "4T2025: récord de 2.230 €/m², +13,1% interanual sobre 2.153 (3T2025) y +3,6% trimestral; máximo anterior 2.101 (1T2008)" | EjePrime | `SUPPORTED` (6/6) |
| "vivienda protegida: 1.201 €/m², un 2,7% más respecto a 2024" | EjePrime | `SUPPORTED` (2/2) |
| "ninguna CCAA cae interanual; sólo Extremadura retrocede −0,3% (trimestral); Madrid 3.902, Baleares 3.809, País Vasco 2.967,1" | EjePrime | `PARTIAL` (7/8) |
| "hasta cinco años: 2.600 €/m² (+12,8%); Santa Eulalia del Río 6.233 y Villarrobledo 634 son los municipios extremos" | EjePrime | `UNVERIFIABLE` |
| "consolida cinco trimestres consecutivos de incrementos interanuales por encima del 10%" | El Boletín | `REFUTED` (0/1) |
| "2T2026: récord de 2.355 €/m², +12,5% interanual y +1,7% trimestral" | El Independiente | `SUPPORTED` (4/4) |
| "seis trimestres consecutivos por encima de 2.000 €/m²" | El Independiente | `SUPPORTED` (1/1) |
| "el valor tasado ha aumentado de media un 13,2% en el primer semestre" | El Independiente | `SUPPORTED` (1/1) |
| "vivienda protegida: 1.247 €/m², un 5% más interanual (y +2% trimestral)" | Expansión, El Independiente | `SUPPORTED` (3/3) |
| "más de cinco años: 2.342,5 €/m² (+12,5%); hasta cinco años: 2.736,6 €/m² (+12,1%)" | El Independiente | `UNVERIFIABLE` |
| "en las capitales tensionadas el precio crece por debajo del 12,5% (Pamplona 5,2% … Lleida 9,9%)" | Expansión | `UNVERIFIABLE` |
| "177.112 tasaciones para calcular los precios" | Expansión | `UNVERIFIABLE` |
| "1T2026: récord de 2.315,7 €/m², +13,9% interanual, +3,8% trimestral; el 2.230 de 2025 queda segundo" | Deia | `SUPPORTED` (4/4) |
| "la vivienda encadena cinco trimestres consecutivos por encima de 2.000 €/m²" | Deia | `SUPPORTED` (1/1) |
| "hasta cinco años: +3,4% trimestral, hasta 2.303,8 €/m² (+13,8%)" | Deia | `UNVERIFIABLE` |
| "Canarias 2.233,7 €/m² (+13,6%); España 2.315,7 (+13,9%)" | ISTAC | `SUPPORTED` (4/4) |
| "Cataluña 2.748,7, Andalucía 2.315,7, Canarias 2.233,7, Ceuta y Melilla 2.161,6; subidas 17,4/17,2/16,4/15,6/15,4%; Extremadura única bajo 1.000 (970,5)" | Aquí Mi Casa | `PARTIAL` (10/11) |
| "IRAV de octubre de 2026: 2,57% interanual, más que el 2,54% de septiembre y máximo de la serie" | idealista/news | `SUPPORTED` (4/4) |
| "el IRAV acumula 17 meses consecutivos por encima del 2%" | idealista/news | `SUPPORTED` (1/1) |
| "en 2026 [el IRAV] se ha mantenido siempre por debajo del IPC, y es más estable que él" | Alquigest | `SUPPORTED` (6/6) |
| "Estos son los valores del IRAV publicados en 2026, junto al IPC general del mismo mes" — las dos columnas, diez filas | Alquigest | `SUPPORTED` (20/20) |
| "el IPC de octubre se situó en el 4,9% … a dos decimales, 4,90%" | OCU | `PARTIAL` (1/2) |
| "el IRAV de octubre se fijó en el 2,57%" | OCU | `SUPPORTED` (1/1) |
| "el inquilino medio dedica el 50% de su sueldo al alquiler; en Barcelona, el 76%" | La Vanguardia (Fotocasa) | `UNVERIFIABLE` |
| "el esfuerzo de las familias para comprar un piso en Catalunya se ha mantenido estable" | Público, quoting the Govern | `SUPPORTED` (3/3) |
| "el 71,9% de los catalanes encuestados (75,8% en Barcelona) dedica más del 30% a hipoteca o alquiler" | La Vanguardia (Cofidis) | `UNVERIFIABLE` |
| "gráfico que compara los valores mensuales del IRAV y del IPC entre febrero y octubre de 2026" | OCU | `REFUTED` (0/2) |
| "900 € al mes: el 4,9% son 44,10 €, el IRAV 23,13 € (923,13 €/mes), el tope del 2% son 18 €" | gibobs | `SUPPORTED` (6/6) |
| "el IPC de septiembre es del 4,9% y el IRAV, del 2,54% — los últimos datos publicados" | calculalo.net | `SUPPORTED` (2/2) |
| "la inflación se mantiene alta, con un 4,9% en octubre" | idealista/news | `SUPPORTED` (2/2) |

What that pass actually established:

- **Both daily rates are right and they are not comparable.** 67 al día is
  24.540 over 365 calendar days; 44,5 al día is 4.005 over a 90-day quarter.
  Every outlet quoting one against the other is comparing an annual rate with
  a quarterly rate, and the −45,4% is a 1T-vs-1T comparison, not evidence
  about the year.
- **A national headline number is wrong.** Forbes' headline says 25.540 while
  its own body and the pinned series say 24.540 — the −11% change in the same
  headline is correct, so the error is the level, not the direction. This is
  the failure mode the audit is built to catch: a plausible number, one digit
  away, propagated by syndication.
- **The policy's own counterfactual now sits beside the claim it bears on.**
  The Generalitat's −3,7% / −3,3% / −6,4% reproduces (three for three) and the
  register DiD on the same source gives −6,83% (t −12,87), −5,73% with comarca
  fixed effects and −7,56% on a balanced panel — about twice the published fall.
  Three specifications of one estimator do not refute a different estimand in a
  different window, and they are not allowed to: the contrast is printed and the
  verdict — `SUPPORTED`, arithmetic only — does not move. What it does establish
  is that the causal half of that sentence now has a measurement in this repo,
  with its own verdict: `DIRECTIONAL_ONLY`, because one treated CCAA cannot
  price its own SE.
- **The ZMRT national figures are not yet auditable here, and the register's
  Catalan leg is confirmed.** The pinned register holds 271 municipios in one
  CCAA, which reproduces the Catalan figure exactly; the national totals need
  the 7 BOE resolutions in `make fetch`. The quoted paragraph is also
  internally inconsistent — 271/310 is 87,4%, and the 89% implies 304, the
  figure other outlets give for April 2026.
- **"Lanzamientos" is not "desahucios de vivienda habitual".** The CGPJ series
  counts eviction acts across all property types, which the caveats record on
  every eviction claim regardless of verdict.

### The second pass: a number can be arithmetically right and still wrong as a description

The 94% that everyone repeats is the asking price on a portal, over ten years,
nominal. It reproduces exactly — 13,54/6,97 = 94,3%. Set beside the paid-rent
series the same window supports:

| Measure | 2015 → 2024 | Source |
| --- | --- | --- |
| Asking price, nominal (to Feb 2025) | +94,3% | Fotocasa index |
| Contract rent, nominal | +42,0% | SERPAVI, median province |
| Contract rent, real (IPC-deflated) | +15,0% | SERPAVI + national IPC |
| National CPI 2015 → 2025 | +26,8% | IPC |

So the headline is 2,2× the increase in rents actually paid, and the real
increase in paid rents is a sixth of it (15,0% against 94,3%). None of that is a refutation: the
verdict stays `SUPPORTED` because the sentence is true of the series it uses.
The contrast is the audit's actual output — "correct about asking prices" and
"describes the rental market" are different claims, and a headline cannot
borrow the credibility of the second while measuring the first.

The Banco de España's tax-based series (DO 2432) is the useful counterweight:
+28,5% nominal and +10,8% real for 2015–2022. Our pinned contract-rent series
gives +26,3% and +8,9% on the same window — about 2 points apart, which is
close enough to be reassuring and not close enough to be the same series. That
record stays `UNVERIFIABLE`, because the AEAT microdata behind it is not
pinned here; the contrast is recorded as corroboration, explicitly not as
verification.

### The third pass: both sides of the rent-cap argument cite the same register correctly

The two claims above are the same debate from opposite sides, and both rest on
one source — the Incasòl deposit register, which this repo pins
(`catalonia_rent_control.parquet`). Both numbers reproduce:

| Claimed | Pinned |
| --- | --- |
| Catalonia −3,3% (1T→4T 2024) | −3,215% |
| ZMRT zones −3,7% (140 municipios) | −3,655% |
| Barcelona city −6,4% | −6,378% |
| 27.716 contracts in 1T2025, −19,7% | 27.748, −19,56% |
| Province of Barcelona −21,59%, 20.259 contracts | −21,58%, 20.259 |
| Seasonal contracts 2.242 → 3.417 (+52%) | 2.242 → 3.417 (+52,4%) |

So the argument is not about arithmetic, and an audit that stopped at "both
sides are right" would be useless. Three things sit behind the numbers:

1. **The causal verb is the untested part.** "Ha provocado una rebaja" needs a
   counterfactual. Our own evaluation of that policy reaches `DIRECTIONAL_ONLY`
   on one treated CCAA (`docs/explorations/zmrt_national.md`) — the magnitude is
   real, the attribution is not established here.
2. **The baseline carries the story.** Q4-vs-Q1 of the same year is defensible
   (the cap took effect on 16 March 2024), but it starts from a +6,9%
   year-on-year trend. The fall is not purely an artefact — 4T2024 is 1,6%
   below 4T2023 — yet "gives back part of a rise" and "rents are falling" are
   different sentences, and a year later the same register shows −4,7% yoy.
3. **The seasonal series is the one the register can settle outright.** The
   agency wire's figures reproduce exactly — 2.242 seasonal contracts in 1T2024
   and 3.417 in 1T2025, +52,4% against a stated +52% — and so does the rent pair
   (−4,70% against −4,67% in Catalonia, −8,91% against −8,9% in Barcelona city).
   That matters because the seasonal channel is where the causal argument lives:
   if the cap pushed lets into temporary contracts, this column is the evidence,
   and it is pinned.
4. **One number cannot be checked at all, and it is the government's.** The
   3.112 "contratos vigentes" the wire reports from the Generalitat are a stock;
   this register counts new deposits, so it holds no equivalent. That is the
   number the official reading rests on, and the audit can only say so.
5. **One superlative is wrong.** "El peor dato desde verano de 2010" does not
   hold: 2024Q3 already had fewer contracts (27.098), and 2020Q2 fewer still.
   It is the worst *first quarter* in the series. The claim's own side wins the
   arithmetic and overreaches in the adjective.

That is the pattern worth keeping: a correct number, a defensible baseline, and
a superlative that a pinned series refuses.

## What the pinned data can decide

`python scripts/audit_external_claims.py --coverage` prints this surface from
`SOURCES` in the script, which is the authority; the table is a summary, and a
test fails if a series is declared there and missing here, or declared and used
by no claim — a series with no claim is a promise, not a capability.

| Series | Settles | Cannot settle |
| --- | --- | --- |
| `desahucios` (CGPJ lanzamientos) | levels, shares and like-period changes by province, and aggregations to CCAA via `dim_territorio` (totals, cause splits, rankings) | tenure composition, court-days denominators, causes, and the INE's separate statistic of foreclosure proceedings started |
| `serpavi` (contract rents) | provincial mean rent per m², nominal and IPC-deflated | asking prices, stock in force, a single municipality |
| `ipc` (CPI, national and per CCAA, annual) | deflating a nominal series; inflation between calendar years | a quarterly or monthly index, so point-to-point rates inside a year; any sub-CCAA deflator |
| `incasol` (deposit register) | new-deposit counts and contract-weighted rent by Catalan municipality and quarter | the stock of tenancies in force; causal attribution |
| `incasol_saldos` (deposit balances) | net registry flows — entries minus cancellations — for Barcelona city and Catalonia, by quarter and cumulative windows | a stock of tenancies in force (the workbooks publish flows, never a level); linking a filing to a contract |
| `zmrt` (ZMRT register) | which Catalan municipality was a tourist-rental zone in which quarter | national totals until the seven BOE resolutions are fetched |
| `did` (this repo's own estimate) | the Catalan cap's ATT under three specifications | a causal *verdict* while one CCAA is treated — `DIRECTIONAL_ONLY`, so it is a contrast and never a claim's verdict |
| `tasaciones` (bank valuations) | mean valuation €/m² by province, CCAA and year, as levels and rates of change — the purchase-side series the marts pin | transaction prices (a valuation is an appraisal), asking prices or listings, mortgage effort (no incomes, no rates), or the province of Madrid (no P28 rows in the pinned series) |
| `tasado` (bank valuations, quarterly) | quarterly mean valuation €/m² of free and protected housing by province, CCAA and nationally — levels, year-on-year and quarter-on-quarter rates, series maxima | transaction prices, the age split of the free regime or municipal values (separate VDP006 tables), Madrid as a province (no P28 rows), or a quarter the Ministry left unpublished |
| `renta_hogar` (household income) | net household income by municipality, 2015→2024 (INE ADRH): the denominator of an effort ratio, and municipal income gaps | income for 2025 or 2026 (the atlas lags the register by two years), household counts per municipality, or wealth |
| `ipc_mensual` (monthly CPI) | monthly index levels for the nation and every CCAA, 2002→2026-10: a month's annual rate, the accumulated change between two months, a quarter's mean | core inflation or the IRAV's adjusted mean, anything below CCAA level, or an unpublished month |
| `irav` (rent-update reference index) | the monthly national IRAV (INE 72975): a month's rate, series maxima and minima, consecutive-run counts — the ceiling the rent-update law applies | sub-national values, projections, the Serpavi reference price, or the legal cap itself |

The `cannot` column is the part that makes this a service rather than a
scoreboard: it is a list of sentences the audit will refuse to grade, chosen
before the claims arrive.

### The fourth pass: the register read forward, and a superlative pointing the wrong way

The El Liberal piece of 2026-10-01 is the first claim audited here from *after*
the register's own 2025 close, and it is arithmetic on the same Incasòl deposits
this repo pins — so every number in it is decidable. They reproduce: 108.057
contracts in 2025 and 167.842 in 2021, exactly; −35,62% against a stated −35,6%;
59.785 contracts lost against "casi 60.000"; and the annual superlative holds,
because no year from 2010 to 2025 sits below 108.057 (2009 itself was lower).

The quarterly follow-up is where it breaks. "En el primer trimestre de 2026 se
registraron 28.079 contratos, 331 más que en el mismo periodo de 2025, un
aumento del 1,2%" is exact — 27.748 + 331, and +1,19%. But the sentence after it
calls that quarter "la segunda peor cifra trimestral desde 2011, solo por detrás
de la registrada en el primer trimestre de 2025". Seven quarters since 2011 are
below 28.079, and 1T2026 is the **best** quarter since 2024Q2. The same piece
that gets four figures exactly right describes a rebound as the second-worst
quarter in fifteen years.

That is the same failure mode as the idealista superlative, in the opposite
direction, and it is the argument for auditing rather than trusting: a
publication can be reliable at arithmetic, right about its own series, and still
tell the reader that a rise is a fall.

The contrast beside it is the one the headline does not make: between 2021 and
2023, before any price cap, the register had already lost 20,8% of its contracts.
The decline the piece attributes to the cap began two years earlier, which makes
the cap a candidate explanation for the last stretch rather than for the
collapse.

### The fifth pass: one article, every sentence, and the series both sides are missing

The Xataka piece of November 2026 is the first claim audited here as a whole
article rather than a headline: four records from one URL, covering the piece's
own figures and the Generalitat counter-argument it quotes. It is also the
first claim that reads the register *forward* to 2026Q2, the newest pinned
quarter.

The rent sentence shows why a window is part of a claim. "Ha caído un 4,4%
desde marzo de 2024" carries no end date, and the end date decides the number:
at 2025Q3 the same measure gives −3,39%, at 2025Q2 −4,86%, at 2026Q2 −4,41%. The
sentence next to it — "ahora rondaría los 1.140 euros al mes" — is what makes it
auditable: only 2026Q2's level (1.140,89 €) rounds to 1.140, so the piece's own
prose pins its window, and the 4,4% reproduces exactly. A sentence that had
omitted the level would have stayed a window among windows.

The tensioned/not-tensioned split is half right. "+0,7% en los municipios
tensionados" reproduces to the decimal (+0,71%) — but only if "tensionados"
counts both ZMRT waves, the 140 municipios capped from 2024Q2 and the 131 from
2024Q4, the 271 the register pins. "+11% en los que quedan fuera" does not
reproduce under any measure tried: the pinned answer is +13,81% weighted by
contracts, and no weighting or end-quarter tried gets below +11,96%. The
direction of the contrast survives — outside the cap rents rise more than
inside it — but the gap is bigger than the piece prints.

And the sentence the whole debate turns on — whether the stock of active
tenancies is shrinking — is the one this repo cannot grade. The piece says
Barcelona's active long-duration contracts grew from ~206.400 to ~212.400; the
Generalitat's counter-argument it quotes says Catalonia holds more than 850.000,
a historic maximum. Neither level is decidable here: the pinned Incasòl
workbooks publish flows, never a stock. What the flows do say, pinned beside the
first claim, is a Barcelona net balance of +3.251 contracts over the claim's own
window — positive, so "grows more slowly" fits better than "shrinks", and about
half the claimed increase, which is the distance between a registry flow and a
tenancy stock. Meanwhile the counter-argument's flows reproduce exactly:
26.449 habitual contracts signed in 2026Q2, 23.937 extinguished, +2.512.

So both sides of the Catalan rent debate cite the same register correctly where
the register speaks, and both rest their case where it is silent.

### The sixth pass: the register's own headline finding, and the numbers it cannot give back

The El Economista piece of April 2026 carries the register's own headline
finding — the first quarterly fall in seasonal lets since the cap — and it
reproduces exactly: −1.233 (1.486 entries, 2.719 cancellations), and no quarter
of the pinned seasonal series (2023Q1 onward) is negative before it, so "first
since the cap" holds against a longer window than the claim needs. The piece
attributes the fall to the seasonal-let regulation approved on 18 December
2025; the saldo belongs to the quarter ending 31 December, thirteen of whose
thirteen weeks precede the norm — and the composition points the same way: the
fall is in entries (1.486 against 5.072 the previous quarter), not in
cancellations. The attribution is the Government's to argue; the number and
the superlative are the register's, and both hold.

The habitual balance beside it also reproduces exactly: +1.882 in Catalonia for
4T2025, +1.495 of it in tensioned municipios, the remaining +387 outside the
cap. The one thing to watch is a single word: the sentence says contracts "en
vigor" kept growing. A positive register balance is a flow, not a stock in
force — the register does not cover every tenancy — so the numbers are
measurement and "en vigor" is reading.

The rent split at this vintage is two-thirds right: −2,7% in Barcelona
(−2,73% pinned) and +1,6% in the tensioned zones (+1,61%) both reproduce. The
+9,4% "sin tope" does not: the register gives +12,45% in the same window. That
is the same hole, in the same direction, as the 11% in the Xataka piece at the
2026Q2 vintage (+13,81% pinned): across two data vintages, the uncapped-zone
figure the Generalitat publishes sits ~3 points below what its own register
yields when weighted by contracts. The audit does not know their construction;
it can only pin that the two disagree, consistently.

And two numbers in the piece are honestly beyond the pin. The 884,19 € mean
rent for 4T2025 needs the unsuppressed aggregate the Generalitat publishes:
the pinned register suppresses rent for small municipios (791 contracts in 627
municipios that quarter), and the published-only mean is 891,69 € — the claim
closes only if the suppressed contracts average ~636 €, plausible for the
smallest towns but not measured here. The 4,1% accumulated Catalan inflation is
a point-to-point quarterly rate, and the repo pins only annual CPI, which
brackets it without settling it: +2,44% between the 2024 and 2025 averages,
+5,35% between 2023 and 2025.

### The seventh pass: the same release through two outlets, and what a scope is worth

The El País piece of 2025-06-17 covers the same Generalitat release as the EFE
wire already audited, and reading them together is what makes the findings
visible. Barcelona reproduces completely: −8,91% of rent, 1.087,22 € that rounds
to the printed 1.087, and 9.825 → 7.615 contracts (−22,49% against a printed
−22,5%) — the last two numbers EFE never gave.

The tensioned aggregate reproduces two of three. The rent (−4,92% against
−4,9%) and the contracts (−20,93% against −21%) are exact; the level is not.
The register gives 866,80 €, which rounds to 867 — the printed «866» truncates
instead of rounding. The gap (0,80 €, 0,09%) is trivial and still a mismatch:
the audit grades what the sentence says, and suppression cannot explain it
(the two unpublished municipios of wave 1 hold 8 contracts, which would need to
average ≤225 € to move the mean to 866,5).

The interesting number is the 56% seasonal-let growth. EFE reported the same
release as +52% for Catalonia, and the register pins +52,41% — but El País
writes 56%, and 56 is exactly what the *tensioned* municipios grew: 2.040 →
3.188, +56,27%. The sentence never states its scope, and the article's frame
is all of Catalonia, so the reader assumes the regional figure — which is
4 points lower and was reported as such by the other outlet the same day. The
verdict is PARTIAL: one scope reproduces, the scope the reader would assume
does not. A percentage without a subject is half a number.

And the closing figure — 3.112 contratos vigentes, the Govern's counter-argument
that the tenancy stock is not shrinking — is the same number, from the same
release, that EFE printed and this audit already names undecidable. Two
outlets, one missing series: the flow side of that debate is fully pinned here,
and its stock side rests, twice, on data nobody has published in a form this
repo can check.

### The eighth pass: the two-year retrospective, and the audit's first REFUTED

The El País retrospective of March 2026 is the first piece where a sentence
fails outright. "En Barcelona, una vivienda media costaba casi 1.100 euros" —
against the vintage the piece itself declares (3T2025), the mean new-contract
rent in Barcelona was 1.153,11 €, five percent *above* the "casi 1.100" it had
already passed. The level that fits the sentence is 1T2025's 1.087,22 € — the
figure El País itself published in June 2025. The sentence reads as a number
carried forward from the previous year's coverage, not as the data it cites:
the audit's first `REFUTED`.

The temporada share beside it is the most instructive scope failure so far.
"Del 3% de las nuevas altas en 2023 al 28,1% en 2025": the 28,1% exists, but
only as Barcelona city in 3T2025 — the piece's own declared vintage, quoted
without saying either the city or the quarter — while Catalonia's 2025 closed
at 10,85%. The 3% of 2023 reproduces under no reading of the register the
sentence cites as its source: Catalonia 6,56%, Barcelona 13,37% (its lowest
quarter, 7,11%), the uncapped zones 4,82%. Its plausible origin is the
portal-based estimate ("del 2%-5% antes de 2024", Cigna via Xataka), not the
Incasòl. And the endpoint is the year's *peak*: by 4T2025 the Barcelona share
had fallen to 13,95%, the seasonal-let norm's first effect, which the piece
dates after its vintage.

The capped-zone figure in the same piece is the counterpoint: +0,8% "durante la
vigencia de esa norma" reproduces (+0,78% over both ZMRT waves, cap-in-force to
the declared vintage), below the pinned annual Catalan inflation (+2,44%), and
matches Xataka's +0,7% read forward to 2026Q2 — the same Generalitat
construction at three vintages. When the number comes from the register, it
reproduces; the failures in this piece are the numbers that came from
somewhere else.

### The ninth pass: closing the article, and the estimate the 3% descends from

The Xataka piece is now fully audited — seven records, one per assertion — and
its remaining numbers close the loop on where El País's «3%» came from. Cigna's
"del 2%-5% de los contratos nuevos antes de 2024 al 24% en la segunda mitad de
ese año" fails both endpoints from the register the phrase itself invokes:
2023 was 13,37% (its lowest quarter, 7,11%), and H2-2024 was 25,88% (25,47% and
26,26% by quarter). The direction is right — the share did explode — but both
numbers sit 2 and 9 points from the register, and this is the estimate whose
baseline El País printed as «3%». The register contradicts Cigna's floor even
more clearly than El País's echo.

The Fedea study beside it cannot be graded — portal listings and contacts have
no pinned series — but the register answers in the study's own window and
province: new deposits fell −24,08% (25.834 → 19.612) against the study's
−22,2% of listings. Different series, same direction, same magnitude.

And the 71,1 m² of Barcelona's rented floors names the column whose absence
runs through this whole debate: without surface, the register cannot say
whether −4,4% of monthly rent is cheaper housing or smaller homes. The
arithmetic of the piece's own two numbers — monthly −4,4%, surface −5,2% —
implies rent per m² rose ~0,9% while the headline said rents fell. The article
admits this itself; what the audit adds is that the series which would settle
it, floor size of new contracts, is published by nobody this repo pins.

### The tenth pass: the law's first live quarter, and a sentence that changes frame halfway

The eldiario piece of 2 November 2026 covers the same Incasòl release as the
Xataka piece — the 2T2026 quarter, the newest pinned — but from the Govern's
own presentation, and it is the first coverage audited here where the
seasonal-let law (18 December 2025) has a full quarter inside the claim's
window. Thirteen records, one per assertion; it is also the first piece with
no `PARTIAL`: everything the register decides, it decides outright.

The seasonal fall is real and the decimals don't reproduce. The register gives
−40,48% for 2T2026 (3.177 → 1.891 deposits) and −32,69% for 1T2026 — the
piece prints −40,2% and −32%, both failing at the precision they were printed
with, both in the same direction. The piece's own headline («un 40%») passes at
its precision: the same measurement, three precisions, three outcomes. The
composition pins the attribution the piece makes — «efectos visibles ya en el
primer trimestre»: the series peaked in 3T2025 (5.072 altas) and its first
negative saldo is 4T2025, a quarter whose thirteen weeks precede the norm, so
the decline started before the law existed. The 963 «contratos de temporada
menos» is the quarter's net saldo (1.891 − 2.854), the same convention the
EFE wire's 1.233 set.

The interanual frame is where the piece is strongest and weakest at once. The
tensioned +2,6% reproduces to the decimal (+2,60%) — the first time the
Generalitat's tensioned figure reproduces interanually rather than over the
cap window — and Barcelona's +0,5% reproduces too (+0,47%). That second one
is the finding hiding in a rounding: every previously audited window had
Barcelona falling (−6,4%, −8,9%, −2,7%, −4,4%); in the 2T2026 interanual the
rent on new contracts rises again. But the «+11%» for the uncapped zones
fails by 5,65 points in the sentence's own frame — the register gives +5,35%
interanual — and matches no cap window either (+12,45% to 4T2025, +13,81% to
2T2026). It is the Govern's own cap-window «sin tope» figure, the same 11%
Xataka printed for «los que quedan fuera», grafted into an interanual
sentence: the third vintage of the systematic sin-tope gap, and the first
where the frame itself is inconsistent inside one sentence.

The anniversary saldo misses by three contracts: Paneque's 23.506 over «los
dos años en vigor» against the workbook's own sum of 23.503 (2T2024–2T2026,
the nine quarters fully in force). Direction and order are exact; an exact
integer from a discrete series gets tolerance 0, so it fails — with the
plausible origin (a slightly revised extract) recorded rather than assumed.
The «2.000 viviendas más» beside it is the recurring stock claim: the flow
side is now pinned over the claim's own window (+23.503), and the stock side
is published by nobody, again.

And the levels close the pass with the two familiar failure modes at once: the
877 € Catalan mean is uncomputable (suppression: it needs the 781 suppressed
contracts to average ~619 €, below the published median but plausible), while
the «1.140 en Barcelona» truncates a register that gives 1.140,89 — and the
verb decides: Xataka's «rondaría los 1.140» passed because «rondar» admits
the 0,89 €, eldiario's «es de» does not. Same quarter, same register, two
outlets, two verdicts. The Govern's counterfactual (rents 8,9%–10,6% lower
than they would have been) is printed beside this repo's DiD on the same
register (−6,83%, −5,73%, −7,56% — `DIRECTIONAL_ONLY`), and the four
province €/m² figures name the two missing inputs at once: a counterfactual
model nobody pins and the surface column nobody publishes.

### The eleventh pass: the same release through a second outlet, and the sin-tope gap closes as an aggregation difference

The Público piece of 2 November 2026 covers the same Govern presentation as
the eldiario piece, thirteen more records — and reading the two together is
what resolves the puzzles the first one left. Where three outlets disagree,
the register arbitrates; where the Govern's own aggregate is unprintable, the
audit now says so with the numbers it can print.

The 877 was a truncation: the Govern's figure is 877,81 €, which rounds to
878 — what Público's own subtitle prints — and eldiario's «877» failed even
as rounding. The levels this outlet prints are the careful ones: Barcelona
−4,4% and 1.140,9 € both reproduce to the decimal they print, the
tensioned +0,7% and 894 € both reproduce — the same Generalitat
construction as Xataka's +0,7% and El País's +0,8%, at its cleanest. And
the sin-tope pattern closes: Público prints the levels behind the +11%
(584 → 648,2 € over the cap window) — internally consistent arithmetic
(+10,99%) on the Govern's unsuppressed aggregate, which this repo cannot
print (the uncapped zones are where the register suppresses most: 708
contracts in 2T2026). Over the same window the pinned published-only series
gives 577,17 → 656,87 €, +13,81%. So the three «sin tope» prints (+9,4%,
+11%, +11%) were never arithmetic errors: they are a systematically
lower-growth aggregate whose inputs nobody publishes — and eldiario's version
of the 11% remains the one that fails hardest, because it grafted a
cap-window figure into an interanual sentence where the register gives
+5,35%.

The two-year saldo now has three numbers for one quantity: eldiario's
23.506, Público's 23.512, and the workbook's own 23.503. The two outlets —
same day, same presentation — disagree with each other by six, and both
fail at tolerance 0, with the revised-extract explanation recorded as
plausible, not proven. Beside it, the stock claim inflates: «supera las
800.000 viviendas» is the fourth unprintable park figure, and the second
from the Govern itself in the same month (Xataka carried «más de
850.000, máximo histórico»): the flow side is pinned to the contract, the
stock side moves by 50.000 between press conferences and is published by
nobody in auditable form.

The temporada numbers split the same way eldiario's did, one window off:
the 40,5% is the quarterly fall (−40,48%) printed against a semester frame
where the register gives −36,44% (6.594 → 4.191); the 963 saldo and the
«tercer trimestre consecutivo» both reproduce exactly (4T2025, 1T2026 and
2T2026 are the only negative quarters the pinned series has). And the
enforcement and purchase paragraphs name their own missing inputs: dossiers,
inspectors and inspections are administrative series nobody pins; mortgage
effort needs incomes and rates no mart holds; the «coste de compra» is the
Govern's transaction series — the valuation series the marts do pin
answers in the claim's own window and province (+19,05% for Barcelona's
libre tasación, 2024→2026, against the cited 17,6%, with Madrid existing
only at CCAA level) — and listings are the same carencia the Fedea record
already named. That series (`tasaciones`) is now declared in the surface,
so the purchase-side refusal is a stated capability, not an ad-hoc one.

## What the passes establish

The heading counts nothing on purpose: it said «eleven» for twenty
passes, and a number in a title is a claim the prose cannot keep. The number
of passes is a fact about the file, so a test reads the section headings and
refuses a gap or a repeat — and a title that names a count again.

One hundred and eight claims from thirty-two pieces, read across outlets, sort into a
pattern — and the pattern, not any single verdict, is the audit's product.
Two releases were covered by more than one outlet — the 2025 one-year
balance by EFE and El País, the 2T2026 analysis by eight — and those are the
ones that show the service working: the same numbers, printed by different
outlets, sometimes reproduce and sometimes do not, and the difference is
never ideology — it is precision, window and scope.

**How published housing claims fail, in order of frequency:**

1. **Precision.** The register's 866,80 € rounds to 867; El País's «866»
   truncates, and fails inside an otherwise-reproducing record. The same
   1.140,89 € passes as «rondaría los 1.140» (Xataka) and fails as «es de
   1.140» (eldiario) — the verb is part of the arithmetic. The Govern's
   877,81 € rounds to 878, which Público's subtitle prints and eldiario's
   «877» does not. And the same −40,48% passes as «un 40%» (headline) and
   fails as «40,2%» (body) in one eldiario piece.
2. **Window and frame slips.** Público's 40,5% is the quarterly fall printed
   against a semester frame (the semester pins at −36,44%). El País's «3%»
   descends from a portal-based estimate, not the register its sentence
   invokes. eldiario's «+11%» is the Govern's cap-window figure grafted into
   an interanual sentence that pins at +5,35%. A number without its window
   is half a number; a number with the wrong window is a wrong number.
3. **Scope omission.** «Los contratos de temporada han crecido un 56%» is
   the tensioned municipios (+56,27%) read as Catalonia (+52,41%); the
   «28,1%» is Barcelona in 3T2025 read as the year. A percentage without a
   subject is the other half of the same failure.
4. **Superlatives.** «El peor dato desde verano de 2010» (it is the worst
   *first* quarter); «la segunda peor cifra trimestral desde 2011» describing
   the best quarter since 2024Q2. The one superlative that holds — «el primer
   descenso desde el tope» — holds against a longer window than the claim
   needed, which is why the audit bothers: superlatives are checkable.
5. **Flow read as stock.** Four park claims now sit in the ledger — 3.112
   «vigentes» (one claim, printed by two outlets), 206.400→212.400, «unas
   2.000 viviendas más», «supera las 800.000» — and none is computable from
   any published workbook, because the register publishes flows. The Govern's
   own figures in one month span 850.000 (Xataka, quoting its
   counter-argument) and 800.000 (Público): 50.000 homes apart, neither
   published in auditable form. Every flow beside them pins: +2.512, −963,
   −1.233, +23.503.
6. **The unsuppressed aggregate.** The Govern's own levels — 877,81 €, 584 €,
   648,2 € — and its «sin tope» rates (+9,4%, +11%, +11%) are internally
   consistent arithmetic on aggregates that include the municipios whose
   rents the published register suppresses. They are not errors; they are
   unprintable here, and over the same windows the published-only series
   gives +12,45% and +13,81%. The gap is aggregation, and only the Govern can
   close it — by publishing the unsuppressed numbers it quotes.
7. **Counterfactuals.** «Entre un 8,9% y un 10,6% menor de lo que habrían
   sido sin la ley» is never gradable, and the audit prints this repo's own
   DiD beside it (−6,83%, −5,73%, −7,56%, `DIRECTIONAL_ONLY`) without
   letting either number borrow the other's authority.

**What always reproduces: the register itself, quoted from both sides of
the debate.** The Government's balance (−3,7% / −3,3% / −6,4%) reproduces
to 0,1pp and so does the opposition outlet's contract fall; EFE's +52%
seasonal growth is exact and so is the Govern saldo convention it grew
from; the «primer descenso» superlative survives its check. Where the
pinned data speaks, both sides of the Catalan rent argument are
arithmetically right — which is itself the finding the debate does not
want: the argument lives entirely on the numbers nobody publishes.

**Per piece** — each row is one audited article; the tallies are pinned by
test to the artifact, so a record that changes verdict must be re-narrated
here:

| Piece | Records | Verdicts |
| --- | --- | --- |
| Antena 3, 2026-09 (CGPJ 2025 y 1T2026) | 2 | `SUPPORTED` ×2 |
| Electomanía, 2026 (desahucios 2025) | 1 | `SUPPORTED` |
| Forbes España, 2026-01 (desahucios 2025) | 1 | `PARTIAL` |
| Filtrent, 2026 (escala ZMRT nacional) | 1 | `UNVERIFIABLE` |
| Fotocasa, 2025 (índice acumulado) | 1 | `SUPPORTED` |
| Banco de España, DO 2432 (2015–2022) | 1 | `UNVERIFIABLE` |
| idealista/news, 2025-03 (balance a un año) | 1 | `SUPPORTED` |
| idealista/news, 2025-06 (1T2025) | 1 | `PARTIAL` |
| EFE, 2025-06-17 (balance a un año) | 1 | `SUPPORTED` |
| El País, 2025-06-17 (el mismo balance) | 5 | `SUPPORTED` ×2, `PARTIAL` ×2, `UNVERIFIABLE` |
| El Economista, 2026-04 (4T2025) | 6 | `SUPPORTED` ×4, `PARTIAL`, `UNVERIFIABLE` |
| El País, 2026-03-16 (retrospectiva a dos años) | 3 | `SUPPORTED`, `PARTIAL`, `REFUTED` |
| Xataka Magnet, 2026-11 (2T2026) | 7 | `SUPPORTED` ×2, `PARTIAL`, `UNVERIFIABLE` ×3, `REFUTED` |
| eldiario.es, 2026-11-02 (2T2026) | 13 | `SUPPORTED` ×4, `PARTIAL`, `REFUTED` ×4, `UNVERIFIABLE` ×4 |
| Público, 2026-11-02 (2T2026) | 14 | `SUPPORTED` ×5, `REFUTED` ×2, `UNVERIFIABLE` ×7 |
| ABC, 2026-11-02 (2T2026) | 3 | `SUPPORTED`, `PARTIAL`, `UNVERIFIABLE` |
| Europa Press, 2026-09-24 (CGPJ 1T2026) | 4 | `SUPPORTED` ×3, `UNVERIFIABLE` |
| idealista/news, 2026-03-16 (dos años del tope) | 7 | `PARTIAL`, `REFUTED`, `UNVERIFIABLE` ×5 |
| Moncloa.com, 2026-10-16 (CGPJ 2T2026) | 5 | `PARTIAL`, `UNVERIFIABLE` ×4 |
| Moncloa.com, 2026-11-03 (Incasòl 2T2026, «zona record») | 6 | `SUPPORTED` ×2, `PARTIAL`, `UNVERIFIABLE` ×3 |
| El Mundo, 2026-11-02 (Incasòl 2T2026, «doble fenómeno») | 3 | `SUPPORTED`, `UNVERIFIABLE` ×2 |
| Catalunya Press, 2026-11-02 (el extracto del Govern a dos decimales) | 1 | `UNVERIFIABLE` |
| Metrópoli Abierta, 2026-11-02 (el récord del m² de Barcelona) | 1 | `SUPPORTED` |
| EjePrime, 2026-02 (MIVAU valor tasado 4T2025) | 4 | `SUPPORTED` ×2, `PARTIAL`, `UNVERIFIABLE` |
| El Boletín, 2026-02 (el mismo release) | 1 | `REFUTED` |
| El Independiente, 2026-09-17 (MIVAU valor tasado 2T2026) | 4 | `SUPPORTED` ×3, `UNVERIFIABLE` |
| Expansión, 2026-09-17 (el mismo release) | 3 | `SUPPORTED`, `UNVERIFIABLE` ×2 |
| Deia, 2026-05-28 (MIVAU valor tasado 1T2026) | 3 | `SUPPORTED` ×2, `UNVERIFIABLE` |
| ISTAC, 2026-05 (MIVAU valor tasado 1T2026) | 1 | `SUPPORTED` |
| Aquí Mi Casa, 2026-06 (el mismo release) | 1 | `PARTIAL` |
| idealista/news, 2026-11-13 (el IRAV de octubre) | 3 | `SUPPORTED` ×3 |
| Alquigest, 2026-11 (el IRAV contra el IPC) | 2 | `SUPPORTED` ×2 |
| OCU, 2026-11-13 (el gráfico del IRAV contra el IPC) | 3 | `SUPPORTED`, `PARTIAL`, `REFUTED` |
| gibobs, 2026-11 (la aritmética del recibo) | 1 | `SUPPORTED` |
| calculalo.net, consultada 2026-11-30 | 1 | `SUPPORTED` |
| La Vanguardia, 2026-06-01 (el esfuerzo de Fotocasa) | 1 | `UNVERIFIABLE` |
| La Vanguardia, 2026-06-09 (la encuesta de Cofidis) | 1 | `UNVERIFIABLE` |
| El Liberal, 2026-10 (2025 anual y 1T2026) | 2 | `SUPPORTED`, `PARTIAL` |

The two 13-record pieces are the same press conference, and their verdicts
are not the same: where eldiario fails four times, Público fails twice —
not because its data differ, but because it printed its levels to the
decimal. The audit's most repeatable lesson is that care, not access,
decides most verdicts.

**The missing inputs, as named by the records that needed them** — the
ledger's refusal surface, one claim counted once. Each `UNVERIFIABLE` claim
names exactly one input, the input is a key in the script's `MISSING`
vocabulary, and the counts below are derived from the artifact and pinned by
test — the same discipline the verdicts get. Since the agenda is only an agenda
if someone else can act on it, every row also names who publishes the thing,
where it lives, and which claims are waiting on it — the ids, so a reader can
open any of them with `--explain`. `--ledger` prints the same lines per gap and
`--gap <key>` prints one row in full; a test refuses a row without a publisher,
and another holds the ids in this table to the ledger's.

| Missing input | Who publishes it | The claims waiting on it |
| --- | --- | --- |
| the Govern's unsuppressed aggregate (the registers suppress the rents of municipios with few contracts) | Generalitat de Catalunya, Departament de Territori (Incasòl) | 6: `abc-interanual-govern`, `catalunyapress-nivells-extracte`, `economista-nivel-884`, `eldiario-nivel-cat-877`, `publico-nivel-cat-877-81`, `publico-sin-tope-584-648` |
| portal listings (what a portal advertises, not what is deposited) | Idealista and Fotocasa, commercially | 5: `elmundo-idealista-preexistencia`, `idealista-demanda`, `idealista-oferta-temporal`, `publico-pisos-venda-18`, `xataka-fedea-anuncios` |
| a stock of tenancies in force (the pinned workbooks publish flows, never a level) | Incasòl, from the same deposit register | 4: `eldiario-vivendes-2000`, `elpais-3112-vigents`, `publico-parque-800`, `xataka-bcn-parque-activo` |
| the 2T2026 CGPJ dump (published, awaiting `make fetch`) | Consejo General del Poder Judicial | 4: `moncloa-caa-2t2026`, `moncloa-ejecucions-2t2026`, `moncloa-interanuals-2t2026`, `moncloa-lanzaments-2t2026` |
| the surface of rented floors in square metres | no statistical publisher identified | 4: `eldiario-metro-quadrat`, `elmundo-euros-m2-interanual`, `moncloa-record-euros-m2`, `xataka-superficie-711` |
| a portal asking-price index | Idealista and Fotocasa, commercially | 3: `idealista-dos-anys-ciutats`, `idealista-esforc`, `idealista-preu-bcn-febrer` |
| the VDP006 age split of the free regime | Ministerio de Vivienda y Agenda Urbana (VDP006) | 3: `deia-tasat-1t2026-antiguitat`, `ejeprime-tasat-tipologies`, `elindependiente-tasat-2t2026-antiguitat` |
| CBRE's built-to-rent capital series | CBRE, commercially | 1: `moncloa-record-cbre-btr` |
| VDP006 municipal (capital-level) values | Ministerio de Vivienda y Agenda Urbana (VDP006) | 1: `expansion-tasat-2t2026-capitals` |
| the AEAT microdata behind the Banco de España's tax series | Agencia Tributaria, via the Banco de España | 1: `bde-rentas-2015-2022` |
| the EAES gross salary per worker that the portals' effort rates divide by (the ADRH per-person income is pinned, the wage survey is not) | INE, Encuesta Anual de Estructura Salarial | 1: `fotocasa-esforc-50` |
| the Govern's counterfactual model | Generalitat de Catalunya | 1: `eldiario-contrafactual-89-106` |
| the Govern's transaction-price series | Generalitat de Catalunya | 1: `publico-compraventa-m2` |
| the INE's statistic of foreclosure proceedings started | INE, Estadística de ejecuciones hipotecarias | 1: `europapress-ine-ejecuciones` |
| the ZMRT declaration's own listado (the 302 municipios the register does not flag) | Ministerio de Vivienda y Agenda Urbana | 1: `moncloa-record-zmrt-escala` |
| the appraisal counts behind each tasado quarter | the tasadoras, via the Ministerio de Vivienda series | 1: `expansion-tasat-2t2026-tasacions` |
| the enforcement statistics (files, inspections, staff) | Generalitat de Catalunya, Agència de l'Habitatge | 1: `publico-expedients` |
| the national ZMRT totals (the seven BOE resolutions, awaiting `make fetch`) | Boletín Oficial del Estado, on the Ministry's proposal | 1: `zmrt-national-scale` |
| the surface, term and down payment a purchase-effort ratio assumes (its price, rate and household income are pinned) | the portals, and the Banco de España for the rate | 1: `publico-esforc-hipoteca` |
| the survey microdata behind a sample of respondents (the register counts contracts, not people, and only new ones) | the publisher of the survey in question | 1: `lavanguardia-esforc-30` |

Each is publishable or fetchable by whoever owns it, and until then each
converts a debate into an audit finding. The list is also the service's
agenda: the day a row gets a pinned file, its claims move from refusal to
arithmetic.

The agenda is printable rather than only readable here — `uv run python
scripts/audit_external_claims.py --ledger` groups the refusals by missing
input, heaviest first, and names the claims each one blocks. It is built from
the records, so a claim mined and left undecided appears in it without anyone
editing a list, and a row of this table cannot age without the command
disagreeing.

### The twelfth pass: the fifth outlet of the same release, and the superlative that under-reaches

The ABC piece of 2 November 2026 covers the same Incasòl quarter again —
blocked to automated access, so its quotes are pinned from its indexed text —
and its three records close the release's coverage at five outlets. Its
Barcelona arithmetic is exact: 7.845 altas, 7.757 bajas, saldo +88, and the
third-quarter negatives (−244 in 3T2025, −58 in 3T2024) reproduce with the
series' own composition. Its superlative fails in a new direction: «la cifra
más baja en un segundo trimestre desde 2019» is false because the truth is
more extreme — 2T2020 was −2.452, the pandemic quarter the piece forgot. 88
is the lowest positive second quarter and the lowest since 2021, but the
series refuses the sentence as printed: the first superlative the audit has
seen fail by under-reaching.

And its third record closes the «+11%» case file. The Govern's own
interanual figures, as quoted by ABC: tensioned +2,62%, non-tensioned
+4,14%. The tensioned one sits 0,02 points from the published-only series
(+2,60% — Barcelona dominates that aggregate, so suppression barely moves
it); the non-tensioned one confirms, from the Govern's own mouth, that its
interanual sin-tope is 4,14% — not 11. The 11% was always the cap-window
figure (584 → 648,2 €); eldiario grafted it into an interanual sentence
where its own Govern's figure was less than half of that. Three frames,
three figures of the same aggregate, and now every one of them printed by
somebody: +4,14% interanual (Govern, via ABC), +11% since March 2024
(Govern, via Xataka and Público), +5,35% and +13,81% over the same windows
on the published-only register.

### The thirteenth pass: geography — the audit's first claims a province mart
settles above the province

The Europa Press graphs piece of 24 September 2026 covers the same CGPJ
release as the Antena 3 piece, but its value is what the wire copy did not
carry: the cause splits and the map. All of it is pinned — 1T2026 is the
newest quarter in the mart — and every number reproduces.

The causes first: 2.600 LAU evictions (64,92% of the total, −53,93% against
1T2025's 5.644) and 971 with a mortgage cause (24,24%, −18,34% against
1.189) — five checks, five matches, including the odd two-decimal share
printed at exactly the register's precision. Then the geography, the first
the audit has graded: the mart is provincial, and `dim_territorio` does the
aggregation. Cataluña tops the totals (921, the 23,00% the piece prints as
23%), followed by C. Valenciana (741), Andalucía (616) and Madrid (582) —
and no other community exceeds Cataluña, so the superlative holds. But the
ranking flips with the cause: C. Valenciana tops LAU evictions (513 against
Cataluña's 489) — both orderings are true at once because they measure
different things, and both reproduce.

The one refusal is a definitional one worth having on record: the INE's
statistic of foreclosure *proceedings started* (3.703 on habitual
residences, 7.141 total in 2T2026) is a different series from the CGPJ's
mortgage-cause *lanzamientos* (which fell −18,3% in 1T2026 while the INE's
rose) — the piece itself explains why both can be true, and the coverage
table now names the INE statistic as something the `desahucios` series
cannot settle. The series' declared surface also grew: it now settles CCAA
aggregations, because a claim has actually used them.

### The fourteenth pass: the asking-price index, answered city by city from the
register

The idealista two-year piece of 16 March 2026 — the same anniversary as El
País's retrospective, from the other side of the debate — is the audit's
richest asking-versus-contract comparison, because its nine cities all sit in
the register. Its one decidable geography claim fails by ten: the March
application's 140 municipios reproduce, the October total does not — the
register pins 271, the piece prints 261, and its own sentence fixes the unit.

The asking-price records are unprintable by construction (the portal's
index has no pinned series), but two things are gradeable. First, internal
arithmetic: Tarragona's «repunte del 15,9% (de 10,1 a 11,7 €/m²)» — the
levels the sentence itself gives produce 15,84%, which rounds to 15,8, not
15,9. The audit's second REFUTED-by-internal-arithmetic, 0,06 points wide,
with the unrounded-index explanation recorded. Second, the contrasts: over
the same two years, the contract rents *fell* in Barcelona (−4,71%),
Hospitalet (−6,29%), Girona (−1,64%) and Lleida (−1,69%) while the index
said «todas las ciudades presentan rentas más altas que frente a marzo de
2024». Every city's asking rise exceeds its contract rise; Badalona is the
one place the two nearly touch (+10,3% asking, +11,45% contract). Neither
series refutes the other — what is asked and what is signed are different
things — but a reader given only one of them cannot see the divergence the
cap produced.

The oferta-temporal claim makes the same point in one number: the piece's
64% seasonal share is of listings *active* at the close of 2025; the
register's seasonal share of contracts *signed* in 2025 is 22,22% (and was
12,85% in 1T2024, against the piece's 34% of listings). Direction shared,
levels from different worlds — most seasonal listings never become
registered seasonal contracts. And the February price record shows the two
series moving in opposite signs in the same months: asking −1,2% annual in
February 2026, contract rents +4,61% in the nearest quarter. The demand and
effort paragraphs name their own missing inputs — portal leads and
city-level household incomes — and join the refusal ledger.

### The fifteenth pass: the quarter the mart does not have yet

The Moncloa.com piece of 16 October 2026 reports the CGPJ's 2T2026
statistics — the first audited claims from a quarter the mart does not pin.
Every level is `UNVERIFIABLE`, and for a different reason than the audit has
recorded so far: not a missing series but a missing *download*. The CGPJ
published the dump; `make fetch` has not run on a networked machine; the
series that would decide every number in the piece already decided 1T2026's.

What can be said, the record says. The piece is internally consistent —
2.244 + 1.109 + 1.121 = 4.474, and its two year-on-year rates imply levels
that match its own counts to within 0,1% — and it is consistent with every
pinned base: −35,7% over the pinned 6.960 of 2T2025 gives 4.475 against the
cited 4.474; −57,7% over the pinned 5.299 gives 2.241 against the cited
2.244; −8,9% over the pinned 1.217 gives exactly 1.109; −28,6% over the
pinned 9.640 gives 6.883 against the cited 6.886. Consistency is not
verification — it is the audit saying, in numbers, exactly what `make
fetch` would settle.

And one decidable check fails inside the piece: both of its shares
truncate. 2.244/4.474 is 50,16% (rounds to 50,2, printed 50,1) and
1.109/4.474 is 24,79% (printed 24,78) — the «866» mode again, this time
inside a single sentence whose sum reproduces. The geography claims
(Cataluña 983 — el 21,9%, itself a truncation of 21,97%) and the ranking
order wait for the dump; the piece's order (Cataluña, Madrid, Andalucía,
C. Valenciana) differs from 1T2026's, and rankings do flip. The ejecuciones
record also marks a distinction the same statistical week muddied: this is
the CGPJ's own foreclosure series, *falling* −28,6% — not the INE's rising
statistic that the Europa Press piece carried.

### The sixteenth pass: the volume story, and a sentence that changes scope halfway

The Moncloa.com piece of 3 November 2026 is the same Incasòl release seen
from its other side: not what the contracts pay, but how many are signed.
It is the first piece of the November release whose lead claims are counts,
and the register answers counts exactly — 26.449 deposits in Catalunya in
2T2026 against 29.311 in 2T2024, 2.862 fewer, −9,76% that prints as the
piece's −9,8 *and* as its headline's integer 10%. Both roundings are honest,
which is worth recording the week after two outlets truncated shares to
print them lower.

The interanual is the same story in the other direction: 7.411 → 7.845
Barcelona contracts is +5,86%, the piece's 6% — and the same series gives
the −1,17% (printed −1,2) against 2024. Both directions reproduce, and
together they say what the piece's thesis needs said carefully: contracts
fell against the year the cap arrived and rose against the year before.
The 2.512 saldo in the same sentence is Público's already-recorded claim
and is not re-registered.

The failure of the pass is a new mode: a sentence that is right at both
ends and wrong in the middle. «En las zonas tensionadas el descenso es del
9,3%» — exact, −9,31%. «En Barcelona, apenas del 1,2%» — exact, −1,17%.
«En el resto de municipios afectados, del 16%… y ahí se concentra solo el
10% de las operaciones» — the literal rest of the tensioned zone fell
−12,66% and concentrates 63,73% of Catalunya's operations; neither number
comes out of the scope the words name. The pair only decodes as the second
wave: its 131 municipios fell −15,86% (rounds to 16) and hold 9,19% of the
tensioned zone's operations — which rounds to 9, not the printed 10. And
the free market fell −15,69% in the same window, so even decoded the 16%
cannot carry the contrast it is made to carry: both the late-capped and the
never-capped municipios fell by the same printed figure.

The rest of the piece joins the refusal ledger. The 17,13 €/m² record and
the 5,2% surface fall are the same missing input the Ayuntamiento series
already occupies (the third claim to need it), and the piece's own thesis —
«ya no negocia el precio, negocia los metros» — is precisely the reading
this repo can price on one side (1.140,89 €/month) and not on the other.
The 302 declared municipios are not the register's 271 flagged ones, and
only the Generalitat's listado can reconcile them; the CBRE built-to-rent
millions are a proprietary series no pinned data touches.

### The seventeenth pass: the 40,5% case file closes — same number, third outlet, both things right

The El Mundo piece of 2 November 2026 is the sixth outlet of the Incasòl
release, and its temporada paragraph is the one the case file was waiting
for. The 40,5% had already been printed twice that same day with one thing
wrong each time: eldiario printed the interanual window with the number
bent (−40,2, against a pinned −40,48), and Público printed the exact
number in the wrong window («en este semestre», a semester that falls
−36,44%). El Mundo prints the interanual with the right number — and adds
the two previous interanuals and the streak count, all of which reproduce:
−65,26% in 4T2025, −32,69% in 1T2026, and the third consecutive fall,
bounded backwards by the +14,60% interanual of 3T2025. One figure, three
framings in one news cycle, one survivor: the audit's whole method in a
single number.

Its Barcelona récord claim adds the one number the register cannot price —
the +3,4% interanual of the 17,13 €/m² — and the record prints what the
rest of the release implies: the monthly rent grew +0,47% in the same
comparison, so if the per-m² figure were right the implied surface fell
~2,8% — the piece's own «doble fenómeno», said but not verified, because
the surface series is still the Ayuntamiento's to publish. The pre-cap
Idealista paragraph (58% temporal up, 56% long-duration down) joins the
portal-listings refusal with the register's direction beside it: seasonal
contracts +4,6% and share up from 12,85% to 22,22% between 2024 and 2025,
habitual contracts −6,4%.

And one paragraph of the piece is not recorded at all, by design: «877,8
euros, un 2,7% más que en 2025 y un 1% más que antes de la limitación» is
Público's 877,81-claim in a shorter print — the Govern's unsuppressed
aggregate, already `UNVERIFIABLE` in `publico-nivel-cat-877-81`, and one
claim keeps one record however many outlets print it.

### The eighteenth pass: the seventh outlet, and where the suppression bites

Catalunya Press is the seventh outlet of the release, and every figure in
its temporada/sin-tope story is already registered — 0,7%, 11%, −4,4%,
1.140 €, 877,81, 648,22 — so the pass yields exactly one record, and for a
reason the audit has been building towards: the extract's two-decimal
print. «894,05 euros» is not the published tensioned level to two
decimals (894,46), and it is one digit further than the «894» Público
printed and this repo could check at whole-euro tolerance. The same
sentence shows why neither is a misprint to be dismissed: the 877,81 and
the 648,22 beside it are two more unsuppressed aggregates, at 884,84 and
656,87 in the published series.

What that closes is the shape of the refusal. The aggregation gap is not
spread evenly across the release — it is almost entirely a sin-tope
artefact. Of the 676 non-tensioned municipios with contracts in 2T2026,
607 publish no rent (708 contracts), so the published length there is
656,87 € against the extract's 648,22 €: 8,65 € apart, and the 11%-vs-13,8%
dispute of the earlier passes lives inside that gap. In the tensioned
zone only 21 of 271 municipios are suppressed (73 contracts): the
published 894,46 stands 0,41 € from the extract's 894,05, and the mean
rent those 21 would need to make the arithmetic work is ~756 €. The
unsuppressed aggregate is one missing input, but its weight is not one
number — it is a sin-tope input with a rounding-sized tail elsewhere.

Which is the honest way to read the seventh outlet: it did not find new
data, it printed the same extract one digit further, and that digit is
what tells a reader the two series are different estimands rather than
one of them being wrong.

### The nineteenth pass: the eighth outlet, the release closes, and a claim without a number that still has a sign

Metrópoli Abierta is the eighth and last outlet of the 2T2026 release, and
it adds no new figures: the 17,13 €/m² récord, the smaller-flats reading,
the 2.512 quarter saldo and the 23.506 two-year saldo are all registered —
the last one already `REFUTED` against the workbook's 23.503. What it adds
is a sentence with no number in it: «la regulación no ha reducido la
oferta […], aunque sí ha disminuido la rotación». Every quantitative
sentence in the release has now been audited; this is the first qualitative
one, and it is `SUPPORTED` — not despite the missing stock level, but
around it.

The argument is the audit's own arithmetic. Rotation is entries over the
contracts in force. The register pins the numerator falling −9,76% over
the two-year window and the workbook pins the stock rising by +23.503 net,
so the ratio fell by more than 9,76% whatever the level is: a number
divided by a non-shrinking denominator falls at least as fast as the
number. The magnitude stays out of reach — that needs the stock level,
which the flows do not give and the ledger already counts as missing — so
the verdict covers the sign, and the caveat says so. A claim can be
decidable and still not be measurable.

With that, the release's coverage is closed at eight outlets and eighty-eight
audited claims. The release's own scoreboard is the audit's cleanest
summary: the Govern's figures reproduce when their window and aggregate
are printed (the −40,5% interanual, the tensioned 0,7%, the volumes), the
disputes are all scope or precision (the 11% sin-tope, the 894,05 €, the
8,9%-10,6% counterfactual), and the one claim no outlet could decide —
whether the cap caused any of it — is the one the audit has refused since
the first pass.

### The twentieth pass: the purchase side becomes auditable, and the record goes with the window

The MIVAU valor-tasado release of February 2026 is the audit's first
purchase-side release, and it arrived already auditable — with one build
step. The repo had the quarterly rows since the first fetch
(`data/raw/parquet/valor_tasado.parquet`, 1995→); the marts had averaged
them into `valor_tasado_anual`, so the pinned surface could not read a
single number the press reports, because the press reports quarters. The
pass added `valor_tasado_trimestral` to `scripts/build_marts.py` — the same
territory keying, one row per published quarter — declared it as the
`tasado` series, and the release became fully decidable.

What it decides: every national figure reproduces. 2.230 €/m² in 4T2025
(exact), +13,0774% interanual and +3,5572% quarterly (printing as 13,1 and
3,6), the 2.153 of the previous quarter and 2.101 of 1T2008 (2.101,4), the
protected regime at 1.201,1 (+2,7108%), and the record itself — with a
caveat that is now the audit's standing rule: the maximum is computed over
the series **as published at the piece's date**. 2026Q1's 2.315,7 and
2026Q2's 2.355 are higher and exist in today's mart; they had not been
published in February, and a record claim is about the window, not about
today.

Three things fail or resolve. The «ninguna CCAA cae» claim survives
against all 17 regional keys, and the sentence that looks like its
contradiction — «sólo Extremadura, −0,3%» — resolves as the **quarterly**
change (−0,34%) in a paragraph about the interannual one: the same
series, two frames, printed together without saying so. The wire's own
print truncates once: Baleares is 3.809,9 and the piece prints 3.809
where the same sentence prints País Vasco's 2.967,1 with its decimal —
the «866» mode, and the only component that fails. And the «cinco
trimestres consecutivos por encima del 10%» is false by the audit's own
arithmetic: the interannual series runs 4,33 / 5,71 / 5,99 / 7,05 / 8,98 /
10,44 / 12,10 / 13,08, so the streak above 10% is three quarters, not
five — what is five is the acceleration. The wire that printed the 8,9%
of 1T2025 truncated 8,98 to get it.

The age split (2.600 €/m² for free housing under five years) and the
municipal extremes (Santa Eulalia del Río 6.233, Villarrobledo 634) are
sibling VDP006 tables the repo does not pin; they join the ledger as
downloadable inputs. The purchase side now has a surface, a first release
audited whole, and the same rules as the rental side: a claim is decided
when its frame is printed, and refused when its table is missing.

### The twenty-first pass: the next quarter of the same stat, and the claim that is the sample

The 2T2026 valor-tasado release (17 September 2026) is the first audited
with the quarterly surface already in place, and it is the audit's
hundredth claim. Five outlets printed it; two are audited here, and the
national half reproduces cleanly: 2.355 €/m² exactly, +12.491% interanual
and +1.697% trimestral printing as 12,5 and 1,7, the record — this time
without a window caveat, because there is no later quarter in the mart —
the six-quarter run above 2.000 €/m² that starts at 1T2025 (2.033,4),
protected housing at 1.247 exact (+4,97% / +2,02%), and the H1 average of
13,2%, which prints the same under both plausible constructions: mean of
the two quarterly rates (13,187) and ratio of half-year means (13,174). A
claim whose definition is loose and whose variants agree to a decimal is
the easiest good news an audit can print.

The new refusal of the pass is a scope the series cannot reach, and it is
the most load-bearing one for policy: Expansión's list of *capitals* whose
price growth sits below the 12,5% mean (Pamplona 5,2% … Lleida 9,9%) is a
municipal claim, and VDP006_01 is provincial. The provinces that contain
them grow between 6,76% (Lleida) and 12,80% (Gipuzkoa) — and the gap is
not noise: Barcelona province rose 9,70% while the piece says the capital
rose 6,9%, because a capital is one municipality inside a province that
also holds its suburbs. The audit can print the provincial series and the
gap; it cannot stand in for the municipal one, and Navarra publishes no
provincial value in that pair of quarters at all, so Pamplona gets not
even a contrast.

Two firsts close the pass. The age split of the free regime — 2.342,5 for
over five years, 2.736,6 for under five — is the same missing VDP006
sibling table, now needed twice, and El Periódico's «17 trimestres por
encima de 2.000» descends from it. And the appraisal count — 177.112
valuations behind the quarter — is the audit's first claim *about the
sample* rather than its result: exactly the number a reader needs to judge
how much precision the rest of the piece has, and exactly the number the
pinned table does not carry.

### The twenty-second pass: the 2026 arc closes, and a plausible number one row away

The 1T2026 release (28 May 2026) completes the valor-tasado arc the audit
now covers end to end — 4T2025, 1T2026, 2T2026 — and with it the rule about
records is seen in both directions. Deia's 2.315,7 €/m² is exact, +13,8832%
and +3,843% print as 13,9 and 3,8, and its «nuevo máximo histórico» is true
on the date it was printed: the record is a property of the window, and
2T2026's 2.355 has since superseded it — the opposite case from the 4T2025
pass, where no successor existed yet. The same piece's 2.230-as-runner-up
also reproduces, and its «cinco trimestres por encima de 2.000» is exact
while 2T2026's piece would count six: both outlets are right about their
own quarter.

The pass adds a new kind of source — ISTAC, the Canary Islands statistics
office, printing its own community's figure against the national one — and
it is the most careful text in the audit so far: 2.233,7 and +13,6% for
Canarias, 2.315,7 and +13,9% nationally, all four reproducing at their
printed precision. A statistical office quotes itself the way the audit
wishes newspapers did.

And it finds the release's clone error, the one that looks like a working
number: a blog's CCAA round-up prints «Andalucía (2.315,7 euros)» — the
national level, correct to the decimal, glued to the wrong community
(Andalucía is 1.924,9). Everything else in the paragraph reproduces —
Cataluña 2.748,7, Canarias 2.233,7, Ceuta y Melilla 2.161,6, all five
double-digit rises to the decimal, Extremadura's 970,5 and its uniqueness
below 1.000 — which is exactly why the glued number is dangerous: in a
paragraph of eleven correct figures, the twelfth has been borrowed from
the row above it. The audit's oldest failure mode, a plausible number one
step from the right one, now on the purchase side and in a blog rather
than a wire.

The age split is needed for the third time and stays refused; the «por
encima de 2.000» list names four territories where seven qualified, and
the record treats the list as an example rather than a census — the four
it names are checked, the three it omits do not refute it. Both are the
same discipline: decide what the sentence claims, not what it could have.

### The twenty-third pass: the index that is the cap

The idealista/news piece of 13 November 2026 is the first audited claim
about the IRAV — the reference index Ley 12/2023 created to cap annual rent
updates — and it is the audit's closest approach to the policy's own
instrument. The surface had the data all along (`data/raw/parquet/
irav.parquet`, 24 monthly national points); what the pass adds is the
declaration that makes it readable: `irav` settles a month's rate, the
series' extremes and run counts, and refuses everything else — sub-national
values, projections, the Serpavi reference price and the legal cap itself.

What it decides: October's 2,57% is exact, September's 2,54% is exact, the
24-month maximum is October's own 2,57 and the series' 2,20 start in
November 2024 reproduces, so «máximo desde noviembre de 2024» is true as
printed. The «17 meses consecutivos por encima del 2%» is exact too, and
the run's boundary is a single month: May 2025's 1,99 ends it, with March
2025's 1,98 the other dip below the line. Seventeen is the count; the
caveat prints what seventeen means.

Beside it the piece's inflation figure was refused, for what looked like
the audit's oldest CPI reason: 4,9% is October's annual rate and the marts
pin annual means — which grew 3,314% in 2026, not 4,9%. The next pass found
that refusal wrong. And the sentence's second half —the 2% cap through
December 2027— is a decree: the audit records it as context and grades it
not at all.

The pass closes a loop the service has been circling since its first
rental piece: it began by pricing what tenants pay and refusing what the
law would have done; it now decides, exactly, the number the law applies.

### The twenty-fourth pass: the audit was refusing what it already held

The twenty-third pass refused October's 4,9% because "the repo pins the
annual one". That was true of the mart and false of the repo. The series
was there all along, one table deeper: `data/raw/parquet/ipc_ccaa.parquet`
carries the monthly CPI index — twenty CCAA territories plus the nation,
January 2002 to October 2026 — and `build_marts.py` was collapsing it into
`ipc_anual` and throwing the months away. Three refusals rested on that
mistake. The pass declares the series (`ipc_mensual`) and asks them again.

What the months decide. October's annual rate is 4,8666% and September's
4,9161%: both print 4,9, so «un 4,9% en octubre, similar al de septiembre»
is exact, and the half-point the sentence calls *similar* is −0,05 pp. El
Economista's «4,1% acumulado en Cataluña desde 1T2024 hasta el cierre de
2025» reproduces to the hundredth (4,1068) from the last month of that
quarter to the close of 2025 — and the pass prints what makes it fragile
rather than what makes it right: the same window measured from quarter
means gives 4,56% and from January 2024, 5,44%. A sentence that does not
name its month carries a point and a half of spread; the audit says so in
the same line it says the number is exact. The eldiario «3,2%» splits:
June 2026 in Cataluña is 3,1603 and the quarter's mean is 3,07, so the
quarter does not sit at 3,2 — only its last month does, and the piece was
published in November, when Catalan inflation was 4,55%.

The claim worth having is Alquigest's, because it is the one the law
invites: «por su forma de cálculo, el IRAV es más estable que el IPC y en
2026 se ha mantenido siempre por debajo de él». Ten months comparable,
zero in which the IRAV reached the CPI, a gap that widens from 0,15 pp in
January to 2,38 pp in September, and a dispersion of 0,15 pp against the
CPI's 0,92. Every number reproduces, so the verdict is `SUPPORTED` — and
the caveat is the finding: this is not a property of the rental market
that anyone discovered. The IRAV *is* the minimum of the annual CPI rate,
core inflation and the adjusted mean, floored at zero and capped at 2%.
Being below the CPI general is its definition, and «más estable» is the
cap doing its job while the CPI drifts up. A statement that cannot fail is
worth auditing once, to say that it cannot fail.

The ledger loses its most-cited entry. `cpi_quarter` — "a quarterly Catalan
CPI", named by three claims — is deleted from the vocabulary, because the
input was never missing: it was a mart away. The refusal ledger drops from
nineteen inputs to eighteen, and this is the first time a key has been
retired rather than added. The rule the service now has to follow is the
one this pass cost it: before a claim is called undecidable, check whether
the pinned file itself holds the grain the mart discarded.

### The twenty-fifth pass: the chart a tenant would read, two months behind

The OCU page of 13 November 2026 is the audit's first consumer
organisation — the intermediary between a published index and the person
who signs the update — and its prose is right where its chart is not. The
sentences hold: «la variación anual del IPC en el mes de octubre se situó
en el 4,9%» is exact (4,8666), and «el IRAV de octubre se fijó en el 2,57%»
is exact. But the same page prints the CPI as «4,90%» in the note under
its chart and in the chart's own text alternative, and 4,8666 does not
carry that zero: it prints 4,87. One figure, two decimals, one of them
claiming a precision the index does not have — `PARTIAL`, and the only
refusal in the piece that a reader could have avoided with the page's own
good sentence.

The chart itself is the finding. Nine bars, February to October 2026, each
carrying an IRAV and an IPC. Compared against the pinned series, one bar
of nine is the pair for its own month, and it is the October bar that the
prose highlights. Seven are, exactly, the pair of the month two months
earlier: February's bar is December 2025's pair (2,32 / 2,90), September's
is July's (2,49 / 3,60), and so on down the row. The ninth, April, is
neither: it shows 2,00 / 2,00 where the series has 2,40 / 3,25 — the
decree's 2% cap sitting in a slot where a CPI belongs.

A two-month lag in a chart of the two indices is not a rounding argument.
The person who opens it to see what September's IPC was reads 3,6% where
the INE published 4,92%, and the owner who takes September's IRAV bar reads
2,49 — July's rate — which is precisely the value the audit's own ratxa
record uses to bound the run of months above 2%. The pass does not grade
intentions; it grades labels, and it can say exactly where each number
came from, which is the difference between a correction and an accusation.

That the audit can now say it is owed to the previous pass. Two months of
labels are only visible against a monthly series both columns share, and
until `ipc_mensual` existed the audit had one column and not the other.
The ledger's retired key bought this: the same declaration that lifted
three refusals is what makes a chart's off-by-two legible.

### The twenty-sixth pass: the receipt, and the calculator a month behind

Two calculators that a tenant actually uses, and the audit's first claims in
euros per month rather than in percentages. gibobs multiplies a 900 € rent
three ways and gets all three right: 4,9% is 44,10 €, the IRAV's 2,57% is
23,13 € — a rent of 923,13 € — and the decree's 2% cap is 18 €. The pass
records 4/4 as `SUPPORTED`, and it is the more useful for being dull: the
page applies the cap that the OCU chart put where a CPI belonged, in the
same week, in the same market.

The one thing the arithmetic hides is that multiplying a rate rounded to
one decimal turns a tenth of a point into cents on a receipt. The 44,10 is
right as an operation on the printed 4,9 and 0,30 € high as money: the
published 4,8666 gives 43,80. The record carries both, because a household
budgeting for its increase uses the second figure whether or not the page
prints it.

calculalo.net gets both figures right — 4,9% for September's CPI, 2,54 for
September's IRAV — and calls them «los últimos datos publicados» while the
October pair had been public since 13 November. `SUPPORTED` for the
numbers; the caveat dates the sentence, because that is the only thing
wrong with it. It is the audit's first claim about currency rather than
magnitude, and the one kind it cannot date precisely: the page may have
been right when written. The record carries the access date and says so.

Between the three pieces of this arc — Alquigest's tautology, OCU's
two-month chart, gibobs' exact receipt — the same week's update advice runs
from unfalsifiable to wrong to right, and the audit can now tell which is
which from the pinned files.

### The twenty-seventh pass: the comparison in real terms, where the cap's
case actually lives

El Economista's April piece ended with four words that are a whole dispute —
«una senda más contenida» — and until now the audit could only compare them
against yearly CPI averages. With the monthly Catalan index the sentence is
arithmetic: from the close of 1T2024 to the close of 2025 the mean new rent
in Cataluña went from 874,62 € to 891,69 €, +1,95% nominal, against a
Catalan CPI of +4,11%. Deflated, the rent fell 2,07% in real terms. The
claim holds.

What it holds *of* is the finding. Tensioned municipios: −2,40% real.
Barcelona city: −6,56%. Municipios without a cap: **+8,01% real**, on a
rent level a third lower (577,17 € against 888,19 € in 1T2024), because
what the cap holds down is the regulated segment's price, not its
relative cheapness. «Los precios del alquiler» is true of the Catalan mean
and false of the third of the market the law does not reach — the same
scope fault the audit has now recorded in eleven different pieces, here
with the sign reversed: the sentence is too kind to the cap, not too
harsh.

Two method notes the pass pins rather than asserts. Deflating is a
quotient of ratios, never a subtraction: (1+1,95%)/(1+4,11%)−1 gives
−2,07%, where subtracting the two percentages would print −2,16% — a
ninth of a point of pure method. And the CPI's own base moves the answer
0,42 points: measured by quarter means instead of month to month, the real
fall is −2,49%. Both are reported beside the verdict, because a real-terms
claim is only as sharp as its deflator and its window.

It is also the audit's first record that would have been *unwriteable* a
pass ago: it needs a monthly Catalan index and the quarterly register in
the same query, and `ipc_mensual` is what put them there. The refusal
ledger's retired key keeps paying.

### The twenty-eighth pass: the effort rate, and the series the audit said did
not exist

For forty passes the audit refused the effort rate with one sentence: the
income series that would decide it "existe (INE, AEAT) pero no está
clavada". It was in the repo the whole time — `adrh_renta_municipal.parquet`,
the INE's household-income atlas, net household income for every
municipality from 2015 to 2024, in the input manifest since the beginning
with its hash. The refusal was written from memory of what a marts layer
happened to hold, which is the second time this pass has caught that habit;
the first retired the `cpi_quarter` key.

The pass declares it — `renta_hogar`, the twelfth series, and the audit's
first about income — and then does the only thing the new ratio can honestly
do. idealista's 38% for Spain, 46% for Barcelona and Badalona and 41% for
L'Hospitalet are computed on **asking** prices, and asking prices are still
not pinned. The verdict stays `UNVERIFIABLE`, and the ledger key moves from
`mortgage_effort` to `asking_index`, which is what the claim actually
needed. What changes is that the refusal now has a measurement beside it.

The same quantity on the register — a year of contract rent over net
household income, contract-weighted, 2T2026 rents against 2024 incomes:

| | idealista (oferta) | registro de contratos |
| --- | --- | --- |
| Cataluña | — | 23,14% |
| Barcelona | 46% | **27,43%** |
| Badalona | 46% | 31,60% |
| L'Hospitalet | 41% | 25,86% |

The gap is 1,4 to 1,7× and it is not an error in the study: the asking rent
in Barcelona is 23,4 €/m² (the piece's own figure) against 14,3 €/m² for
what gets signed. An asking-based effort rate measures the price of entering
the market, not the price of having entered it. The consequence is blunt:
against the 30% line the piece itself invokes, the register exceeds it in
Badalona and nowhere else — Barcelona at 27,43% is inside it. The claim's
sentence ("sobrepasando los límites recomendados … en Barcelona y Badalona")
is true of asking prices and false of signed ones, and the audit can now say
which is which.

Two honesty notes the record carries. The incomes are 2024 and the rents
2026; if incomes grew, today's effort is lower than the printed contrast,
and the atlas's two-year lag is why the audit will not extrapolate it. And
the mortgage claim in the same Público release gets a narrower refusal than
before: its price, rate and income legs are all pinned now, and what is
missing is the surface, term and down payment the Govern assumed — a "33%
del salario" without those three is an assumption with a number beside it.

### The twenty-ninth pass: two effort rates, one city, and the denominator that
doubles it

The same week the portals published effort rates, they published two
different ones. idealista's 46% for Barcelona divides **asking** rents by a
household's net income; Fotocasa's 76% for the province divides its own
asking rents by **one earner's gross pay**. The audit refused both, and the
income series declared last pass lets it say exactly why — with the only
denominator it can pin.

Contract rents against both pinned denominators, 4T2025, contract-weighted:

| | renta neta del hogar | salario bruto por persona |
| --- | --- | --- |
| Cataluña | 23,28% | **46,91%** |
| Provincia de Barcelona | 24,89% | **49,75%** |

Fotocasa's titular «el 50% del sueldo» lands on the second column within
four points and a thousand kilometres from the first. Nothing about a
contract changed between them: dividing a rent by one salary instead of by
a household's income doubles the effort, and every headline that says
"la mitad del sueldo" is reporting the first denominator while reading as
if it were the second. The audit's own register measure for the same rents
is 23% — the number a household actually faces if it has two earners, and
the one that never appears in the press release.

The «76% en la provincia de Barcelona» does not reproduce on either
denominator (49,75% is the per-earner ceiling with signed rents), which
places it where the idealista figure was: it needs the asking price. So the
sentence mixes two denominators and two numerators in one clause, and the
only reason it reads as coherent is that both mistakes push the same way.

What *does* reproduce is the direction: «tres puntos más que en 2024» comes
out at +2,06 pp on the per-earner denominator with signed rents. The
movement is real; the level is a choice of denominator.

The ledger gains one key, `wage_gross` — the EAES gross salary per worker,
which the portals divide by and the repo does not pin. It is the fifth time
the audit has been able to name a missing input more precisely than the
pass before, and the first where the honest finding is that the number is
*not wrong*: the same rent, divided by a different household, is twice the
burden.

### The thirtieth pass: asking a stability claim what it would require

«El esfuerzo de las familias para comprar un piso en Catalunya se ha
mantenido estable.» A statement about a ratio nobody publishes on the
window it covers, so pass 28 refused it — with its price, rate and income
legs pinned and the surface, term and down payment missing. The missing
three turn out not to matter for *this* clause, and the reason is the
audit's cleanest piece of method yet: surface and down payment are
constants on both sides of a change, so they cancel. What survives is a
necessary condition the pinned data can test.

Between 4T2024 and 4T2025 the Catalán appraisal price rose 11,46% and the
average mortgage rate fell from 3,27% to 2,93%, which cheapens the monthly
payment on the same loan by 3,64%. Hold the effort flat and the arithmetic
demands income growth of **+7,40%** in one year. The last pinned year of
household income grew **+5,61%**. So the ratio drifted +1,70%: stable in
the sense the sentence means, and slightly in the direction of more effort
rather than less.

The pass then does the thing that turns a caveat into an audit: it asks
what the answer depends on. The term is the obvious suspect, so all three
are pinned — 20 years gives +2,36%, 25 gives +1,70%, 30 gives +1,08%. The
first draft of this record said the term "moves it less than two tenths",
which is false by a factor of six; the number was checked before it shipped
and the caveat now prints the spread. «Estable» holds at every term; the
direction holds at every term; the size does not, and a reader is entitled
to know which.

What this pass cannot close is the two-year window the sentence claims: the
pinned mortgage rates stop at 2025 and the second year of the cap is 2026.
The audit measures the full year it has and names the gap, which is the
honest form of an almost-decided claim — and the difference between the two
clauses of that Público sentence, one now decided and one still refused
for its assumptions.

### The thirty-first pass: the threshold, the population, and a refusal that
protects the source

«Un 71,9% de catalanes encuestados superan la tasa de esfuerzo del 30%»,
75,8% in Barcelona, from 6.185 interviews by a consumer-finance
observatory. The natural move — and the one five outlets made — is to set
it beside the register and call one of them wrong. The audit refuses, and
this is the first refusal in thirty-one passes that protects the source
from a comparison the audit itself would have got wrong.

Three populations hide in that sentence. The survey counts **people**, not
households; it counts any housing payment, **mortgage or rent**; and it
includes tenancies signed years ago at prices nobody would sign today. The
pinned register counts **new rental contracts**, one quarter of them, per
municipality income. Set side by side, they read as a scandal; measured,
they are two different questions.

What the register does answer, contract-weighted, 2T2026 rents on 2024
incomes:

| | net household income | gross income per person |
| --- | --- | --- |
| Cataluña, over 30% | **2,62%** | **97,16%** |
| Barcelona city, over 30% | **0,00%** | **100,00%** |

The headline's 71,9% sits between the two and belongs to neither. And the
line itself decides as much as the denominator: at a 25% threshold the same
register jumps from 2,62% to **40,60%** of contracts. Cataluña's distribution
of new-contract effort piles up just under the 30% mark, so the recommended
limit coincides with the point where the distribution ends — «casi nadie»
or «dos de cada cinco», depending on which side of that edge the line is
drawn. A statistic that swings by a factor of seventeen on a threshold
nobody quotes is not a fact about the market; it is a fact about the chart.

The audit's own summary of the claim is therefore one line: it cannot check
it, and the part of the register it does hold cannot confirm or refute it.
The refusal is the finding.

## Limits

- Only claims the pinned data can decide. This is not a general fact-checking
  service, and it will not adjudicate a claim whose source data is not pinned
  — it will say so and name what would decide it.
- Quotes age. Each record carries its own access date — the day the quote was
  taken, shown as «Consultada» on the `/prensa/` table and counted in the
  committed summary — and a claim superseded by a later publication is a new
  record, not an edit. A record from an earlier pass keeps that earlier date
  until it is re-read.
- The repo's rent marts measure contract rents; portal asking prices have no
  pinned series here, so a claim about *asking* prices can be checked for
  internal arithmetic but not reproduced.
- The verdict is about arithmetic and definitions. Where the interesting
  dispute is causal (does rent control reduce supply?), the audit is silent by
  construction; that question belongs to `docs/explorations/zmrt_national.md`.

### The thirty-second pass: a whole table, decided cell by cell

The October IRAV release this session had already been decided, so the guide
Alquigest keeps updated for landlords offered the one thing the release does
not: **a table**. Ten months of 2026, the IRAV beside the general CPI of the
same month, both printed to one or two decimals, with a line under it saying
where the numbers come from. That is a different shape of claim from
everything in this corpus so far — not a sentence with a figure to recompute,
but a series of twenty cells — and it is the first record here where the unit
of the claim is a table.

All twenty reproduce. The IRAV column matches the pinned index to the
hundredth for every month, and the CPI column is that series printed at one
decimal, which the record now verifies as a *rule* rather than a coincidence:
a contrast checks that no printed value differs from the pinned series rounded
to one decimal, which is what a well-built table does and what a shifted one
would fail. The comparison uses a ±0,055 band because one decimal cannot carry
more, and no row uses the whole of it — the widest gap is October's 0,033.

**The first reading of this table was wrong, and the pinned series said so.**
Comparing it against the OCU chart this corpus already holds — whose bars the
audit found shifted by two months — made three rows look as though they sat
exactly on a rounding boundary that had been resolved downwards, and a story
about half-to-even rounding wrote itself. The series says otherwise: 3,4497 is
printed 3,4 and 3,2475 is printed 3,2, which is ordinary rounding to the
nearest tenth and nothing else. The manoeuvre the audit exists to prevent —
finding a pattern in a table and publishing it — was caught here by the same
pinned data the section is about, before it reached the prose. What survives is
duller and true: the table is right.

Two things the table does not settle, and the record says so. The legal layer —
the 2% of RDL 29/2026, the IRAV as a ceiling when the parties agree — is text,
not a series, and the audit reads it as context; and the guide dates the
Ley de Vivienda's entry into force at 26 May 2023 where Europapress printed
25, a disagreement about the BOE that no pinned series decides.

It is also the first record mined with its **access** recorded: the page was
read directly, `access="direct"`, which is the field the tolerance section
below says the corpus cannot measure itself without.

## How much of the green rests on the tolerance

Every verdict above is decided by a comparison with a tolerance the record
sets from its source's own precision. That is the right way to set one and an
uncomfortable way to trust one: a check that passes at |claimed − pinned| / tol
= 0,95 passes because the tolerance was chosen there, and this document asks
readers to trust the verdicts. So the margin is measured rather than assumed —
`tolerance_margins()` computes it, `data/external_claims_summary.json` carries
it, and the table below is checked against that file by test.

Of the 195 required checks that pass, 57 are exact-match (tolerance 0, so there
is no margin to speak of: they pass because the two numbers are equal). The
other 138, ordered by how close they came to failing:

| Margin | Passing checks |
| --- | --- |
| within 10% of failing | 5 |
| 50–90% of the tolerance used | 28 |
| 20–50% of the tolerance used | 24 |
| under 20% of the tolerance used | 81 |

33 of those 138 would fail if their tolerance were halved, and 21 claims would
lose at least one check at that width — which is 32% of the 66 `SUPPORTED` and
`PARTIAL` verdicts in this document. The nearest miss of all is EjePrime's
+4,5% quarterly Madrid figure at 0,984 of its tolerance; the Eldiario seasonal
headline and Europapress's mortgage share sit at 0,957 and 0,940.

Two things follow, and the second is why this section exists. First, halving a
tolerance is a stress test, not a stricter standard: the tolerance is set from
what the source publishes, so a claim that uses most of it is not wrong — it
means the outlet printed the number at the precision the comparison was
written for and no further. Second, the same measurement was taken on the other
side of the boundary, where it is less flattering to the outlet: of the 34
required checks that fail, 11 are exact-match (a different number outright) and
of the 23 with a tolerance, 4 miss by less than 1,5× and 3 more by less than
2×. So the errors are not all carelessness at the last decimal — 11 of the 34
are a number printed where another number was true, which is the Forbes
25.540-for-24.540 shape. This is the care half of the document's «care, not
access, decides most verdicts», and it is the half that can be measured here:
most passes are comfortable (81 of 138 under a fifth of the tolerance) and the
misses that matter are different numbers rather than last-decimal quibbles. The
access half cannot be measured from the corpus as it stands — whether a quote
was fetched directly or pinned from indexed text is prose in a pass section,
not a field on a record — so «not access» is the part of that sentence this
document still asserts rather than shows. Recording the access mode per
piece is what would turn it into a measurement, and the field now exists:
`Record.access` is `direct` (the page was read by an automated fetch),
`indexed` (the text was pinned from a search index because the site refused) or
empty for the records mined before the field did. The committed summary counts
the three, the counting is pinned by test, and every new record has to declare
one — so the next passes accumulate a measurement of the access half that this
one can only assert. Today the count is one `direct` and the rest unrecorded,
which is the honest opening state of a ratchet rather than a claim.

`direct` is not a label taken on trust, because the same field that records it
forces the page's characters onto the record. Every required check of a
`direct` record carries `printed` — the value as the page wrote it — and
`expected` has to equal what that string parses to, comma decimals, dot
thousands and all; a record that reads `3,5` off a page and asserts `3,4` fails
the run before any query is sent. The Alquigest table is the case that shows
why it matters: its twenty expected values all equal the pinned IRAV and CPI,
which is exactly what a table copied from the series being audited would also
look like. With the printed strings in place, the two readings are separate —
the page's characters are the source, the marts are the comparison — and a test
requires every one of those strings to appear in the record's own transcript,
so the proposition and the checks cannot drift apart.

## How much of a verdict is on the page

A reader who distrusts the marts still has one thing they can check: the
sentence the outlet wrote. So the audit measures, per asserted number, whether
that number is in the quote — character for character, read the Spanish way
(24.540 as a count, 74,6 as a share, and «descendió un 45,4%» as the 45,4 the
record asserts as −45,4). Today one hundred and sixty-five of the two hundred
and twenty-nine required checks print a value their own quote contains, and
ninety-three of the hundred and nineteen records have all of theirs there. The
remaining twenty-six are named in the committed summary rather than smoothed
over, and most are not defects: the outlet printed two levels and left the
reader to compute the percentage, so the record's share is arithmetic the
source did not write. That is the difference between a verdict a reader can
reproduce from the article and one they have to take on the audit's word, and
it is now a number rather than an impression.

Two honest limits. Nineteen records quote with an ellipsis — the sentence
substance in one place, the table in another — and an elided quote cannot
contain the numbers it cut, so those records are listed apart instead of being
scored as misses; the Alquigest table is one of them, which is why its twenty
cells lean on `printed` and the restatement instead. And a count restated as
"none" or "the second-worst" cannot fail this test at all: the number is the
auditor's, the claim is a word, and the record says so in its caveat.

## What the restatement asserts and the checks do not decide

Protocol step two asks the proposition to list every number the sentence
asserts, and step four asks for one check per asserted number. Those are two
rules, and nothing held them together: a proposition could restate a figure
that no check in the record decides, and the verdict would then be about less
of the sentence than a reader would assume. `unchecked_percentages()` measures
the difference — the percentages and percentage points in each restatement that
no check, context check or contrast pins within its own tolerance — and
`prose_coverage()` counts them into the committed summary.

The current count is 66 figures across 29 records. Where they sit is the
finding: **all 29 are `UNVERIFIABLE`**. A refusal restates the source's figures
precisely so it can say the pinned data cannot reproduce them — the Banco de
España's 28,5% nominal and 10,8% real against our 26,32% and 8,87%,
Expansión's nine city rates against the four the contrasts pin — so an
unchecked percentage inside a refusal is the refusal working, not a hole. No
decidable record carries one, and that took closing the last three by hand.

Two of them were the same figure in a different role, and the audit had no word
for it: `idealista-irav-ratxa` asserts a count of months above 2% and
`elboletin-tasat-ratxa` a count of quarters above 10%, and in both the
threshold is a rule the check applies rather than a measurement it makes. That
is what `Record.inputs` now declares, so the residue cannot hide behind a
threshold that nobody wrote down: `idealista-irav-ratxa` declares 2,0 and
`elboletin-tasat-ratxa` declares 10,0, the measure subtracts exactly what is
declared, and the run refuses a declaration the restatement does not contain —
an input cannot excuse a figure the source never asserted.

The third was a real gap, not a category. `gibobs-ejemplo-900-euros` decided
the euros its rates produce (44,10 €, 23,13 €, 18 €) and left the rates
themselves to "other records or the law", which is the sort of sentence that
sounds like a decision and is not one. Its IRAV of October is the pinned index
and its 4,9% is the pinned October CPI, so both are now checks with the page's
own characters in `printed`; only the 2% cap remains an input, because a law is
text, not a series.

The count is a ratchet rather than a promise. The numbers above are pinned by
test to the summary, so a new record that restates a percentage nothing decides
changes them and fails the suite until the prose is updated — the moment to
either add the check or say in the record why the figure is a threshold, an
input, or part of a refusal.

## Adding a claim

Copy a record in `RECORDS`, quote the sentence, keep URL and access date, and
add one check per number, with `printed` set to the page's own characters
when the record is `direct`. A number the record *applies* — a threshold its
count is taken against, a legal cap its arithmetic uses — goes in `inputs`
instead of being left undeclared, and it must appear in the restatement. Keep `caveats` for what the verdict does not cover.
Declare the `sources` the record rests on, by key in `SOURCES`; if the series it
needs is not declared there, the record is auditing data the service never said
it could read, and the test suite refuses it. An `UNVERIFIABLE` claim must also
name its missing input, by key in `MISSING`: the refusal ledger is built from
those keys, so its counts cannot drift from the records; naming one on a
decidable record and omitting one on a refusal are both refused.

One claim keeps one record however many outlets print it. A second outlet's
identical sentence belongs in the first record's `reprints` and `caveats` —
«Europapress, 2026-11-13», and the sentence it printed — not in a row of its
own, because two rows for one sentence double its weight in every tally in this
document. `reprints` is the field rather than a convention because the rule
needs somewhere to put the witnesses: each entry carries its outlet and the day
it printed the claim, no entry may postdate the quote it belongs to, and a test
refuses a reprint that also owns a record — which is the double count the rule
exists to prevent. The suite holds the other half too: quotes and propositions
are compared after normalising case, quotation marks, whitespace and closing
punctuation, and a collision fails with both ids.
The artifact lands in `artifacts/external_claims.json` (git-ignored, rebuilt by
`make audit`).

The audit writes `data/external_claims_summary.json` beside its artifact. The
artifact is git-ignored, so before this file existed the tests that hold these
tables to the audit skipped on a clean checkout: the guarantees in this
document were verified only on a machine that had already built the pipeline.
The summary is the same tallies — verdicts, per-piece mixes, fractions, ledger
and coverage counts — plus the record index naming each claim, its outlet, its
verdict and the input it waits on, all sorted and timestamp-free, so two runs
over one dataset produce identical bytes. It is committed, `make audit` rewrites it, and a test
regenerates it from the artifact and fails if the committed copy differs. The
tables above are therefore checked twice: against the artifact where the marts
exist, against the committed summary anywhere.

That pair leaves one way to be wrong. The summary is regenerated from the
artifact rather than from the marts, and the tests above that evaluate records
name a handful of them, so a record whose checks had been edited to match a
mistake would keep both green: the artifact would still hold the old verdict
until someone re-ran the audit, and no test re-ran it. `test_every_record_
still_reaches_the_verdict_the_artifact_pins` closes that by evaluating the whole
corpus against the marts and comparing four things per record — the verdict, the
fraction of required checks that passed, the labels of the ones that failed, and
the recorded access mode — with the artifact. It was confirmed the hard way:
flipping the October CPI cell of the Alquigest table from 4,9 to 9,9, or
recording that page as `indexed` instead of `direct`, passes every other test in
the suite and fails only this one, naming the record.

A helper that combines pinned files — a weight, a threshold, a deflator —
needs more than a pinned value. `tests/test_effort_invariants.py` exists
because a stored expectation is computed by the same expression it checks: a
parenthesis in the wrong place, a threshold that ignores its argument or a
weight silently dropped all produce a helper and an expectation that agree
while both are wrong, which is how two such slips reached the output in one
week. The invariants are drawn from a fixed seed over the register's
domain — a share never rises with its own threshold, a weighted mean never
leaves the range of the ratios it averages, real, nominal and inflation
close as (1+r)(1+cpi) = (1+nominal) — and each one was confirmed to fail
when the helper it guards is mutated. A new ratio helper inherits them by
being built from the same two functions; a genuinely new one earns a law of
its own, or it stays an example test and says so.

Laws catch a wrong shape, not a wrong formulation, and neither catches both
sides of a comparison being computed by the same expression. `tests/test_audit_differential.py`
recomputes four of the audit's own quantities a second way — the year-on-year
CPI by a lagged window instead of a self-join, the effort ratio by a two-level
aggregation instead of one, a quarter mean by `avg()` instead of three sums —
and requires the two routes to agree; it also holds the join keys unique, since
a duplicated income row would inflate every weighted mean built on it, and it
checks the published index never sits above the CPI it is defined as a floor
of. An incomplete quarter must return nothing rather than average the months it
has.

## The record index: which row carries each verdict

The pass sections argue by outlet and figure — «Público's second paragraph»,
«the Govern's −3,7%» — because that is how a reader met the claim. The
records have names of their own, and until now nothing in this document used
them: joining a verdict to its row meant opening `artifacts/external_claims.json`,
which is git-ignored, so the join was available only on a machine that had
built the pipeline. The index below is the same mapping, generated from the
committed summary and checked against it by test, so the argument and the row
can be joined on any checkout. Having the name is what lets the next command
work: `uv run python scripts/audit_external_claims.py --explain <id>` prints
one claim's whole case — the outlet, the URL, the day the quote was taken, the
proposition the checks were written against, every check with its claimed and
pinned value and tolerance, the contrasts that decide nothing, the input a
refusal waits on and the notes the verdict does not cover. It is a query, not
a gate: it answers for one record, prints nothing else, and exits 2 on an id
it cannot find, with the nearest ids when it has them.

The index also makes the checkpoint meaningful. `--changes` compares the run
against the committed summary and names every claim whose verdict moved, plus
the ones mined or dropped since it was written — the counts in this document
can say that something changed, but not which paragraph a refreshed pin just
made wrong. It is the command to run when a `make fetch` lands and before
`make audit` rewrites the summary: what it reports is what the next commit is
about to change in the prose.

119 records, one row each, ordered by id. `Refused for` names the key
in the script's `MISSING` vocabulary that an `UNVERIFIABLE` claim is waiting
on — the same key `--ledger` groups by, and the reason a refusal is a
statement about the data rather than about the outlet.

| Claim | Outlet | Verdict | Refused for |
| --- | --- | --- | --- |
| `abc-interanual-govern` | ABC, 2026-11-02 (citing the Departament de Territorio's 2T2026 presentation) | UNVERIFIABLE | `unsuppressed` |
| `abc-saldo-88` | ABC, 2026-11-02 (citing Incasòl deposit data) | PARTIAL | — |
| `abc-tercers-negatius` | ABC, 2026-11-02 (citing Incasòl deposit data) | SUPPORTED | — |
| `alquigest-irav-bajo-ipc-2026` | Alquigest, noticia fechada 2026-09-28, consultada 2026-11 (cifras de octubre) | SUPPORTED | — |
| `alquigest-irav-tabla-2026` | Alquigest, guía del IRAV actualizada 2026-11-15 (tabla del INE) | SUPPORTED | — |
| `aquimicasa-tasat-1t2026-ccaa` | Aquí Mi Casa, 2026-06 (citing MIVAU valor tasado, 1T2026) | PARTIAL | — |
| `bde-rentas-2015-2022` | Banco de España, Documento Ocasional 2432 (2024) | UNVERIFIABLE | `aeat_microdata` |
| `calculalo-datos-septiembre` | calculalo.net, calculadora consultada 2026-11-30 | SUPPORTED | — |
| `catalunyapress-nivells-extracte` | Catalunya Press, 2026-11-02 (quoting the consellera Paneque) | UNVERIFIABLE | `unsuppressed` |
| `cgpj-2025-breakdown` | Antena 3 Noticias, 2026-09-24 | SUPPORTED | — |
| `cgpj-2025-per-day` | Electomanía, 2026 | SUPPORTED | — |
| `cgpj-2026q1-per-day` | Antena 3 Noticias, 2026-09-24 | SUPPORTED | — |
| `deia-tasat-1t2026` | Deia, 2026-05-28 (citing MIVAU valor tasado, 1T2026) | SUPPORTED | — |
| `deia-tasat-1t2026-antiguitat` | Deia, 2026-05-28 (citing MIVAU valor tasado, 1T2026) | UNVERIFIABLE | `vdp006_split` |
| `deia-tasat-1t2026-ratxa` | Deia, 2026-05-28 (citing MIVAU valor tasado, 1T2026) | SUPPORTED | — |
| `economista-inflacio-41` | El Economista, 2026-04 (citing the Generalitat's balance of the cap) | SUPPORTED | — |
| `economista-nivel-884` | El Economista, 2026-04 (citing the Generalitat's balance of the cap) | UNVERIFIABLE | `unsuppressed` |
| `economista-preus-27-16-94` | El Economista, 2026-04 (citing the Generalitat's balance of the cap) | PARTIAL | — |
| `economista-saldo-habitual-tensio` | El Economista, 2026-04 (citing Incasòl deposit data) | SUPPORTED | — |
| `economista-senda-continguda` | El Economista, 2026-04 (citing the Generalitat's balance of the cap) | SUPPORTED | — |
| `economista-temporada-primer-descenso` | El Economista, 2026-04 (citing Incasòl deposit data) | SUPPORTED | — |
| `efe-precios-contratos-1t2025` | EFE, 2025-06-17 (citing Incasòl deposits and the Generalitat) | SUPPORTED | — |
| `ejeprime-tasat-4t2025-ccaa` | EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025) | PARTIAL | — |
| `ejeprime-tasat-4t2025-nivell` | EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025) | SUPPORTED | — |
| `ejeprime-tasat-4t2025-protegida` | EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025) | SUPPORTED | — |
| `ejeprime-tasat-tipologies` | EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025) | UNVERIFIABLE | `vdp006_split` |
| `elboletin-tasat-ratxa` | El Boletín, 2026-02 (citing MIVAU valor tasado, 4T2025) | REFUTED | — |
| `eldiario-bcn-interanual` | eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits) | SUPPORTED | — |
| `eldiario-contrafactual-89-106` | eldiario.es, 2026-11-02 (quoting the Govern's counterfactual estimate) | UNVERIFIABLE | `counterfactual` |
| `eldiario-inflacio-32` | eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits) | PARTIAL | — |
| `eldiario-metro-quadrat` | eldiario.es, 2026-11-02 (quoting the Govern's counterfactual estimate) | UNVERIFIABLE | `surface_m2` |
| `eldiario-nivel-bcn-1140` | eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits) | REFUTED | — |
| `eldiario-nivel-cat-877` | eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits) | UNVERIFIABLE | `unsuppressed` |
| `eldiario-saldo-dos-anys` | eldiario.es, 2026-11-02 (quoting Sílvia Paneque on the cap's second anniversary) | REFUTED | — |
| `eldiario-sin-tope-11` | eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits) | REFUTED | — |
| `eldiario-temporada-caiguda` | eldiario.es, 2026-11-02 (citing Incasòl deposit data) | REFUTED | — |
| `eldiario-temporada-saldo-963` | eldiario.es, 2026-11-02 (citing Incasòl deposit data) | SUPPORTED | — |
| `eldiario-temporada-titol` | eldiario.es, 2026-11-02 (citing Incasòl deposit data) | SUPPORTED | — |
| `eldiario-tensio-interanual` | eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits) | SUPPORTED | — |
| `eldiario-vivendes-2000` | eldiario.es, 2026-11-02 (quoting Sílvia Paneque on the cap's second anniversary) | UNVERIFIABLE | `stock` |
| `elindependiente-tasat-2t2026` | El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026) | SUPPORTED | — |
| `elindependiente-tasat-2t2026-antiguitat` | El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026) | UNVERIFIABLE | `vdp006_split` |
| `elindependiente-tasat-2t2026-ratxa` | El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026) | SUPPORTED | — |
| `elindependiente-tasat-2t2026-semestre` | El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026) | SUPPORTED | — |
| `elliberal-contratos-36-2026` | El Liberal, 2026-10-01 (citing Generalitat / Incasòl, compiled by ON Economía) | SUPPORTED | — |
| `elliberal-repunte-1t2026` | El Liberal, 2026-10-01 (citing Generalitat / Incasòl) | PARTIAL | — |
| `elmundo-euros-m2-interanual` | El Mundo, 2026-11-02 (citing Incasòl deposit data) | UNVERIFIABLE | `surface_m2` |
| `elmundo-idealista-preexistencia` | El Mundo, 2026-11-02 (quoting Idealista data) | UNVERIFIABLE | `listings` |
| `elmundo-temporada-interanual` | El Mundo, 2026-11-02 (citing Incasòl deposit data) | SUPPORTED | — |
| `elpais-3112-vigents` | El País, 2025-06-17 (quoting Sílvia Paneque) | UNVERIFIABLE | `stock` |
| `elpais-bcn-casi-1100` | El País, 2026-03-16 (citing the Generalitat's 3T2025 data) | REFUTED | — |
| `elpais-bcn-detall` | El País, 2025-06-17 (citing the Generalitat's one-year balance) | SUPPORTED | — |
| `elpais-cuota-temporada-3-281` | El País, 2026-03-16 (citing Incasòl deposits) | PARTIAL | — |
| `elpais-temporada-56` | El País, 2025-06-17 (quoting Sílvia Paneque) | PARTIAL | — |
| `elpais-temporada-cuota` | El País, 2025-06-17 (citing Incasòl deposits) | SUPPORTED | — |
| `elpais-tensionats-140` | El País, 2025-06-17 (citing the Generalitat's one-year balance) | PARTIAL | — |
| `elpais-topes-08` | El País, 2026-03-16 (citing Incasòl deposits) | SUPPORTED | — |
| `europapress-causas-1t2026` | Europa Press, 2026-09-24 (citing CGPJ 1T2026 lanzamientos) | SUPPORTED | — |
| `europapress-ccaa-lau` | Europa Press, 2026-09-24 (citing CGPJ 1T2026 lanzamientos) | SUPPORTED | — |
| `europapress-ccaa-totales` | Europa Press, 2026-09-24 (citing CGPJ 1T2026 lanzamientos) | SUPPORTED | — |
| `europapress-ine-ejecuciones` | Europa Press, 2026-09-24 (citing INE 2T2026 ejecuciones hipotecarias) | UNVERIFIABLE | `ine_ejecuciones` |
| `expansion-tasat-2t2026-capitals` | Expansión, 2026-09-17 (citing MIVAU valor tasado, 2T2026) | UNVERIFIABLE | `vdp006_municipal` |
| `expansion-tasat-2t2026-protegida` | Expansión, 2026-09-17 (citing MIVAU valor tasado, 2T2026) | SUPPORTED | — |
| `expansion-tasat-2t2026-tasacions` | Expansión, 2026-09-17 (citing MIVAU valor tasado, 2T2026) | UNVERIFIABLE | `appraisals` |
| `forbes-2025-headline` | Forbes España, titular 2026 | PARTIAL | — |
| `fotocasa-94pct` | Fotocasa, análisis acumulativo del alquiler (febrero 2025) | SUPPORTED | — |
| `fotocasa-esforc-50` | La Vanguardia, 2026-06-01 (citing Fotocasa's salary report for 2025) | UNVERIFIABLE | `wage_gross` |
| `generalitat-2025-rent-balance` | Ministerio de Vivienda + Generalitat, balance of 2025-03-14, reported by idealista/news (2025-03-19) | SUPPORTED | — |
| `gibobs-ejemplo-900-euros` | gibobs, 2026-11 (calculadora de actualización, consultada 2026-11-30) | SUPPORTED | — |
| `idealista-contratos-1t2025` | idealista/news, 2025-06-19, citing Generalitat (Incasòl) | PARTIAL | — |
| `idealista-demanda` | idealista/news, 2026-03-16 (citing idealista/data demand metrics) | UNVERIFIABLE | `listings` |
| `idealista-dos-anys-ciutats` | idealista/news, 2026-03-16 (citing idealista's asking-price index) | UNVERIFIABLE | `asking_index` |
| `idealista-esforc` | idealista/news, 2026-03-16 (citing idealista's effort-rate study) | UNVERIFIABLE | `asking_index` |
| `idealista-ipc-octubre-4-9` | idealista/news, 2026-11-13 (citing the INE CPI) | SUPPORTED | — |
| `idealista-irav-octubre-2026` | idealista/news, 2026-11-13 (citing the INE IRAV) | SUPPORTED | — |
| `idealista-irav-ratxa` | idealista/news, 2026-11-13 (citing the INE IRAV) | SUPPORTED | — |
| `idealista-oferta-temporal` | idealista/news, 2026-03-16 (citing idealista/data portal listings) | UNVERIFIABLE | `listings` |
| `idealista-preu-bcn-febrer` | idealista/news, 2026-03-16 (citing idealista's asking-price index) | UNVERIFIABLE | `asking_index` |
| `idealista-tarragona-159` | idealista/news, 2026-03-16 (citing idealista's asking-price index) | REFUTED | — |
| `idealista261-municipis` | idealista/news, 2026-03-16 (on the ZMRT's second anniversary) | PARTIAL | — |
| `istac-canarias-1t2026` | ISTAC (Gobierno de Canarias), 2026-05 (citing MIVAU valor tasado, 1T2026) | SUPPORTED | — |
| `lavanguardia-esforc-30` | La Vanguardia, 2026-06-09 (citing the Cofidis observatory, 6.185 interviews) | UNVERIFIABLE | `survey_microdata` |
| `metropoli-rotacio` | Metrópoli Abierta, 2026-11-02 (citing Incasòl deposit data) | SUPPORTED | — |
| `moncloa-caa-2t2026` | Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics) | UNVERIFIABLE | `cgpj_dump` |
| `moncloa-composicio-2t2026` | Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics) | PARTIAL | — |
| `moncloa-ejecucions-2t2026` | Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics) | UNVERIFIABLE | `cgpj_dump` |
| `moncloa-interanuals-2t2026` | Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics) | UNVERIFIABLE | `cgpj_dump` |
| `moncloa-lanzaments-2t2026` | Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics) | UNVERIFIABLE | `cgpj_dump` |
| `moncloa-record-bcn-interanual` | Moncloa.com, 2026-11-03 (citing Incasòl deposit data) | SUPPORTED | — |
| `moncloa-record-cbre-btr` | Moncloa.com, 2026-11-03 (citing CBRE) | UNVERIFIABLE | `cbre_btr` |
| `moncloa-record-descomposicio` | Moncloa.com, 2026-11-03 (citing Incasòl deposit data) | PARTIAL | — |
| `moncloa-record-euros-m2` | Moncloa.com, 2026-11-03 (citing Incasòl deposit data) | UNVERIFIABLE | `surface_m2` |
| `moncloa-record-volum-cat` | Moncloa.com, 2026-11-03 (citing Incasòl deposit data) | SUPPORTED | — |
| `moncloa-record-zmrt-escala` | Moncloa.com, 2026-11-03 | UNVERIFIABLE | `zmrt_listado` |
| `ocu-grafico-dos-meses` | OCU (fincas y casas), 2026-11-13 (the IRAV/IPC chart) | REFUTED | — |
| `ocu-ipc-octubre-4-9` | OCU (fincas y casas), 2026-11-13 (citing the INE CPI, IRAV of October) | PARTIAL | — |
| `ocu-irav-octubre-2-57` | OCU (fincas y casas), 2026-11-13 (citing the INE IRAV) | SUPPORTED | — |
| `publico-bcn-44-11409` | Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits) | SUPPORTED | — |
| `publico-compraventa-m2` | Público, 2026-11-02 (quoting the Departament de Territorio) | UNVERIFIABLE | `gov_tx_price` |
| `publico-esforc-hipoteca` | Público, 2026-11-02 (quoting the Departament de Territorio) | UNVERIFIABLE | `mortgage_effort` |
| `publico-esforc-hipoteca-estable` | Público, 2026-11-02 (quoting the Departament de Territorio) | SUPPORTED | — |
| `publico-expedients` | Público, 2026-11-02 (quoting the Departament de Territorio) | UNVERIFIABLE | `enforcement` |
| `publico-nivel-cat-877-81` | Público, 2026-11-02 (citing the Departament de Territori on Incasòl deposits) | UNVERIFIABLE | `unsuppressed` |
| `publico-parque-800` | Público, 2026-11-02 (quoting the Departament de Territorio) | UNVERIFIABLE | `stock` |
| `publico-pisos-venda-18` | Público, 2026-11-02 (quoting the Departament de Territorio) | UNVERIFIABLE | `listings` |
| `publico-saldo-23512` | Público, 2026-11-02 (quoting the Departament de Territorio) | REFUTED | — |
| `publico-saldo-2t-2512` | Público, 2026-11-02 (quoting the Departament de Territorio) | SUPPORTED | — |
| `publico-sin-tope-584-648` | Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits) | UNVERIFIABLE | `unsuppressed` |
| `publico-temporada-963-tercer` | Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits) | SUPPORTED | — |
| `publico-temporada-semestre-405` | Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits) | REFUTED | — |
| `publico-tensio-07-894` | Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits) | SUPPORTED | — |
| `xataka-bcn-parque-activo` | Xataka Magnet, 2026-11 | UNVERIFIABLE | `stock` |
| `xataka-bcn-renta-44` | Xataka Magnet, 2026-11 (citing Incasòl deposit data) | SUPPORTED | — |
| `xataka-cigna-temporada` | Xataka Magnet, 2026-11 (quoting Cigna) | REFUTED | — |
| `xataka-fedea-anuncios` | Xataka Magnet, 2026-11 (quoting the Fedea study by Fernando Pinto) | UNVERIFIABLE | `listings` |
| `xataka-govern-saldo` | Xataka Magnet, 2026-11 (quoting the Generalitat's counter-argument) | SUPPORTED | — |
| `xataka-superficie-711` | Xataka Magnet, 2026-11 (quoting Crónica Global, citing the Ayuntamiento) | UNVERIFIABLE | `surface_m2` |
| `xataka-zones-tensionades` | Xataka Magnet, 2026-11 (citing the Generalitat's balance of the cap) | PARTIAL | — |
| `zmrt-national-scale` | Filtrent, 2026 (citando BOE-A-2026-9175) | UNVERIFIABLE | `zmrt_national` |
