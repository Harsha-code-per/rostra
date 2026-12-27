"""Indian statutory deductions. Every rate and slab lives here, dated, so a rule change is a data change.

Secondary sources were used for the professional tax slabs; have an accountant confirm your state before going live.
"""
from calendar import monthrange
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Optional

PAISA, RUPEE = Decimal("0.01"), Decimal("1")

PF_RATE = Decimal("0.12")
PF_CEILINGS = [(date(2014, 9, 1), Decimal(15000)), (date(2026, 9, 17), Decimal(25000))]  # S.O. 5109(E)
PF_ADMIN_AND_EDLI_RATE = Decimal("0.01")  # employer only: 0.5% EDLI + 0.5% admin
ESI_EMPLOYEE_RATE, ESI_EMPLOYER_RATE = Decimal("0.0075"), Decimal("0.0325")
ESI_WAGE_LIMIT = Decimal(21000)

STATES = {
    "AN": "Andaman and Nicobar Islands", "AP": "Andhra Pradesh", "AR": "Arunachal Pradesh", "AS": "Assam", "BR": "Bihar",
    "CH": "Chandigarh", "CG": "Chhattisgarh", "DN": "Dadra and Nagar Haveli and Daman and Diu", "DL": "Delhi", "GA": "Goa",
    "GJ": "Gujarat", "HR": "Haryana", "HP": "Himachal Pradesh", "JK": "Jammu and Kashmir", "JH": "Jharkhand",
    "KA": "Karnataka", "KL": "Kerala", "LA": "Ladakh", "LD": "Lakshadweep", "MP": "Madhya Pradesh", "MH": "Maharashtra",
    "MN": "Manipur", "ML": "Meghalaya", "MZ": "Mizoram", "NL": "Nagaland", "OD": "Odisha", "PY": "Puducherry",
    "PB": "Punjab", "RJ": "Rajasthan", "SK": "Sikkim", "TN": "Tamil Nadu", "TS": "Telangana", "TR": "Tripura",
    "UP": "Uttar Pradesh", "UK": "Uttarakhand", "WB": "West Bengal",
}
NO_PROFESSIONAL_TAX = {"AR", "CH", "DL", "HP", "HR", "JK", "OD", "RJ", "UK", "UP"}

# state -> [(in force from, [(earning more than, tax)], February tax for the top slab)]
_MONTHLY_SLABS = {
    "AP": [(date(2000, 1, 1), [(15000, 150), (20000, 200)], None)],
    "AS": [(date(2025, 4, 1), [(15000, 180), (24999.99, 208)], None)],
    "GJ": [(date(2022, 4, 1), [(12000, 200)], None)],
    "KA": [(date(2023, 4, 1), [(24999.99, 200)], 300)],
    "MH": [(date(2023, 7, 1), [(7500, 175), (10000, 200)], 300)],
    "TS": [(date(2000, 1, 1), [(15000, 150), (20000, 200)], None)],
    "WB": [
        (date(2000, 1, 1), [(10000, 110), (15000, 130), (25000, 150), (40000, 200)], None),
        (date(2026, 10, 1), [(20000, 100), (30000, 140), (50000, 170), (100000, 208)], None),
    ],
}
# Charged once per half-year (April-September, October-March) on that half-year's income.
_HALF_YEARLY_SLABS = {
    "KL": [(11999.99, 320), (17999.99, 450), (29999.99, 600), (44999.99, 750), (99999.99, 1000), (124999.99, 1250)],
    "TN": [(21000, 180), (30000, 425), (45000, 930), (60000, 1025), (75000, 1250)],  # Greater Chennai rates
}
_MP_ANNUAL_SLABS = [(225000, 125, 125), (300000, 166, 174), (400000, 208, 212)]  # income above, monthly, March


def money(value) -> Decimal:
    return Decimal(value).quantize(PAISA, ROUND_HALF_UP)


def _slab(income: Decimal, slabs) -> int:
    return next((tax for above, tax in reversed(slabs) if income > Decimal(str(above))), 0)


def pf_ceiling(year: int, month: int) -> Decimal:
    """Monthly PF wage ceiling; a month in which it changed is weighted by days."""
    days = monthrange(year, month)[1]
    per_day = [next(c for start, c in reversed(PF_CEILINGS) if start <= date(year, month, d)) for d in range(1, days + 1)]
    return money(sum(per_day) / days)


def pf_contribution(pf_wages: Decimal, year: int, month: int, capped: bool) -> Decimal:
    base = min(pf_wages, pf_ceiling(year, month)) if capped else pf_wages
    return (base * PF_RATE).quantize(RUPEE, ROUND_HALF_UP)


def esi_contribution(wages: Decimal, rate: Decimal) -> Decimal:
    return (wages * rate).quantize(RUPEE, ROUND_CEILING)


def half_year_start(year: int, month: int) -> date:
    """April-September and October-March: ESI contribution periods and half-yearly professional tax."""
    if month < 4:
        return date(year - 1, 10, 1)
    return date(year, 4 if month < 10 else 10, 1)


def is_half_yearly(state: Optional[str]) -> bool:
    return state in _HALF_YEARLY_SLABS


def knows_professional_tax(state: Optional[str]) -> bool:
    return state in NO_PROFESSIONAL_TAX or state in _MONTHLY_SLABS or state in _HALF_YEARLY_SLABS or state == "MP"


def professional_tax(
    state: Optional[str], year: int, month: int, gross: Decimal, half_year_income: Decimal = Decimal(0), last_month: bool = False
) -> Decimal:
    if state in _HALF_YEARLY_SLABS:
        due = month in (3, 9) or last_month
        return Decimal(_slab(half_year_income, _HALF_YEARLY_SLABS[state]) if due else 0)
    if state == "MP":
        monthly = next(((m, march) for above, m, march in reversed(_MP_ANNUAL_SLABS) if gross * 12 > above), (0, 0))
        return Decimal(monthly[month == 3])
    versions = [v for v in _MONTHLY_SLABS.get(state, []) if v[0] <= date(year, month, 1)]
    if not versions:
        return Decimal(0)
    _, slabs, february = versions[-1]
    tax = _slab(gross, slabs)
    return Decimal(february if february and month == 2 and tax == slabs[-1][1] else tax)


# Income tax on salary, new regime (the default one). In force since April 2025 and unchanged for 2026-27.
INCOME_TAX_FROM, INCOME_TAX_CHECKED_UNTIL = date(2025, 4, 1), date(2027, 3, 31)
STANDARD_DEDUCTION = Decimal(75_000)
_TAX_SLABS = [(400_000, 5), (800_000, 10), (1_200_000, 15), (1_600_000, 20), (2_000_000, 25), (2_400_000, 30)]  # above, percent
_TAX_FREE_UP_TO = Decimal(1_200_000)
_SURCHARGES = [(5_000_000, 10), (10_000_000, 15), (20_000_000, 25)]
_CESS = Decimal("1.04")


def tax_year_start(year: int, month: int) -> date:
    return date(year - (month < 4), 4, 1)


def _slab_tax(taxable: Decimal) -> Decimal:
    tax, below = Decimal(0), 0
    for above, percent in _TAX_SLABS:
        tax += max(Decimal(0), taxable - above) * (percent - below) / 100
        below = percent
    return tax


def income_tax(taxable: Decimal) -> Decimal:
    """Tax for a whole year on income after the standard deduction, with surcharge and cess."""
    if taxable <= _TAX_FREE_UP_TO:
        return Decimal(0)
    # Marginal relief: a rupee above a limit never costs more than that rupee.
    tax, percent = min(_slab_tax(taxable), taxable - _TAX_FREE_UP_TO), 0
    for limit, more in _SURCHARGES:
        if taxable > limit:
            at_limit = _slab_tax(Decimal(limit)) * (100 + percent) / 100
            tax = min(_slab_tax(taxable) * (100 + more) / 100, at_limit + taxable - limit)
            percent = more
    return (tax * _CESS).quantize(RUPEE, ROUND_HALF_UP)
