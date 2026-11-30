"""National housing completions pilot; country definitions are not harmonised."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from html.parser import HTMLParser

from .europe import COUNTRIES, _categories

YEARS = range(2021, 2026)
SOURCES = {
    "DE": (
        "Destatis",
        "https://www.destatis.de/EN/Themes/Economic-Sectors-Enterprises/"
        "Construction/Tables/construction-work.html",
        "html",
    ),
    "IE": (
        "Central Statistics Office (Ireland)",
        "https://ws.cso.ie/public/api.restful/PxStat.Data.Cube_API.ReadDataset/"
        "NDQ01/JSON-stat/2.0/en",
        "json",
    ),
    "PT": (
        "INE Portugal",
        "https://www.ine.pt/ine/json_indicador/pindica.jsp"
        "?op=2&varcd=0000076&lang=PT&Dim1="
        + ",".join(f"S7A{y}" for y in YEARS)
        + "&Dim2=PT&Dim3=T",
        "json",
    ),
}
SCOPE = {
    "DE": "Viviendas en edificios nuevos; excluye obras en edificios existentes",
    "ES": "Viviendas libres terminadas y calificaciones definitivas de protegidas",
    "IE": "Viviendas nuevas; estimación basada en conexiones eléctricas y ajustes del CSO",
    "PT": "Viviendas familiares en construcciones nuevas; estimación anual",
}


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table = []
        elif self.table is not None:
            if tag == "tr":
                self.row = []
            elif tag in {"td", "th", "caption"}:
                self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th", "caption"} and self.cell is not None:
            text = " ".join("".join(self.cell).split())
            if tag == "caption":
                self.table.append([text])
            elif self.row is not None:
                self.row.append(text)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def count(value):
    if value is None or value in ("", "-", "–", ".", "..", ":", "n/a"):
        return None
    if isinstance(value, str) and re.fullmatch(r"[0-9]+|[0-9]{1,3}(,[0-9]{3})+", value):
        return int(value.replace(",", ""))
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 <= value < float("inf")
        and value % 1 == 0
    ):
        return int(value)
    raise ValueError(f"Invalid completion count: {value!r}")


def _only(rows, match, what):
    found = [r for r in rows if match(r)]
    if len(found) != 1:
        raise ValueError(f"Destatis: expected exactly one {what}, found {len(found)}")
    return found[0]


def germany(payload):
    parser = _Tables()
    parser.feed(payload.decode())
    table = _only(
        parser.tables,
        lambda t: ["Construction work completed in Germany"] in t,
        "table captioned 'Construction work completed in Germany'",
    )
    heading = _only(
        table, lambda r: r[:2] == ["Specification", "Unit"], "Specification/Unit header row"
    )
    starts = [i for i, r in enumerate(table) if r == ["Construction of new buildings"]]
    if len(starts) != 1:
        raise ValueError(
            f"Destatis: expected exactly one 'Construction of new buildings' section, "
            f"found {len(starts)}"
        )
    section = []
    for r in table[starts[0] + 1 :]:
        if len(r) == 1:
            break
        section.append(r)
    dwellings = _only(
        section, lambda r: r[:2] == ["Dwellings", "Number"], "Dwellings/Number row of new buildings"
    )
    if len(dwellings) != len(heading):
        raise ValueError(
            f"Destatis: the Dwellings row has {len(dwellings)} columns, "
            f"the year header {len(heading)}"
        )
    values = {}
    for y, v in zip(heading[2:], dwellings[2:], strict=True):
        try:
            values[int(y)] = count(v)
        except ValueError:
            raise ValueError(f"Destatis: unexpected year column {y!r}") from None
    return {y: values.get(y) for y in YEARS}


def ireland(payload):
    j = json.loads(payload)
    names = ["STATISTIC", "TLIST(Q1)", "C02342V02816"]
    if j["id"] != names:
        raise ValueError("Unexpected CSO dimensions")
    codes = [_categories(j, n, s) for n, s in zip(names, j["size"], strict=True)]
    if j["dimension"][names[0]]["category"]["label"]["NDQ01"] != "New Dwelling Completions":
        raise ValueError("Unexpected CSO measure")
    if j["dimension"][names[2]]["category"]["label"]["-"] != "All house types":
        raise ValueError("Unexpected CSO denominator")
    data = j["value"]
    result = {}
    for y in YEARS:
        quarters = []
        for q in range(1, 5):
            period = f"{y}{q}"
            if period not in codes[1]:
                break
            offset = codes[0].index("NDQ01") * len(codes[1]) + codes[1].index(period)
            offset = offset * len(codes[2]) + codes[2].index("-")
            quarters.append(
                count(data[offset] if isinstance(data, list) else data.get(str(offset)))
            )
        result[y] = sum(quarters) if len(quarters) == 4 and None not in quarters else None
    return result


def portugal(payload):
    (obj,) = json.loads(payload)
    if obj["IndicadorCod"] != "0000076" or "Anual" not in obj["IndicadorDsg"]:
        raise ValueError("Unexpected INE Portugal indicator")
    result = dict.fromkeys(YEARS)
    for year, rows in obj["Dados"].items():
        y = int(year)
        if y not in result:
            raise ValueError(f"Unexpected INE Portugal year {y}")
        (cell,) = rows
        if cell["geocod"] != "PT" or cell["dim_3"] != "T":
            raise ValueError("Unexpected INE Portugal geography or dwelling type")
        result[y] = count(cell.get("valor"))
    return result


PARSERS = {"DE": germany, "IE": ireland, "PT": portugal}


def spain(rows):
    by_unit = defaultdict(list)
    for r in rows:
        if r["anyo"] in YEARS and r["estado"] == "Terminadas":
            by_unit[r["anyo"], r["tipo"]].append(r["viviendas"])
    result = {}
    for year in YEARS:
        free = by_unit[year, "Libre"]
        protected = by_unit[year, "Protegida"]
        valid = len(free) == len(protected) == 52 * 12 and None not in free + protected
        result[year] = sum(free) + sum(protected) if valid else None
    return result


def build_rows(series):
    return [
        {
            "geo": geo,
            "pais": COUNTRIES[geo],
            "anyo": y,
            "terminadas": series[geo][y],
            "alcance": SCOPE[geo],
        }
        for geo in sorted(SCOPE)
        for y in YEARS
    ]
