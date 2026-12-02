"""Build the offline national permits pilot from a dedicated Eurostat capture.

Capture once: python explorations/national_permits.py .amp/in/national-permits --capture
Rebuild offline: python explorations/national_permits.py .amp/in/national-permits
"""

import argparse
import csv
import json
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from spanish_housing import europe, manifest

COUNTRIES = {"ES": "Spain", "PT": "Portugal", "IE": "Ireland", "EL": "Greece"}
COLORS = ("#b13924", "#235d9f", "#00806a", "#79499b")
YEARS = range(2005, 2026)
SERIES = {series.dataset: series for series in europe.SERIES}
POPULATION, PERMITS = SERIES["demo_pjan"], SERIES["sts_cobp_a"]


def query(series):
    params = {
        "lang": "EN",
        "freq": "A",
        **series.filters,
        "geo": tuple(COUNTRIES),
        "sinceTimePeriod": YEARS[0],
        "untilTimePeriod": YEARS[-1],
    }
    return europe.BASE + series.dataset + "?" + urlencode(params, doseq=True)


def capture(inputs):
    # Fetch into memory first; never overwrite an earlier capture.
    if inputs.exists():
        raise FileExistsError(inputs)
    responses = {}
    for series in (POPULATION, PERMITS):
        url = query(series)
        with urlopen(url, timeout=60) as response:  # noqa: S310 (fixed Eurostat endpoint)
            raw = response.read()
        payload = json.loads(raw)
        europe.decode(payload, series, years=YEARS)
        responses[series.dataset] = (
            raw,
            {
                "url": url,
                "publisher": "Eurostat",
                "accessed_utc": datetime.now(UTC).isoformat(),
                "publisher_updated": payload["updated"],
            },
        )
    inputs.mkdir(parents=True)
    sources = {}
    for dataset, (raw, metadata) in responses.items():
        path = inputs / f"{dataset}.json"
        path.write_bytes(raw)
        sources[dataset] = {**metadata, "sha256": manifest.sha256(path)}
    (inputs / "sources.json").write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")


def observations(inputs, series, sources):
    path = inputs / f"{series.dataset}.json"
    source = sources[series.dataset]
    if source["url"] != query(series) or source["sha256"] != manifest.sha256(path):
        raise ValueError(f"{series.dataset}: captured query or hash does not match")
    decoded = europe.decode(json.loads(path.read_bytes()), series, years=YEARS)
    if {geo for geo, _, _ in decoded} - COUNTRIES.keys():
        raise ValueError(f"{series.dataset}: unexpected country in capture")
    return decoded


def read_rows(inputs):
    sources = json.loads((inputs / "sources.json").read_bytes())
    populations = observations(inputs, POPULATION, sources)
    permits = observations(inputs, PERMITS, sources)
    rows = []
    for geo in COUNTRIES:
        for year in YEARS:
            units, permits_flag = permits.get((geo, year, PERMITS.metrics[0]), (None, None))
            people, population_flag = populations.get(
                (geo, year, POPULATION.metrics[0]), (None, None)
            )
            rows.append(
                {
                    "geo": geo,
                    "year": year,
                    "authorised_thousands": units,
                    "population_jan1": people,
                    "permits_flag": permits_flag,
                    "population_flag": population_flag,
                    "authorised_per_1000": units * 1_000_000 / people
                    if units is not None and people
                    else None,
                }
            )
    return rows


def chart(rows):
    # Zero baseline and a common scale make levels comparable across countries.
    maximum = max((row["authorised_per_1000"] or 0 for row in rows), default=0)
    tick = 5
    top = max(tick, tick * ((int(maximum) // tick) + 1))
    svg = []
    for level in range(0, top + 1, tick):
        y = 322 - 300 * level / top
        svg.append(f'<path d="M52 {y}H855" stroke="#d3dbe3"/>')
        svg.append(f'<text x="40" y="{y + 4}" text-anchor="end">{level}</text>')
    for year in YEARS[::5]:
        x = 52 + 40 * (year - YEARS[0])
        svg.append(f'<text x="{x}" y="350" text-anchor="middle">{year}</text>')
    legend = []
    for (geo, name), color in zip(COUNTRIES.items(), COLORS, strict=True):
        legend.append(f'<li style="border-color:{color}">{name}</li>')
        points = []
        previous = None
        for row in (row for row in rows if row["geo"] == geo):
            rate = row["authorised_per_1000"]
            if rate is None:
                previous = None
                continue
            flags = " / ".join(row[key] or "–" for key in ("permits_flag", "population_flag"))
            x, y = 52 + 40 * (row["year"] - YEARS[0]), 322 - 300 * rate / top
            if previous is not None and "b" not in flags:
                px, py = previous
                svg.append(f'<path d="M{px} {py}L{x} {y}" stroke="{color}" stroke-width="2.5"/>')
            previous = x, y
            fill = "white" if "p" in flags or "b" in flags else color
            title = escape(f"{name}, {row['year']}: {rate:.2f} per 1,000. Flags: {flags}")
            points.append(
                f'<circle cx="{x}" cy="{y}" r="4" fill="{fill}" stroke="{color}" '
                f'stroke-width="2"><title>{title}</title></circle>'
            )
        svg.extend(points)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>National dwelling authorisations</title><style>
body {{max-width:900px;margin:0 auto;padding:clamp(16px,4vw,36px);color:#172a3a;
font:16px/1.45 system-ui,sans-serif;background:#fff}}
h1 {{font-size:clamp(24px,4vw,36px);line-height:1.15;margin:0 0 6px}}
p {{margin:8px 0;color:#415467}} .unit {{font-weight:650}}
ul {{display:flex;gap:12px 20px;flex-wrap:wrap;list-style:none;padding:0;margin:16px 0 0}}
li {{border-left:5px solid;padding-left:7px}} svg {{width:100%;display:block;font-size:17px}}
.note {{font-size:14px;border-top:1px solid #d3dbe3;padding-top:10px}}
</style></head><body>
<h1>National dwelling authorisations, 2005–2025</h1>
<p class="unit">Dwellings authorised per 1,000 residents</p>
<ul>{"".join(legend)}</ul>
<svg viewBox="0 0 880 362" role="img" aria-label="Annual rates for four countries; values in CSV">
{"".join(svg)}
</svg>
<p class="note">Open markers: provisional observation or series break. Lines are not joined
across breaks. These are authorisations in residential buildings excluding residences for
communities, not completions. Sources: Eurostat <code>sts_cobp_a</code> and
<code>demo_pjan</code>.</p>
</body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--capture", action="store_true", help="capture inputs only, then exit")
    args = parser.parse_args()
    inputs = args.directory / "inputs"
    if args.capture:
        capture(inputs)
        return
    rows = read_rows(inputs)
    with (args.directory / "country_year.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (args.directory / "chart.html").write_text(chart(rows), encoding="utf-8")


if __name__ == "__main__":
    main()
