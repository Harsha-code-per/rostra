"""Importing people, required two-step sign-in, the data export and deleting a workspace."""
import csv
import io
import time
import zipfile
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core import totp
from app.database import Base
from app.models.company import Company
from app.models.payroll import SalaryRevision
from app.services.import_service import _day

HEAD = "First name,Last name,Work email,Employee ID,Phone,Department,Job title,Joining date,Monthly wage"
OWNER = ("owner@demo.example.com", "RostraPlatform#2026")
PASSWORD = "OwnPass#2026"


async def _auth(client: AsyncClient, email: str, password: str, code: str | None = None) -> dict:
    res = await client.post("/api/v1/auth/login", json={"email": email, "password": password, "code": code})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _workspace(client: AsyncClient, name: str, limit: int = 50) -> tuple[dict, str, dict]:
    """A new company with an admin who has set a password: owner session, company id, admin session."""
    owner = await _auth(client, *OWNER)
    email = f"admin@{name.lower().replace(' ', '-')}.example.com"
    body = {"name": name, "adminName": "Asha Rao", "adminEmail": email, "plan": "Growth", "maxEmployees": limit}
    made = (await client.post("/api/v1/super-admin/companies", json=body, headers=owner)).json()
    first = await _auth(client, email, made["temporaryPassword"])
    res = await client.post("/api/v1/auth/change-password", json={"old_password": made["temporaryPassword"], "new_password": PASSWORD}, headers=first)
    return owner, made["company"]["id"], {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _import(client: AsyncClient, who: dict, text: str, save: bool = False):
    return await client.post("/api/v1/employees/import", json={"csv": text, "save": save}, headers=who)


@pytest.mark.parametrize("text,ok", [("2026-04-01", True), ("01/04/2026", True), ("1-4-2026", True), ("01.04.2026", True), ("31/02/2026", False), ("04/2026", False), ("1/4/26", False), ("soon", False)])
def test_dates_are_read_in_the_indian_order(text, ok):
    if ok:
        assert _day(text).isoformat() == "2026-04-01"
    else:
        with pytest.raises(ValueError):
            _day(text)


async def test_import_checks_first_then_adds_everyone(client: AsyncClient, db_session):
    _, company_id, admin = await _workspace(client, "Import Co")
    bad = f"{HEAD}\nRavi,Das,not-an-email,,,Sales,Agent,01/04/2026,\nMeera,Iyer,admin@import-co.example.com,EMP-001,,Sales,Agent,tomorrow,-5\n"
    out = (await _import(client, admin, bad, save=True)).json()
    assert out["saved"] is False and [p["line"] for p in out["people"]] == [2, 3]
    assert out["people"][0]["problems"] == ["Work email is not valid"]
    assert len(out["people"][1]["problems"]) == 2  # the date and the wage

    clash = f"{HEAD}\nMeera,Iyer,admin@import-co.example.com,EMP-001,,Sales,Agent,2026-04-01,\nA,B,x@example.com,,,S,T,2026-04-01,\nC,D,X@example.com,,,S,T,2026-04-01,\n"
    problems = [p["problems"] for p in (await _import(client, admin, clash)).json()["people"]]
    assert problems == [["This email already has an account", "This employee ID is already used"], ["This email is in the file more than once"], ["This email is in the file more than once"]]

    details = f"{HEAD},Work state,PAN,Bank account,IFSC\nRavi,Das,ravi@import-co.example.com,,,Sales,Agent,2026-04-01,,"
    out = (await _import(client, admin, f"{details}Nowhere,ABC,1.23E+11,\n")).json()
    assert out["people"][0]["problems"] == ["PAN is not valid", "Bank account is not valid", "Work state is not valid"]
    assert (await _import(client, admin, f"{details}karnataka,ABCPD1234E,001234567890,\n")).json()["people"][0]["problems"] == ["The account number and its IFSC belong together"]
    assert (await _import(client, admin, f"{details}karnataka,ABCPD1234E,001234567890,HDFC0001234\n")).json()["people"][0]["problems"] == []

    # Semicolons, a byte order mark, our own number format and a comma inside quotes, as spreadsheets write them.
    good = "\ufeff" + HEAD.replace(",", ";") + '\r\nRavi;Das;Ravi@import-co.example.com;;98765;Sales;"Agent, senior";01/04/2026;"₹ 45,000"\r\n;;;;;;;;\r\nMeera;Iyer;meera@import-co.example.com;X-9;;Sales;Agent;2026-05-04;\r\n'
    checked = (await _import(client, admin, good)).json()
    assert not checked["saved"] and all(p["problems"] == [] and p["link"] is None for p in checked["people"])
    assert len((await client.get("/api/v1/employees", headers=admin)).json()) == 1  # checking saves nothing

    saved = (await _import(client, admin, good, save=True)).json()
    assert saved["saved"] and [p["employee_id"] for p in saved["people"]] == ["EMP-010", "X-9"]
    ravi = (await client.get("/api/v1/employees/EMP-010", headers=admin)).json()
    assert (ravi["wage"], ravi["designation"], ravi["joining_date"]) == (45000, "Agent, senior", "2026-04-01")
    count = select(func.count()).select_from(SalaryRevision).where(SalaryRevision.company_id == company_id)
    assert (await db_session.execute(count)).scalar_one() == 1

    token = parse_qs(urlparse(saved["people"][0]["link"]).query)["token"][0]
    for expected in (200, 400):  # the link works once
        assert (await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": PASSWORD})).status_code == expected
    me = await _auth(client, "ravi@import-co.example.com", PASSWORD)
    assert (await client.get("/api/v1/employees/me", headers=me)).json()["employee_id"] == "EMP-010"
    assert (await _import(client, me, good)).status_code == 403


async def test_import_refuses_unusable_files_and_too_many_people(client: AsyncClient):
    _, _, admin = await _workspace(client, "Small Co", limit=2)
    assert "Missing: Last name" in (await _import(client, admin, "First name,Email\nA,a@example.com")).json()["detail"]
    assert (await _import(client, admin, HEAD)).status_code == 422
    two = "".join(f"\nP,Q,p{i}@small-co.example.com,,,S,T,2026-04-01," for i in range(2))
    assert (await _import(client, admin, HEAD + two, save=True)).status_code == 402


async def test_a_company_can_require_two_step_sign_in(client: AsyncClient):
    _, _, admin = await _workspace(client, "Strict Co")
    settings = (await client.get("/api/v1/company/settings", headers=admin)).json()
    assert (await client.put("/api/v1/company/settings", json={**settings, "require_two_step": True}, headers=admin)).status_code == 200
    # From here on nothing but the setup works, for the admin too.
    assert (await client.get("/api/v1/employees", headers=admin)).status_code == 428
    assert (await client.get("/api/v1/auth/me", headers=admin)).json()["must_set_up_two_step"] is True
    secret = (await client.post("/api/v1/auth/two-step/setup", json={"password": PASSWORD}, headers=admin)).json()["secret"]
    code = totp.code_at(secret, int(time.time()) // 30)
    assert (await client.post("/api/v1/auth/two-step/enable", json={"code": code}, headers=admin)).status_code == 200
    assert (await client.get("/api/v1/employees", headers=admin)).status_code == 200
    assert (await client.post("/api/v1/auth/two-step/disable", json={"password": PASSWORD, "code": code}, headers=admin)).status_code == 403


async def test_export_holds_the_companys_data_and_no_secrets(client: AsyncClient):
    admin = await _auth(client, "admin@demo.example.com", "password123")
    hr = await _auth(client, "sarah.hr@demo.example.com", "password123")
    assert (await client.get("/api/v1/company/export", headers=hr)).status_code == 403
    res = await client.get("/api/v1/company/export", headers=admin)
    assert res.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(res.content))
    text = {n: archive.read(n).decode("utf-8-sig") for n in archive.namelist()}
    people = list(csv.DictReader(io.StringIO(text["people.csv"])))
    assert "alex.rivera@demo.example.com" in {p["Email"] for p in people}
    assert all(p["Employee id"].count(" ") for p in csv.DictReader(io.StringIO(text["attendance.csv"])))  # code and name, not an internal id
    assert people[0].keys() >= {"PAN", "UAN", "bank account", "IFSC"} and "Pay details" not in people[0]
    assert not any(word in "".join(text.values()).lower() for word in ("password hash", "totp", "$2b$", "sealed"))
    log = (await client.get("/api/v1/activity", headers=admin)).json()
    assert log[0]["summary"].startswith("downloaded all company data")


async def test_deleting_a_workspace_leaves_nothing_behind(client: AsyncClient, db_session):
    owner, company_id, admin = await _workspace(client, "Gone Co")
    await _import(client, admin, f"{HEAD}\nRavi,Das,ravi@gone-co.example.com,,,Sales,Agent,2026-04-01,45000\n", save=True)
    leave = {"leave_type": "UNPAID", "start_date": "2027-06-07", "end_date": "2027-06-07", "reason": "Family visit"}
    assert (await client.post("/api/v1/leaves", json=leave, headers=admin)).status_code == 201
    path = f"/api/v1/super-admin/companies/{company_id}"

    async def delete(name: str, who: dict = owner):
        return (await client.request("DELETE", path, json={"name": name}, headers=who)).status_code

    assert await delete("Gone Co", admin) == 403
    assert await delete("Gone Co") == 409  # still active
    await client.patch(f"{path}/status", json={"status": "SUSPENDED"}, headers=owner)
    assert await delete("Import Co") == 400
    others = (await db_session.execute(select(func.count()).select_from(Company))).scalar_one()
    assert await delete("Gone Co") == 204

    for table in Base.metadata.sorted_tables:
        if "company_id" in table.c:
            left = (await db_session.execute(select(func.count()).select_from(table).where(table.c.company_id == company_id))).scalar_one()
            assert left == 0, table.name
    assert (await db_session.execute(select(func.count()).select_from(Company))).scalar_one() == others - 1
    latest = (await client.get("/api/v1/super-admin/activity", headers=owner)).json()[0]
    assert latest["summary"] == "deleted the workspace Gone Co and all its data"
    assert (await client.post("/api/v1/auth/login", json={"email": "ravi@gone-co.example.com", "password": "x"})).status_code == 401
