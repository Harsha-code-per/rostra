from datetime import date, datetime, timedelta, timezone

from httpx import AsyncClient
from sqlalchemy import select, update

from app.core import clock
from app.core.clock import today_ist
from app.models.attendance import Attendance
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
