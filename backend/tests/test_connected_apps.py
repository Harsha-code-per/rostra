"""Connecting an outside AI assistant: the whole OAuth and MCP exchange, as a real client does it."""
import base64
import hashlib
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import database, mcp_server
from app.models.ai import AppGrant, ConnectedApp
from app.services import connected_apps
from app.services.connected_apps import MCP_URL, _now

CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


@pytest_asyncio.fixture(autouse=True)
async def allowed(client, db_session, monkeypatch):
    monkeypatch.setattr(database, "async_session_factory", async_sessionmaker(bind=db_session.bind, expire_on_commit=False))
    await client.put("/api/v1/company/connections", json={"audience": "EVERYONE"}, headers=await _headers(client, "admin@demo.example.com"))


async def _headers(client, email):
    res = await client.post("/api/v1/auth/login", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@asynccontextmanager
async def _outside():
    """The assistant's side: no session, only the public address."""
    app = mcp_server.build()
    async with app.router.lifespan_context(app), AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as c:
        yield c


async def _register(c, uri=CALLBACK, **extra):
    return await c.post("/register", json={"client_name": "Claude", "redirect_uris": [uri], "token_endpoint_auth_method": "none", **extra})


async def _ask(c, app_id, **extra):
    q = {"client_id": app_id, "redirect_uri": CALLBACK, "response_type": "code", "code_challenge": CHALLENGE, "code_challenge_method": "S256", "state": "s1", "resource": MCP_URL, **extra}
    res = await c.get("/authorize", params=q)
    return parse_qs(urlsplit(res.headers["location"]).query)


async def _tokens(c, form):
    return await c.post("/token", data=form)


async def _connect(client, c, me, may_change=False):
    app_id = (await _register(c)).json()["client_id"]
    request = (await _ask(c, app_id))["request"][0]
    res = await client.post("/api/v1/connections", json={"request": request, "approve": True, "may_change": may_change}, headers=me)
    assert res.status_code == 200, res.text
    back = urlsplit(res.json()["url"])
    q = parse_qs(back.query)
    assert back.netloc == "claude.ai" and q["state"] == ["s1"]
    form = {"grant_type": "authorization_code", "code": q["code"][0], "redirect_uri": CALLBACK, "client_id": app_id, "code_verifier": VERIFIER}
    return app_id, form


async def _rpc(c, token, method, params=None):
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
    return await c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers=headers)


async def _call(c, token, name, args=None):
    result = (await _rpc(c, token, "tools/call", {"name": name, "arguments": args or {}})).json()["result"]
    return result.get("isError", False), result["content"][0]["text"]


async def test_discovery_tells_an_assistant_where_to_sign_in():
    async with _outside() as c:
        res = await c.post("/mcp", json={})
        assert res.status_code == 401
        where = res.headers["www-authenticate"].split('resource_metadata="')[1].split('"')[0]
        about = (await c.get(where)).json()
        assert about["resource"] == MCP_URL
        server = (await c.get("/.well-known/oauth-authorization-server")).json()
        assert about["authorization_servers"][0].rstrip("/") == server["issuer"].rstrip("/")
        assert server["code_challenge_methods_supported"] == ["S256"] and server["registration_endpoint"].endswith("/register")


async def test_an_employee_connects_reads_and_disconnects(client):
    me = await _headers(client, "alex.rivera@demo.example.com")
    async with _outside() as c:
        app_id, form = await _connect(client, c, me)
        assert (await _tokens(c, {**form, "code_verifier": "w" * 64})).json()["error"] == "invalid_grant"
        res = await _tokens(c, form)
        assert res.status_code == 200 and res.json()["scope"] == "read", res.text
        token = res.json()["access_token"]
        assert (await _tokens(c, form)).json()["error"] == "invalid_grant"  # a code works once

        init = await _rpc(c, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        assert init.json()["result"]["serverInfo"]["name"] == "rostra", init.text
        tools = {t["name"]: t for t in (await _rpc(c, token, "tools/list")).json()["result"]["tools"]}
        assert "my_payslip" in tools and "person_payslip" not in tools and "request_leave" not in tools
        assert tools["my_payslip"]["annotations"]["readOnlyHint"] is True

        failed, text = await _call(c, token, "my_payslip")
        assert not failed and json.loads(text)["earnings"][0]["why"]
        assert (await _call(c, token, "person_payslip", {"employee_code": "EMP-001"}))[0]
        failed, text = await _call(c, token, "request_leave", {"leave_type": "UNPAID", "start_date": "2027-09-01", "end_date": "2027-09-01", "reason": "Trip"})
        assert failed and "only read" in text

        # The token is for the assistant's address only: it is not a session for the API.
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 401

        mine = (await client.get("/api/v1/connections", headers=me)).json()
        assert [(x["app"], x["may_change"]) for x in mine["connections"]] == [("Claude", False)]
        other = await _headers(client, "sarah.hr@demo.example.com")
        assert (await client.delete(f"/api/v1/connections/{mine['connections'][0]['id']}", headers=other)).status_code == 404
        assert (await client.delete(f"/api/v1/connections/{mine['connections'][0]['id']}", headers=me)).status_code == 204
        assert (await _rpc(c, token, "tools/list")).status_code == 401
        log = (await client.get("/api/v1/activity/me", headers=me)).text
        assert "connected Claude to their account, without permission to make changes" in log and "disconnected Claude" in log


async def test_hr_views_are_logged_with_the_app_and_changes_need_permission(client):
    me = await _headers(client, "sarah.hr@demo.example.com")
    async with _outside() as c:
        _, form = await _connect(client, c, me, may_change=True)
        token = (await _tokens(c, form)).json()["access_token"]
        assert not (await _call(c, token, "person_payslip", {"employee_code": "EMP-003"}))[0]
        assert not (await _call(c, token, "request_leave", {"leave_type": "UNPAID", "start_date": "2027-09-02", "end_date": "2027-09-02", "reason": "Trip"}))[0]
    log = (await client.get("/api/v1/activity", headers=me)).text
    assert "looked at the payslip through Claude" in log


async def test_refresh_tokens_rotate_and_a_copied_one_ends_the_connection(client, monkeypatch):
    me = await _headers(client, "alex.rivera@demo.example.com")
    async with _outside() as c:
        app_id, form = await _connect(client, c, me)
        first = (await _tokens(c, form)).json()
        again = {"grant_type": "refresh_token", "client_id": app_id}
        second = (await _tokens(c, {**again, "refresh_token": first["refresh_token"]})).json()
        assert (await _rpc(c, first["access_token"], "tools/list")).status_code == 401
        assert (await _rpc(c, second["access_token"], "tools/list")).status_code == 200
        # Within a minute an old token is only refused, later it ends the connection.
        assert (await _tokens(c, {**again, "refresh_token": first["refresh_token"]})).json()["error"] == "invalid_grant"
        assert (await _rpc(c, second["access_token"], "tools/list")).status_code == 200
        monkeypatch.setattr(connected_apps, "_now", lambda: _now() + timedelta(minutes=2))
        assert (await _tokens(c, {**again, "refresh_token": first["refresh_token"]})).json()["error"] == "invalid_grant"
        assert (await _rpc(c, second["access_token"], "tools/list")).status_code == 401


async def test_the_company_switch_and_expiry_cut_access(client, db_session):
    me, admin = await _headers(client, "alex.rivera@demo.example.com"), await _headers(client, "admin@demo.example.com")
    assert (await client.put("/api/v1/company/connections", json={"audience": "OFF"}, headers=me)).status_code == 403
    async with _outside() as c:
        app_id, form = await _connect(client, c, me)
        tokens = (await _tokens(c, form)).json()
        for audience, expected in (("STAFF", 401), ("EVERYONE", 200), ("OFF", 401)):
            await client.put("/api/v1/company/connections", json={"audience": audience}, headers=admin)
            assert (await _rpc(c, tokens["access_token"], "tools/list")).status_code == expected, audience
        assert (await _tokens(c, {"grant_type": "refresh_token", "client_id": app_id, "refresh_token": tokens["refresh_token"]})).json()["error"] == "invalid_grant"
        request = (await _ask(c, app_id))["request"][0]
        assert (await client.post("/api/v1/connections/preview", json={"request": request}, headers=me)).json()["allowed"] is False
        assert (await client.post("/api/v1/connections", json={"request": request, "approve": True}, headers=me)).status_code == 403
        await client.put("/api/v1/company/connections", json={"audience": "EVERYONE"}, headers=admin)
        await db_session.execute(update(AppGrant).values(access_expires=_now() - timedelta(seconds=1)))
        await db_session.commit()
        assert (await _rpc(c, tokens["access_token"], "tools/list")).status_code == 401


async def test_unsafe_registrations_and_forged_requests_are_refused(client, db_session):
    me = await _headers(client, "alex.rivera@demo.example.com")
    async with _outside() as c:
        for uri in ("http://evil.example.com/cb", "javascript:alert(1)", "data:text/html,x", "file:///etc/passwd"):
            assert (await _register(c, uri)).status_code == 400, uri
        for uri in ("http://localhost:4711/callback", "cursor://anysphere.cursor-mcp/oauth/callback"):
            assert (await _register(c, uri)).status_code == 201, uri
        app_id = (await _register(c, client_name="Claude\n\u202e" + "x" * 200)).json()["client_id"]
        name = (await db_session.execute(select(ConnectedApp.name).where(ConnectedApp.id == app_id))).scalar_one()
        assert len(name) == 80 and name.isprintable()

        assert "error" in await _ask(c, app_id, resource="https://other.example.com/mcp")
        wrong = await c.get("/authorize", params={"client_id": app_id, "redirect_uri": "https://evil.example.com", "response_type": "code", "code_challenge": CHALLENGE})
        assert wrong.status_code == 400

        request = (await _ask(c, app_id))["request"][0]
        preview = (await client.post("/api/v1/connections/preview", json={"request": request}, headers=me)).json()
        assert preview["sends_to"] == "claude.ai" and preview["wants_change"] is True
        refused = await client.post("/api/v1/connections", json={"request": request, "approve": False}, headers=me)
        assert "error=access_denied" in refused.json()["url"] and "code=" not in refused.json()["url"].replace("error_code", "")
        session = me["Authorization"].removeprefix("Bearer ")
        for forged in (request[:-3] + "abc", session):
            assert (await client.post("/api/v1/connections", json={"request": forged, "approve": True}, headers=me)).status_code == 400
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {request}"})).status_code == 401
        assert (await client.post("/api/v1/connections", json={"request": request, "approve": True})).status_code == 401


async def test_public_routes_are_limited(client, monkeypatch):
    monkeypatch.setattr(mcp_server.limiter, "enabled", True)
    monkeypatch.setitem(mcp_server.LIMITS, "/register", mcp_server.parse("2/hour"))
    codes = [(await client.post("/register", json={"redirect_uris": [CALLBACK]})).status_code for _ in range(3)]
    assert codes == [201, 201, 429]
    assert (await client.get("/api/v1/nothing-here")).json() == {"detail": "Not Found"}
