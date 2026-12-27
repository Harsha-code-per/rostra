"""Pay rules (pure functions) and the month-end flow through the API."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.core.clock import month_bounds, today_ist
from app.core.statutory import half_year_start, income_tax, pf_ceiling, professional_tax
from app.models.attendance import Attendance, AttendanceStatus
from app.models.payroll import OneOffPayment
from app.services.calendar_service import WorkCalendar
from app.services.payroll_service import TaxYear, calculate_pay, count_days, inr, salary_components
from tests.test_security_regressions import _first_sign_in, _new_user, _tenant

D = Decimal


def lines(pay, side="deductions"):
    return {x["key"]: x["amount"] for x in pay[side]}


def test_components_always_add_up_to_the_wage():
    for wage in (0, 1, 5000, 12000, 33333.33, 50000, 250000):
        parts = salary_components(wage)
        assert sum(parts.values()) == D(str(wage)).quantize(D("0.01"))
        assert min(parts.values()) >= 0


def test_provident_fund_stops_at_the_ceiling_unless_the_company_pays_on_full_wages():
    assert lines(calculate_pay(20000, 2026, 12))["pf"] == 1800  # 12% of 15,000 (pay without HRA)
    assert lines(calculate_pay(75000, 2026, 12))["pf"] == 3000
    assert lines(calculate_pay(75000, 2026, 12, pf_capped=False))["pf"] == 6750
    assert "pf" not in lines(calculate_pay(75000, 2026, 12, pf=False))


def test_provident_fund_ceiling_follows_its_dates():
    assert pf_ceiling(2026, 8) == 15000
    assert pf_ceiling(2026, 9) == D("19666.67")  # 16 days at 15,000 and 14 at 25,000
    assert pf_ceiling(2026, 10) == 25000


def test_esi_rounds_up_to_the_next_rupee():
    pay = calculate_pay(20010, 2026, 12, esi=True)  # 15,007.50 counts
    assert lines(pay)["esi"] == 113  # 112.56
    assert lines(pay, "employer")["esi"] == 488  # 487.74


@pytest.mark.parametrize(
    "state,month,gross,tax",
    [
        ("KA", 12, 24999, 0), ("KA", 12, 25000, 200), ("KA", 2, 25000, 300),
        ("MH", 12, 7500, 0), ("MH", 12, 9000, 175), ("MH", 2, 9000, 175), ("MH", 12, 10001, 200), ("MH", 2, 50000, 300),
        ("TS", 12, 15000, 0), ("TS", 12, 18000, 150), ("TS", 12, 20001, 200),
        ("GJ", 12, 12000, 0), ("GJ", 12, 12001, 200),
        ("WB", 9, 15001, 130), ("WB", 10, 15001, 0), ("WB", 10, 100001, 208),
        ("MP", 12, 18750, 0), ("MP", 12, 50000, 208), ("MP", 3, 50000, 212),
        ("DL", 12, 90000, 0), (None, 12, 90000, 0),
    ],
)
def test_professional_tax_by_state(state, month, gross, tax):
    assert professional_tax(state, 2026, month, D(gross)) == tax


def test_half_yearly_professional_tax_is_taken_once():
    income = D(300000)
    assert professional_tax("TN", 2026, 12, D(50000), income) == 0
    assert professional_tax("TN", 2027, 3, D(50000), income) == 1250
    assert professional_tax("TN", 2026, 12, D(50000), D(40000), last_month=True) == 425
    assert half_year_start(2027, 2) == date(2026, 10, 1) and half_year_start(2026, 9) == date(2026, 4, 1)


def test_net_pay_never_goes_below_zero_and_every_line_says_why():
    pay = calculate_pay(30000, 2026, 12, state="KA", tds=99999)
    assert pay["net_salary"] == 0
    assert all(x["why"] for side in ("earnings", "deductions", "employer") for x in pay[side])
    assert calculate_pay(50000, 2026, 12, paid_days=D(0), state="KA", tds=500)["net_salary"] == 0


def test_low_wages_do_not_claim_the_full_standard_allowance():
    earnings = {x["key"]: x for x in calculate_pay(18000, 2026, 12)["earnings"]}
    assert "fixed_allowance" not in earnings
    assert earnings["standard_allowance"]["amount"] < 4167 and "4,167" not in earnings["standard_allowance"]["why"]


def test_rupees_use_indian_grouping():
    assert [inr(x) for x in (0, 999, 1000, 125000, "12345678.5")] == ["₹0", "₹999", "₹1,000", "₹1,25,000", "₹1,23,45,678.50"]


def test_work_week_and_holidays():
    december = month_bounds(2026, 12)
    holiday = {date(2026, 12, 25)}
    assert len(WorkCalendar("MON_FRI", set()).working_days(*december)) == 23
    assert len(WorkCalendar("MON_FRI", holiday).working_days(*december)) == 22
    assert len(WorkCalendar("MON_SAT", holiday).working_days(*december)) == 26
    alternate = WorkCalendar("ALT_SAT", set())
    assert [d.day for d in alternate.working_days(*december) if d.weekday() == 5] == [5, 19]


def test_days_are_counted_once_each():
    cal = WorkCalendar("MON_FRI", set())
    start, end = month_bounds(2026, 11)  # 21 working days
    working = cal.working_days(start, end)
    rec = {d: Attendance(work_date=d, status=AttendanceStatus.PRESENT) for d in working}
    rec[working[0]].status = AttendanceStatus.HALF_DAY
    rec[working[1]].status = AttendanceStatus.ABSENT
    del rec[working[2]], rec[working[3]]
    c = count_days(cal, start, end, rec, [(working[3], working[3], True, False), (working[4], working[4], False, False)], date(2026, 12, 5))
    assert (c["present_days"], c["paid_leave_days"], c["loss_of_pay_days"]) == (D("17.5"), 1, D("2.5"))
    assert c["unrecorded_days"] == 1 and c["paid_days"] == D("27.5")
    # nobody is marked absent for days that have not happened, and a month without a single worked day pays nothing
    assert count_days(cal, start, end, {}, [], start)["paid_days"] == 30
    assert count_days(cal, start, end, {}, [], date(2026, 12, 5))["paid_days"] == 0


def test_half_day_leave_counts_each_half_on_its_own():
    cal = WorkCalendar("MON_FRI", set())
    start, end = month_bounds(2026, 11)
    day = cal.working_days(start, end)[0]

    def count(status, paid):
        rec = {d: Attendance(work_date=d, status=AttendanceStatus.PRESENT) for d in cal.working_days(start, end)}
        if status:
            rec[day].status = status
        else:
            del rec[day]
        c = count_days(cal, start, end, rec, [(day, day, paid, True)], date(2026, 12, 5))
        return c["present_days"] - 20, c["paid_leave_days"], c["loss_of_pay_days"], c["unrecorded_days"]

    for worked in (AttendanceStatus.PRESENT, AttendanceStatus.HALF_DAY):
        assert count(worked, True) == (D("0.5"), D("0.5"), 0, 0)
        assert count(worked, False) == (D("0.5"), 0, D("0.5"), 0)
    assert count(None, True) == (0, D("0.5"), D("0.5"), 1)
    assert count(AttendanceStatus.ABSENT, False) == (0, 0, 1, 0)


# ---- through the API ------------------------------------------------------
def last_month() -> date:
    return today_ist().replace(day=1) - timedelta(days=1)


async def _company(client, wage=60000, **settings):
    """A company with one employee who joined before last month."""
    _, admin, *_ = await _tenant(client)
    user = _new_user(wage=wage, joining_date=str(last_month().replace(day=1)))
    assert (await client.post("/api/v1/auth/register", json=user, headers=admin)).status_code == 201
    current = (await client.get("/api/v1/company/settings", headers=admin)).json()
    res = await client.put("/api/v1/company/settings", json={**current, "state": "KA", **settings}, headers=admin)
    assert res.status_code == 200, res.text
    return admin, user


async def _mark_present(client, admin, code, skip=0):
    start, end = month_bounds(last_month().year, last_month().month)
    working = WorkCalendar("MON_FRI", set()).working_days(start, end)
    for d in working[skip:]:
        res = await client.put("/api/v1/attendance/override", json={"employee_id": code, "work_date": str(d), "status": "PRESENT"}, headers=admin)
        assert res.status_code == 200, res.text
    return end.day


async def test_closing_a_month_freezes_it(client: AsyncClient):
    admin, user = await _company(client)
    code, period = user["employee_id"], {"year": last_month().year, "month": last_month().month}
    month_days = await _mark_present(client, admin, code, skip=1)

    register = (await client.get("/api/v1/payroll/register", params=period, headers=admin)).json()
    slip = next(s for s in register["payslips"] if s["employee_id"] == code)
    assert register["status"] == "OPEN" and slip["status"] == "ESTIMATE"
    assert slip["attendance_summary"]["paid_days"] == month_days - 1
    assert slip["gross_salary"] == pytest.approx(60000 * (month_days - 1) / month_days, abs=0.05)
    assert any(c["employee_id"] == code and "1 working day with no attendance" in c["text"] for c in register["checks"])

    closed = await client.post("/api/v1/payroll/runs", json=period, headers=admin)
    assert closed.status_code == 201, closed.text
    assert (await client.post("/api/v1/payroll/runs", json=period, headers=admin)).status_code == 409

    # nothing that would contradict an issued payslip is allowed
    day = str(last_month().replace(day=1))
    assert (await client.put(f"/api/v1/payroll/{code}/salary", json={"wage": 90000, "effective_from": day}, headers=admin)).status_code == 409
    override = {"employee_id": code, "work_date": str(last_month()), "status": "ABSENT"}
    assert (await client.put("/api/v1/attendance/override", json=override, headers=admin)).status_code == 409
    # a raise from this month leaves last month's payslip alone
    assert (await client.put(f"/api/v1/payroll/{code}/salary", json={"wage": 90000}, headers=admin)).status_code == 200

    me = await _first_sign_in(client, user["email"], user["password"])
    mine = (await client.get("/api/v1/payroll/me", params=period, headers=me)).json()
    assert mine["status"] == "FINAL" and mine["net_salary"] == slip["net_salary"] and mine["wage"] == 60000
    assert (await client.delete(f"/api/v1/payroll/runs/{period['year']}/{period['month']}", headers=me)).status_code == 403
    assert (await client.get("/api/v1/payroll/register", params=period, headers=me)).status_code == 403

    assert (await client.delete(f"/api/v1/payroll/runs/{period['year']}/{period['month']}", headers=admin)).json()["status"] == "OPEN"


async def test_payroll_cannot_close_without_a_state(client: AsyncClient):
    admin, _ = await _company(client, state=None)
    res = await client.post("/api/v1/payroll/runs", json={"year": last_month().year, "month": last_month().month}, headers=admin)
    assert res.status_code == 400 and "state" in res.json()["detail"]
    ahead = today_ist() + timedelta(days=40)
    assert (await client.post("/api/v1/payroll/runs", json={"year": ahead.year, "month": ahead.month}, headers=admin)).status_code == 400


async def test_leaver_is_paid_to_their_last_day_and_then_drops_out(client: AsyncClient):
    admin, user = await _company(client)
    code, first = user["employee_id"], last_month().replace(day=1)
    await _mark_present(client, admin, code)
    res = await client.put(f"/api/v1/employees/{code}", json={"status": "TERMINATED", "last_working_day": str(first + timedelta(days=9))}, headers=admin)
    assert res.status_code == 200, res.text
    slip = (await client.get(f"/api/v1/payroll/{code}", params={"year": first.year, "month": first.month}, headers=admin)).json()
    assert slip["attendance_summary"]["paid_days"] == 10
    assert (await client.get(f"/api/v1/payroll/{code}", headers=admin)).status_code == 404


async def test_hr_cannot_change_their_own_pay(client: AsyncClient):
    _, admin, *_ = await _tenant(client)
    hr = _new_user("HR", wage=50000)
    await client.post("/api/v1/auth/register", json=hr, headers=admin)
    me = await _first_sign_in(client, hr["email"], hr["password"])
    assert (await client.put(f"/api/v1/payroll/{hr['employee_id']}/salary", json={"wage": 500000}, headers=me)).status_code == 403
    assert (await client.put(f"/api/v1/employees/{hr['employee_id']}", json={"wage": 500000}, headers=me)).status_code == 403
    # sending the unchanged wage back with another edit is fine
    assert (await client.put(f"/api/v1/employees/{hr['employee_id']}", json={"wage": 50000, "phone": "98"}, headers=me)).status_code == 200


async def test_people_see_who_opened_and_changed_their_record(client: AsyncClient):
    admin, user = await _company(client)
    code = user["employee_id"]
    for _ in range(2):  # a second look on the same day is not a second entry
        await client.get(f"/api/v1/payroll/{code}", headers=admin)
    await client.put(f"/api/v1/payroll/{code}/salary", json={"wage": 70000}, headers=admin)
    me = await _first_sign_in(client, user["email"], user["password"])
    await client.get("/api/v1/payroll/me", headers=me)
    mine = (await client.get("/api/v1/activity/me", headers=me)).json()
    texts = [e["summary"] for e in mine]
    assert texts.count("looked at the payslip") == 1
    assert any("from ₹60,000 to ₹70,000" in t for t in texts)
    assert not any("company settings" in t for t in texts)
    assert (await client.get("/api/v1/activity", headers=me)).status_code == 403
    assert any("company settings" in e["summary"] for e in (await client.get("/api/v1/activity", headers=admin)).json())


# ---- income tax -----------------------------------------------------------
@pytest.mark.parametrize(
    "taxable,tax",
    [
        (1_200_000, 0),  # nothing up to 12 lakh
        (1_210_000, 10_400),  # marginal relief: 10,000 over the limit costs 10,000 and cess, not 61,500
        (1_365_000, 88_140),  # 60,000 + 15% of 1,65,000, and 4% cess
        (2_400_000, 312_000),
        (5_100_000, 1_227_200),  # tax at 50 lakh (10,80,000) + the 1 lakh above it, and cess
        (6_000_000, 1_578_720),  # 13,80,000 with 10% surcharge and cess
    ],
)
def test_income_tax_for_a_year(taxable, tax):
    assert income_tax(D(taxable)) == tax


def test_income_tax_is_spread_over_the_year():
    def tds(pay):
        return next((d["amount"] for d in pay["deductions"] if d["key"] == "tds"), 0)

    assert tds(calculate_pay(100000, 2026, 12)) == 0
    assert tds(calculate_pay(120000, 2026, 12)) == 7345  # 14,40,000 a year: 88,140 / 12
    assert tds(calculate_pay(120000, 2026, 12, tds=D(0))) == 0  # HR's figure wins, zero included
    # Eight issued months took 7,345 each. The rest of the tax falls on the four months left.
    later = TaxYear(D(120000) * 11, D(7345) * 8, 4)
    assert tds(calculate_pay(120000, 2026, 12, tax_year=later)) == 7345
    bonus = OneOffPayment(id="b", label="Bonus", amount=D(100000))
    pay = calculate_pay(120000, 2026, 12, tax_year=later, one_offs=(bonus,))
    assert tds(pay) == 7345 + 3900  # 15% and cess on 1,00,000, over four months
    assert pay["gross_salary"] == 220000 and next(d for d in pay["deductions"] if d["key"] == "pf")["amount"] == 3000  # not on the bonus
    assert tds(calculate_pay(900000, 2025, 3)) == 0  # before the rules Rostra knows


async def test_one_off_amounts_tax_and_the_bank_file(client: AsyncClient):
    admin, user = await _company(client, wage=400000)
    code, period = user["employee_id"], {"year": last_month().year, "month": last_month().month}
    await _mark_present(client, admin, code)
    me = await _first_sign_in(client, user["email"], user["password"])

    async def register():
        r = (await client.get("/api/v1/payroll/register", params=period, headers=admin)).json()
        return r, next(s for s in r["payslips"] if s["employee_id"] == code)

    def line(slip, side, label):
        return next((x["amount"] for x in slip[side] if x["label"] == label), None)

    before, slip = await register()
    tax = line(slip, "deductions", "Income tax (TDS)")
    assert tax and any("no PAN" in c["text"] for c in before["checks"])

    add = {**period, "employee_id": code}
    assert (await client.post("/api/v1/payroll/one-offs", json={**add, "label": "Bonus", "amount": 10000}, headers=me)).status_code == 403
    assert (await client.post("/api/v1/payroll/one-offs", json={**add, "label": "Bonus", "amount": 10000}, headers=admin)).status_code == 201
    lent = (await client.post("/api/v1/payroll/one-offs", json={**add, "label": "Advance", "amount": -999999}, headers=admin)).json()[1]
    r, slip = await register()
    assert any(c["blocking"] and "more in deductions" in c["text"] for c in r["checks"])
    assert (await client.post("/api/v1/payroll/runs", json=period, headers=admin)).status_code == 400
    assert (await client.delete(f"/api/v1/payroll/one-offs/{lent['id']}", headers=admin)).status_code == 204
    _, slip = await register()
    assert line(slip, "earnings", "Bonus") == 10000 and line(slip, "deductions", "Income tax (TDS)") > tax

    # Bank and tax details: checked, kept encrypted, shown masked, and the person is told.
    details = f"/api/v1/employees/{code}/pay-details"
    bank = {"pan": "abcpd1234e", "uan": "1009 0420 1234", "bank_account": "001234567890", "bank_ifsc": "hdfc0001234"}
    assert (await client.put(details, json=bank, headers=me)).status_code == 403
    for wrong in ({"pan": "ABCD"}, {"bank_account": "001234567890"}, {"bank_ifsc": ""} | {"bank_account": "123456789"}):
        assert (await client.put(details, json=wrong, headers=admin)).status_code == 422
    assert (await client.put(details, json=bank, headers=admin)).status_code == 200
    seen = (await client.get(details, headers=me)).json()
    assert seen == {"pan": "••••234E", "uan": "••••1234", "bank_account": "••••7890", "bank_ifsc": "HDFC0001234"}
    assert (await client.put(details, json={"uan": "100904201235"}, headers=admin)).json()["pan"] == "••••234E"  # the rest stays
    told = (await client.get("/api/v1/notifications", headers=me)).text
    assert "ending 7890" in told and "001234567890" not in told

    path = f"/api/v1/payroll/runs/{period['year']}/{period['month']}/bank-file"
    assert (await client.get(path, headers=admin)).status_code == 409  # still open
    closed = await client.post("/api/v1/payroll/runs", json=period, headers=admin)
    net = next(s for s in closed.json()["payslips"] if s["employee_id"] == code)["net_salary"]
    assert (await client.get(path, headers=me)).status_code == 403
    out = (await client.get(path, headers=admin)).json()
    assert out["payments"] == [{"employee_id": code, "name": "T U", "bank_account": "001234567890", "bank_ifsc": "HDFC0001234", "amount": net}] and out["missing"] == []
    assert (await client.post("/api/v1/payroll/one-offs", json={**add, "label": "Late", "amount": 5}, headers=admin)).status_code == 409


async def test_professional_tax_follows_the_persons_own_state(client: AsyncClient):
    admin, user = await _company(client)  # Karnataka: 200 a month
    code, period = user["employee_id"], {"year": last_month().year, "month": last_month().month}
    await _mark_present(client, admin, code)
    assert (await client.put(f"/api/v1/employees/{code}", json={"work_state": "XX"}, headers=admin)).status_code == 422

    async def tax():
        slip = (await client.get(f"/api/v1/payroll/{code}", params=period, headers=admin)).json()
        return sum(d["amount"] for d in slip["deductions"] if d["key"] == "professional_tax")

    assert await tax() >= 200
    assert (await client.put(f"/api/v1/employees/{code}", json={"work_state": "DL"}, headers=admin)).json()["work_state"] == "DL"
    assert await tax() == 0
    await client.put(f"/api/v1/employees/{code}", json={"work_state": None}, headers=admin)
    assert await tax() >= 200
