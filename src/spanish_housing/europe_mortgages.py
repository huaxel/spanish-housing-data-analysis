"""ECB new-business mortgage rates and a constant-term payment scenario."""

import csv
import math
import re
from collections import defaultdict
from io import StringIO
from statistics import mean

from spanish_housing.europe import FIRST_YEAR, LAST_YEAR

# Euro-area membership in January 2015; the ECB uses GR rather than EL.
ECB_AREAS = (
    "AT",
    "BE",
    "CY",
    "DE",
    "EE",
    "ES",
    "FI",
    "FR",
    "GR",
    "IE",
    "IT",
    "LT",
    "LU",
    "LV",
    "MT",
    "NL",
    "PT",
    "SI",
    "SK",
)
KEY_TAIL = "B.A2C.A.R.A.2250.EUR.N"
URL = (
    f"https://data-api.ecb.europa.eu/service/data/MIR/M.{'+'.join(ECB_AREAS)}.{KEY_TAIL}"
    f"?startPeriod={FIRST_YEAR}-01&endPeriod={LAST_YEAR}-12&format=csvdata"
)
TERM_MONTHS = 300
ALTERNATIVE_TERMS = (15, 35)


def annual_rates(payload: bytes) -> dict:
    """Return (mean rate, observed months); require all 12 observed months for a mean."""
    months = defaultdict(dict)
    for row in csv.DictReader(StringIO(payload.decode("utf-8-sig"))):
        area = row["REF_AREA"]
        if (
            area not in ECB_AREAS
            or row["KEY"] != f"MIR.M.{area}.{KEY_TAIL}"
            or row["UNIT"] != "PCPA"
            or row["UNIT_MULT"] != "0"
            or row["OBS_CONF"] != "F"
            or row["BREAKS"]
            or row["OBS_PRE_BREAK"]
        ):
            raise ValueError("Unexpected ECB series, units, confidentiality or break")
        date = row["TIME_PERIOD"]
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", date):
            raise ValueError(f"Invalid ECB month: {date}")
        year, month = map(int, date.split("-"))
        group = months["EL" if area == "GR" else area, year]
        if not FIRST_YEAR <= year <= LAST_YEAR or month in group:
            raise ValueError(f"Out-of-window or duplicate ECB cell: {area} {date}")
        status, raw = row["OBS_STATUS"], row["OBS_VALUE"]
        if not raw and status == "Q":
            group[month] = None
        elif status == "A" and raw and math.isfinite(rate := float(raw)) and rate > -100:
            group[month] = rate
        else:
            raise ValueError(f"Unexpected ECB observation: {area} {date} {status} {raw}")
    if not any(rate is not None for group in months.values() for rate in group.values()):
        raise ValueError("No observed ECB mortgage rates")
    result = {}
    for key, group in months.items():
        observed = [value for value in group.values() if value is not None]
        result[key] = (mean(observed) if len(observed) == 12 else None, len(observed))
    return result


def payment_factor(annual_rate_pct: float, term_months: int = TERM_MONTHS) -> float:
    """Monthly principal-and-interest payment per unit borrowed."""
    if term_months <= 0:
        raise ValueError("Mortgage term must be positive")
    monthly_log = math.log1p(annual_rate_pct / 100) / 12
    if monthly_log == 0:
        return 1 / term_months
    return math.expm1(monthly_log) / -math.expm1(-term_months * monthly_log)


def payment_change_pct(price_income, rate, base, term_months):
    if price_income is None or rate is None or base is None:
        return None
    factor_ratio = payment_factor(rate, term_months) / payment_factor(base, term_months)
    return 100 * ((1 + price_income / 100) * factor_ratio - 1)


def add_mortgage_scenario(rows: list[dict], rates: dict) -> None:
    areas = (set(ECB_AREAS) - {"GR"}) | {"EL"}
    for row in rows:
        geo, year = row["geo"], row["anyo"]
        rate, months = rates.get((geo, year), (None, 0 if geo in areas else None))
        base, base_months = rates.get((geo, FIRST_YEAR), (None, 0 if geo in areas else None))
        row["plazo_hipoteca_anyos"] = TERM_MONTHS // 12 if geo in areas else None
        row["tipo_hipoteca_pct"] = rate
        row["meses_tipo_hipoteca"] = months
        row["tipo_hipoteca_base_pct"] = base
        row["meses_tipo_hipoteca_base"] = base_months
        price_income = row["precio_sobre_renta_desde_base_pct"]
        row["cuota_sobre_renta_desde_base_pct"] = payment_change_pct(
            price_income, rate, base, TERM_MONTHS
        )
        for years in ALTERNATIVE_TERMS:
            row[f"cuota_sobre_renta_{years}a_pct"] = payment_change_pct(
                price_income, rate, base, years * 12
            )
