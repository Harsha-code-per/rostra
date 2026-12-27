import time

import pytest
from httpx import AsyncClient

from app.core import totp
from app.core.limiter import client_address, limiter
from app.core.secrets import seal, unseal
from app.config import settings

PASSWORD = "OwnPass#2026"


def test_codes_match_the_rfc_6238_examples():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # the RFC's key, "12345678901234567890"
    assert [totp.code_at(secret, t // 30) for t in (59, 1111111109, 2000000000)] == ["287082", "081804", "279037"]


def test_stored_secrets_are_encrypted_and_tied_to_the_server_key(monkeypatch):
    sealed = seal("sk-secret")
    assert "sk-secret" not in sealed and unseal(sealed) == "sk-secret"
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", "another key")
    with pytest.raises(ValueError):
        unseal(sealed)


async def _login(client, email, password=PASSWORD, code=None):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password, "code": code})


async def _auth(client, email, password, code=None):
    return {"Authorization": f"Bearer {(await _login(client, email, password, code)).json()['access_token']}"}


async def _person(client, admin, code, role="EMPLOYEE"):
    """A colleague in the demo company who has set their own password; returns email and session."""
    email = f"{code.lower()}@example.com"
    body = {"employee_id": code, "email": email, "password": "OneTime#1", "first_name": "Two", "last_name": "Step", "role": role}
    assert (await client.post("/api/v1/auth/register", json=body, headers=admin)).status_code == 201
    first = await _auth(client, email, "OneTime#1")
    res = await client.post("/api/v1/auth/change-password", json={"old_password": "OneTime#1", "new_password": PASSWORD}, headers=first)
    session = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert (await client.get("/api/v1/employees/me", headers=session)).status_code == 200  # goes on without signing in again
    return email, session


async def _turn_on(client, headers):
    assert (await client.post("/api/v1/auth/two-step/setup", json={"password": "wrong"}, headers=headers)).status_code == 400
    setup = (await client.post("/api/v1/auth/two-step/setup", json={"password": PASSWORD}, headers=headers)).json()
    assert setup["qr"].startswith("data:image/svg+xml")
    now = int(time.time()) // totp.STEP
    assert (await client.post("/api/v1/auth/two-step/enable", json={"code": "000000x"}, headers=headers)).status_code == 400
    res = await client.post("/api/v1/auth/two-step/enable", json={"code": totp.code_at(setup["secret"], now)}, headers=headers)
    assert res.status_code == 200, res.text
    return setup["secret"], res.json()["recovery_codes"], now


async def test_two_step_sign_in(client: AsyncClient):
    admin = await _auth(client, "admin@demo.example.com", "password123")
    email, me = await _person(client, admin, "TS-1")
    secret, recovery, used = await _turn_on(client, me)

    ask = await _login(client, email)
    assert ask.status_code == 428 and "access_token" not in ask.text
    assert (await _login(client, email, "wrong password")).status_code == 401  # the password comes first
    assert (await _login(client, email, code=totp.code_at(secret, used))).status_code == 428  # already used to enable
    assert (await _login(client, email, code=totp.code_at(secret, used + 1))).status_code == 200
    assert (await _login(client, email, code=totp.code_at(secret, used + 1))).status_code == 428

    assert (await _login(client, email, code=recovery[0])).status_code == 200
    assert (await _login(client, email, code=recovery[0])).status_code == 428
    assert (await client.get("/api/v1/auth/me", headers=me)).json()["two_step"] is True

    off = "/api/v1/auth/two-step/disable"
    assert (await client.post(off, json={"password": PASSWORD, "code": "123"}, headers=me)).status_code == 400
    assert (await client.post(off, json={"password": PASSWORD, "code": recovery[1]}, headers=me)).status_code == 204
    assert (await _login(client, email)).status_code == 200


async def test_lost_phone_is_reset_only_by_someone_above(client: AsyncClient):
    admin = await _auth(client, "admin@demo.example.com", "password123")
    hr_email, hr = await _person(client, admin, "TS-2", "HR")
    email, me = await _person(client, admin, "TS-3")
    await _turn_on(client, me)
    await _turn_on(client, hr)
    assert (await client.delete("/api/v1/employees/TS-3/two-step", headers=me)).status_code == 403
    assert (await client.delete("/api/v1/employees/TS-2/two-step", headers=hr)).status_code == 403
    assert (await client.delete("/api/v1/employees/TS-3/two-step", headers=hr)).status_code == 204
    assert (await _login(client, email)).status_code == 200
    assert (await _login(client, hr_email)).status_code == 428
    assert "turned off two-step sign-in" in [e["summary"] for e in (await client.get("/api/v1/activity/me", headers=me)).json()]


async def test_rostra_can_reset_a_company_admin_and_it_is_logged(client: AsyncClient):
    owner = await _auth(client, "owner@demo.example.com", "RostraPlatform#2026")
    made = (await client.post("/api/v1/super-admin/companies", headers=owner, json={"name": "Lost Phone", "adminName": "Lo St", "adminEmail": "lost@phone.io"})).json()
    first = await _auth(client, "lost@phone.io", made["temporaryPassword"])
    res = await client.post("/api/v1/auth/change-password", json={"old_password": made["temporaryPassword"], "new_password": PASSWORD}, headers=first)
    admin = {"Authorization": f"Bearer {res.json()['access_token']}"}
    await _turn_on(client, admin)
    url = f"/api/v1/super-admin/companies/{made['company']['id']}/admin-two-step"
    assert (await client.delete(url, headers=admin)).status_code == 403
    assert (await client.delete(url, headers=owner)).status_code == 204
    assert (await _login(client, "lost@phone.io")).status_code == 200
    assert (await client.get("/api/v1/activity", headers=admin)).json()[0]["summary"] == "turned off two-step sign-in for the company admin"


async def test_guessing_one_account_is_stopped_from_every_address(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "cf-connecting-ip")
    limiter.enabled = True
    limiter.reset()
    try:
        async def attempt(i, email, password="nope-nope"):
            return (await client.post("/api/v1/auth/login", json={"email": email, "password": password}, headers={"cf-connecting-ip": f"10.0.0.{i}"})).status_code

        for email, password in (("nobody.at.all@example.com", "x"), ("alex.rivera@demo.example.com", "password123")):
            assert [await attempt(i, email) for i in range(11)] == [401] * 10 + [429]
            assert await attempt(50, email, password) == 429  # even the right password waits
        assert await attempt(51, "admin@demo.example.com", "password123") == 200
    finally:
        limiter.enabled = False
        limiter.reset()


def test_forged_address_headers_are_ignored(monkeypatch):
    from starlette.requests import Request

    def request(**headers):
        return Request({"type": "http", "client": ("9.9.9.9", 1), "headers": [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]})

    assert client_address(request(cf_connecting_ip="1.1.1.1")) == "9.9.9.9"
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "cf-connecting-ip")
    assert client_address(request(x_forwarded_for="6.6.6.6", cf_connecting_ip="1.1.1.1")) == "1.1.1.1"
