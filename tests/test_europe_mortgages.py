from statistics import mean

import pytest

from spanish_housing.europe_mortgages import (
    ALTERNATIVE_TERMS,
    KEY_TAIL,
    TERM_MONTHS,
    add_mortgage_scenario,
    annual_rates,
    payment_change_pct,
    payment_factor,
)


def fixture_csv(area="ES", missing_month=None, duplicate=False):
    header = (
        "KEY,REF_AREA,UNIT,UNIT_MULT,OBS_CONF,BREAKS,OBS_PRE_BREAK,TIME_PERIOD,OBS_STATUS,OBS_VALUE"
    )
    rows = []
    for m in range(1, 13):
        observation = "Q," if m == missing_month else f"A,{m / 10}"
        rows.append(f"MIR.M.{area}.{KEY_TAIL},{area},PCPA,0,F,,,2015-{m:02},{observation}")
    return "\n".join([header, *rows, *([rows[0]] if duplicate else [])]).encode()


def test_annual_rates_require_all_months_and_map_greece():
    assert annual_rates(fixture_csv("GR")) == {
        ("EL", 2015): (mean(m / 10 for m in range(1, 13)), 12)
    }
    assert annual_rates(fixture_csv(missing_month=4)) == {("ES", 2015): (None, 11)}
    with pytest.raises(ValueError, match="duplicate"):
        annual_rates(fixture_csv(duplicate=True))
    with pytest.raises(ValueError, match="Unexpected ECB series"):
        annual_rates(fixture_csv().replace(b"PCPA", b"EUR"))


@pytest.mark.parametrize("rate", [0, 1.5, 5])
@pytest.mark.parametrize("months", [TERM_MONTHS, *(t * 12 for t in ALTERNATIVE_TERMS)])
def test_annuity_payment_reduces_balance_to_zero(rate, months):
    month_rate = (1 + rate / 100) ** (1 / 12) - 1
    balance = 1.0
    for _ in range(months):
        balance = balance * (1 + month_rate) - payment_factor(rate, months)
    assert balance == pytest.approx(0, abs=1e-12)


def test_scenario_preserves_baseline_and_leaves_missing_inputs_blank():
    rows = [
        dict(geo=geo, anyo=year, precio_sobre_renta_desde_base_pct=value)
        for geo, year, value in (
            ("ES", 2015, 0),
            ("ES", 2025, 20),
            ("FI", 2025, 20),
            ("PT", 2025, None),
            ("PL", 2025, 20),
        )
    ]
    rates = {
        ("ES", 2015): (2, 12),
        ("ES", 2025): (2, 12),
        ("FI", 2025): (None, 11),
        ("PT", 2015): (2, 12),
        ("PT", 2025): (3, 12),
    }
    add_mortgage_scenario(rows, rates)
    field = "cuota_sobre_renta_desde_base_pct"
    assert rows[0][field] == 0
    assert rows[1][field] == pytest.approx(20)
    assert all(row[field] is None for row in rows[2:])
    assert [row["meses_tipo_hipoteca"] for row in rows] == [12, 12, 11, 12, None]

    for years in ALTERNATIVE_TERMS:
        alternative = f"cuota_sobre_renta_{years}a_pct"
        assert rows[0][alternative] == 0
        assert rows[1][alternative] == pytest.approx(20)
        assert all(row[alternative] is None for row in rows[2:])


def test_longer_terms_are_more_sensitive_to_the_rate_in_this_scenario():
    shorter, longer = (t * 12 for t in ALTERNATIVE_TERMS)
    assert payment_change_pct(20, 3, 2, shorter) < payment_change_pct(20, 3, 2, longer)
    assert payment_change_pct(20, 1, 2, shorter) > payment_change_pct(20, 1, 2, longer)
