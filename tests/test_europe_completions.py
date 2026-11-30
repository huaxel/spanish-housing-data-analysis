import json

import pytest

from spanish_housing.europe_completions import germany, ireland, portugal, spain


def test_destatis_uses_dwellings_in_new_buildings_not_total_or_number_of_buildings():
    body = b"""<table><caption>Construction work completed in Germany</caption>
    <tr><th>Specification</th><th>Unit</th><th>2024</th><th>2025</th></tr>
    <tr><td>Total</td></tr>
    <tr><td>Dwellings, total</td><td>Number</td><td>251,937</td><td>206,586</td></tr>
    <tr><td>Construction of new buildings</td></tr>
    <tr><td>Buildings</td><td>Number</td><td>97,279</td><td>78,182</td></tr>
    <tr><td>Dwellings</td><td>Number</td><td>220,666</td><td>175,867</td></tr></table>"""
    assert germany(body) == {2021: None, 2022: None, 2023: None, 2024: 220666, 2025: 175867}


def test_destatis_names_the_table_it_cannot_find():
    renamed = b"""<table><caption>Construction work completed</caption>
    <tr><th>Specification</th><th>Unit</th><th>2025</th></tr>
    <tr><td>Construction of new buildings</td></tr>
    <tr><td>Dwellings</td><td>Number</td><td>175,867</td></tr></table>"""
    with pytest.raises(ValueError, match="table captioned"):
        germany(renamed)


def test_destatis_names_a_missing_dwellings_row():
    body = b"""<table><caption>Construction work completed in Germany</caption>
    <tr><th>Specification</th><th>Unit</th><th>2025</th></tr>
    <tr><td>Construction of new buildings</td></tr>
    <tr><td>Dwellings, total</td><td>Number</td><td>206,586</td></tr></table>"""
    with pytest.raises(ValueError, match="Dwellings/Number"):
        germany(body)


def test_cso_totals_require_four_unadjusted_national_quarters():
    categories = {
        "STATISTIC": {"NDQ01": "New Dwelling Completions", "NDQ01C02": "Seasonally Adjusted"},
        "TLIST(Q1)": {str(n): str(n) for n in (20251, 20252, 20253, 20254, 20241, 20242, 20243)},
        "C02342V02816": {"06": "Single house", "-": "All house types"},
    }
    payload = {
        "id": list(categories),
        "size": [len(c) for c in categories.values()],
        "dimension": {
            n: {"category": {"index": list(c), "label": c}} for n, c in categories.items()
        },
        "value": [40, 100, 40, 101, 40, 0, 40, 103, 40, 100, 40, 101, 40, 102] + [99] * 14,
    }
    assert ireland(json.dumps(payload)) == {
        2021: None,
        2022: None,
        2023: None,
        2024: None,
        2025: 304,
    }
    payload["value"][5] = None
    assert ireland(json.dumps(payload))[2025] is None


def test_ine_portugal_accepts_only_national_annual_totals():
    obj = {
        "IndicadorCod": "0000076",
        "IndicadorDsg": "Anual",
        "Dados": {"2025": [{"geocod": "PT", "dim_3": "T", "valor": "27301"}]},
    }
    assert portugal(json.dumps([obj]))[2025] == 27301
    obj["Dados"]["2025"][0]["geocod"] = "PT17"
    with pytest.raises(ValueError, match="geography"):
        portugal(json.dumps([obj]))


def test_mivau_needs_complete_free_and_protected_months():
    free = {"anyo": 2025, "tipo": "Libre", "estado": "Terminadas", "viviendas": 2}
    protected = dict(free, tipo="Protegida", viviendas=1)
    rows = [free] * 624 + [protected] * 624
    assert spain(rows)[2025] == 1872
    assert spain(rows[:-1])[2025] is None
    assert spain(rows[:-1] + [dict(protected, viviendas=None)])[2025] is None
