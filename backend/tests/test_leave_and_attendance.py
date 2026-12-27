from datetime import date, datetime, timedelta, timezone

from httpx import AsyncClient
from sqlalchemy import select, update

from app.core import clock
from app.core.clock import today_ist
from app.models.attendance import Attendance
from app.models.company import Company
from app.models.employee import Employee
from app.models.profile import Profile
from tests.test_security_regressions import _first_sign_in, _login, _new_user, _tenant


def next_monday(weeks=2) -> date:
    d = today_ist() + timedelta(weeks=weeks)
    d += timedelta(days=(7 - d.weekday()) % 7)
    return d


async def _employee(client):
    _, admin, *_ = await _tenant(client)
    user = _new_user()
    await client.post("/api/v1/auth/register", json=user, headers=admin)
    return admin, user, await _first_sign_in(client, user["email"], user["password"])


async def _apply(client, headers, start, end, kind="PAID"):
    body = {"leave_type": kind, "start_date": str(start), "end_date": str(end), "reason": "Family trip"}
    return await client.post("/api/v1/leaves", json=body, headers=headers)


async def test_weekends_and_holidays_do_not_use_up_leave(client: AsyncClient):
    admin, _, me = await _employee(client)
    mon = next_monday()
    assert (await client.post("/api/v1/company/holidays", json={"day": str(mon + timedelta(days=1)), "name": "Festival"}, headers=admin)).status_code == 201
    assert (await client.post("/api/v1/company/holidays", json={"day": str(mon + timedelta(days=1)), "name": "Again"}, headers=admin)).status_code == 409
    assert (await client.post("/api/v1/company/holidays", json={"day": str(mon), "name": "Mine"}, headers=me)).status_code == 403
    res = await _apply(client, me, mon, mon + timedelta(days=7))  # Monday to the next Monday
    assert res.status_code == 201 and res.json()["total_days"] == 5
    assert (await _apply(client, me, mon + timedelta(days=12), mon + timedelta(days=13))).status_code == 400  # a weekend


async def test_overlapping_and_unaffordable_leave_is_refused(client: AsyncClient):
    _, _, me = await _employee(client)
    mon = next_monday()
    assert (await _apply(client, me, mon, mon + timedelta(days=1))).status_code == 201
    assert (await _apply(client, me, mon + timedelta(days=1), mon + timedelta(days=2), "SICK")).status_code == 409
    later = mon + timedelta(weeks=1)
    too_long = await _apply(client, me, later, later + timedelta(days=60))
    assert too_long.status_code == 400 and "left" in too_long.json()["detail"]
    assert (await _apply(client, me, later, later + timedelta(days=60), "UNPAID")).status_code == 201


async def test_cancelling_gives_the_days_back(client: AsyncClient):
    admin, _, me = await _employee(client)
    mon = next_monday()
    leave = (await _apply(client, me, mon, mon + timedelta(days=2))).json()
    await client.patch(f"/api/v1/leaves/{leave['id']}/approve", headers=admin)
    res = await client.patch(f"/api/v1/leaves/{leave['id']}/cancel", headers=me)
    assert res.status_code == 200 and res.json()["status"] == "CANCELLED"
    assert (await client.get("/api/v1/leaves/me", headers=me)).json()["balances"]["PAID"]["used"] == 0
    assert (await client.patch(f"/api/v1/leaves/{leave['id']}/cancel", headers=me)).status_code == 409
    assert (await _apply(client, me, mon, mon)).status_code == 201


async def test_on_leave_status_starts_and_ends_by_itself(client: AsyncClient):
    admin, user, me = await _employee(client)
    today = today_ist()
    start = today - timedelta(days=3)
    leave = (await _apply(client, me, start, today + timedelta(days=4))).json()
    await client.patch(f"/api/v1/leaves/{leave['id']}/approve", headers=admin)
    assert (await client.get("/api/v1/employees/me", headers=me)).json()["status"] == "ON_LEAVE"
    assert (await client.patch(f"/api/v1/leaves/{leave['id']}/cancel", headers=me)).status_code == 400  # already started
    assert (await client.patch(f"/api/v1/leaves/{leave['id']}/cancel", headers=admin)).status_code == 200
    assert (await client.get("/api/v1/employees/me", headers=me)).json()["status"] == "ACTIVE"


async def test_nobody_decides_their_own_leave_when_someone_else_can(client: AsyncClient):
    _, admin, *_ = await _tenant(client)
    mon = next_monday()
    own = (await _apply(client, admin, mon, mon)).json()
    assert (await client.patch(f"/api/v1/leaves/{own['id']}/approve", headers=admin)).status_code == 200  # the only one there
    await client.post("/api/v1/auth/register", json=_new_user("HR"), headers=admin)
    own = (await _apply(client, admin, mon + timedelta(days=1), mon + timedelta(days=1))).json()
    assert (await client.patch(f"/api/v1/leaves/{own['id']}/approve", headers=admin)).status_code == 403


def test_the_day_starts_at_midnight_in_india(monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 27, 19, 0, tzinfo=timezone.utc).astimezone(tz)  # 00:30 on the 28th in India

    monkeypatch.setattr(clock, "datetime", Frozen)
    assert clock.today_ist() == date(2026, 12, 28)


async def test_night_shift_can_check_out_after_midnight(client: AsyncClient, db_session):
    _, user, me = await _employee(client)
    assert (await client.post("/api/v1/attendance/check-in", json={}, headers=me)).status_code == 200
    emp_id = (await db_session.execute(select(Employee.id).where(Employee.employee_id == user["employee_id"]))).scalar_one()
    began = datetime.now(timezone.utc) - timedelta(hours=9)
    shift = update(Attendance).where(Attendance.employee_id == emp_id)
    await db_session.execute(shift.values(work_date=today_ist() - timedelta(days=1), check_in=began))
    await db_session.commit()
    assert (await client.get("/api/v1/attendance/me", headers=me)).json()["today"]["checked_in"] is True
    out = await client.post("/api/v1/attendance/check-out", json={}, headers=me)
    assert out.status_code == 200 and out.json()["total_hours"] >= 9
    assert (await client.post("/api/v1/attendance/check-out", json={}, headers=me)).status_code == 400


async def test_one_time_password_opens_nothing_else_and_expires(client: AsyncClient, db_session):
    _, admin, *_ = await _tenant(client)
    user = _new_user()
    await client.post("/api/v1/auth/register", json=user, headers=admin)
    temp = {"Authorization": "Bearer " + (await _login(client, user["email"], user["password"])).json()["access_token"]}
    assert (await client.get("/api/v1/employees", headers=temp)).status_code == 403
    assert (await client.get("/api/v1/auth/me", headers=temp)).status_code == 200
    old = datetime.now(timezone.utc) - timedelta(days=8)
    await db_session.execute(update(Profile).where(Profile.email == user["email"]).values(created_at=old))
    await db_session.commit()
    assert (await _login(client, user["email"], user["password"])).status_code == 403


async def test_half_a_day_uses_half_a_day(client: AsyncClient):
    admin, user, me = await _employee(client)
    july = date(today_ist().year, 7, 1)  # the balance is per year, so the day has to be in this one
    mon = july + timedelta(days=(7 - july.weekday()) % 7)
    half = {"leave_type": "PAID", "start_date": str(mon), "end_date": str(mon), "reason": "Dentist", "half_day": True}
    two_days = await client.post("/api/v1/leaves", json={**half, "end_date": str(mon + timedelta(days=1))}, headers=me)
    assert two_days.status_code == 400 and "one date" in two_days.json()["detail"]
    leave = (await client.post("/api/v1/leaves", json=half, headers=me)).json()
    assert (leave["total_days"], leave["half_day"]) == (0.5, True)
    assert (await client.patch(f"/api/v1/leaves/{leave['id']}/approve", headers=admin)).status_code == 200
    paid = (await client.get("/api/v1/leaves/me", headers=me)).json()["balances"]["PAID"]
    assert paid["used"] == 0.5 and paid["remaining"] == paid["allocated"] - 0.5
    # They still work the other half, so they are not marked as away.
    today = today_ist()
    now = (await client.post("/api/v1/leaves", json={**half, "leave_type": "UNPAID", "start_date": str(today), "end_date": str(today)}, headers=me))
    if now.status_code == 201:  # not on a weekend
        await client.patch(f"/api/v1/leaves/{now.json()['id']}/approve", headers=admin)
        assert (await client.get("/api/v1/employees/me", headers=me)).json()["status"] == "ACTIVE"


async def test_unused_days_carry_over_up_to_the_limit(client: AsyncClient, db_session):
    admin, user, me = await _employee(client)
    year = today_ist().year
    emp = (await db_session.execute(select(Employee).where(Employee.employee_id == user["employee_id"]))).scalar_one()
    company_id, code = emp.company_id, emp.employee_id
    emp.joining_date = date(year - 3, 1, 1)
    await db_session.commit()
    settings = (await client.get("/api/v1/company/settings", headers=admin)).json()
    assert settings["carry_forward"] == {"PAID": 0, "SICK": 0, "CASUAL": 0}
    settings |= {"leave_days": {"PAID": 10, "SICK": 5, "CASUAL": 5}, "carry_forward": {"PAID": 15, "SICK": 0, "CASUAL": 0}}
    assert (await client.put("/api/v1/company/settings", json=settings, headers=admin)).status_code == 200

    async def paid():
        return (await client.get(f"/api/v1/leaves/balances/{code}", headers=admin)).json()["PAID"]

    assert (await paid())["carried"] == 0  # the company is new here, so earlier years are unknown
    since = datetime(year - 2, 3, 1, tzinfo=timezone.utc)
    await db_session.execute(update(Company).where(Company.id == company_id).values(created_at=since))
    await db_session.commit()
    monday = date(year - 1, 6, 1) + timedelta(days=(7 - date(year - 1, 6, 1).weekday()) % 7)
    taken = await _apply(client, me, monday, monday + timedelta(days=2))
    await client.patch(f"/api/v1/leaves/{taken.json()['id']}/approve", headers=admin)
    # 10 left two years ago, then 10 + 10 - 3 = 17 left last year, of which 15 may move on.
    assert await paid() == {"allocated": 25, "carried": 15, "adjusted": 0, "used": 0, "pending": 0, "remaining": 25}

    fix = {"leave_type": "PAID", "days": -2.5, "reason": "Paid out in January"}
    assert (await client.post(f"/api/v1/leaves/balances/{code}", json=fix, headers=me)).status_code == 403
    assert (await client.post(f"/api/v1/leaves/balances/{code}", json={**fix, "days": 0.3}, headers=admin)).status_code == 422
    changed = (await client.post(f"/api/v1/leaves/balances/{code}", json=fix, headers=admin)).json()["PAID"]
    assert (changed["adjusted"], changed["remaining"]) == (-2.5, 22.5)
    log = (await client.get("/api/v1/activity", headers=admin)).json()
    assert log[0]["summary"] == f"took away 2.5 paid leave days for {year}: Paid out in January"
