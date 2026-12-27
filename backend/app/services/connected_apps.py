"""Lets people connect their own AI assistant (Claude, a coding agent) to their account, with the MCP library's OAuth server.

The library checks requests, PKCE and client secrets. This file keeps the records and decides who may connect.
"""
import json
import secrets
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Optional
from urllib.parse import quote

import jwt
from fastapi import HTTPException
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import database
from app.config import settings
from app.core.clock import as_utc
from app.core.permissions import load_person
from app.core.secrets import seal, unseal
from app.models.ai import AppGrant, ConnectedApp
from app.models.profile import Profile
from app.services.audit_service import record
from app.services.hr_tools import is_staff

API_URL = settings.API_PUBLIC_URL.rstrip("/")
MCP_URL = f"{API_URL}/mcp"
SCOPES = ["read", "change"]
REQUEST_LIFE, CODE_LIFE = timedelta(minutes=15), timedelta(minutes=5)
ACCESS_LIFE, REFRESH_LIFE = timedelta(hours=1), timedelta(days=30)
EDITOR_SCHEMES = {"cursor": "the Cursor app", "vscode": "the VS Code app"}
LOOPBACK = ("localhost", "127.0.0.1", "[::1]")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(secret: str) -> str:
    return sha256(secret.encode()).hexdigest()


def may_connect(user: Profile) -> bool:
    if not user.company or user.must_reset_password or user.owes_two_step:
        return False
    return user.company.app_access == "EVERYONE" or (user.company.app_access == "STAFF" and is_staff(user))


def destination(uri: AnyUrl) -> Optional[str]:
    """Where an approval would be sent, in words. None for addresses that are not safe to send it to."""
    if uri.scheme == "https" and uri.host:
        return uri.host
    if uri.scheme == "http" and uri.host in LOOPBACK:
        return "an app on this computer"
    return EDITOR_SCHEMES.get(uri.scheme)


# ---- the consent page ------------------------------------------------------
async def read_request(db: AsyncSession, token: str) -> tuple[ConnectedApp, dict]:
    try:
        asked = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], audience="connect")
    except jwt.PyJWTError as e:
        raise HTTPException(400, "This request has expired. Start again from your assistant.") from e
    app = await db.get(ConnectedApp, asked["app"])
    if not app:
        raise HTTPException(400, "This app is no longer registered. Start again from your assistant.")
    return app, asked


async def approve(db: AsyncSession, user: Profile, token: str, may_change: bool) -> str:
    """Returns the address that hands the app its one-time code."""
    app, asked = await read_request(db, token)
    if not may_connect(user):
        raise HTTPException(403, "Your company has not turned on connected assistants for you. An admin can do that in Settings.")
    code = secrets.token_urlsafe(32)
    # One connection per person and app; also clears approvals that were never used.
    await db.execute(delete(AppGrant).where(AppGrant.user_id == user.id, or_(AppGrant.app_id == app.id, AppGrant.access_hash.is_(None))))
    details = {**asked["code"], "expires_at": (_now() + CODE_LIFE).timestamp()}
    may_change = may_change and "change" in asked["scopes"]
    db.add(AppGrant(app_id=app.id, user_id=user.id, may_change=may_change, code_hash=_hash(code), code_details=json.dumps(details)))
    record(db, user, "account", f"connected {app.name} to their account, {'with' if may_change else 'without'} permission to make changes", user.employee)
    await db.commit()
    return construct_redirect_uri(asked["code"]["redirect_uri"], code=code, state=asked["state"])


async def decline(db: AsyncSession, token: str) -> str:
    _, asked = await read_request(db, token)
    return construct_redirect_uri(asked["code"]["redirect_uri"], error="access_denied", state=asked["state"])


# ---- the OAuth server ------------------------------------------------------
def _scopes(grant: AppGrant) -> list[str]:
    return SCOPES if grant.may_change else ["read"]


class AppAuth(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    async def get_client(self, client_id: str) -> Optional[OAuthClientInformationFull]:
        async with database.async_session_factory() as db:
            app = await db.get(ConnectedApp, client_id)
        try:
            return OAuthClientInformationFull.model_validate_json(unseal(app.sealed_info)) if app else None
        except ValueError:
            return None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris, info = client_info.redirect_uris or [], client_info.model_dump_json(exclude_none=True)
        if not uris or len(uris) > 10 or not all(destination(u) for u in uris):
            raise RegistrationError("invalid_redirect_uri", "Use https addresses, or http on localhost")
        if len(info) > 10_000:
            raise RegistrationError("invalid_client_metadata", "The registration is too long")
        name = "".join(c for c in client_info.client_name or "" if c.isprintable()).strip()[:80] or "An unnamed app"
        async with database.async_session_factory() as db:
            # Anyone can register an app, so those that nobody approved are cleared after a day.
            unused = ~exists().where(AppGrant.app_id == ConnectedApp.id)
            await db.execute(delete(ConnectedApp).where(ConnectedApp.created_at < _now() - timedelta(days=1), unused).execution_options(synchronize_session=False))
            db.add(ConnectedApp(id=client_info.client_id, name=name, sealed_info=seal(info)))
            await db.commit()

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if params.resource and params.resource.rstrip("/") not in (MCP_URL, API_URL):
            raise AuthorizeError("invalid_target", "Unknown resource")
        asked = {
            "aud": "connect",
            "exp": _now() + REQUEST_LIFE,
            "app": client.client_id,
            "state": params.state,
            "scopes": params.scopes or SCOPES,
            "code": {
                "code_challenge": params.code_challenge,
                "redirect_uri": str(params.redirect_uri),
                "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
            },
        }
        token = jwt.encode(asked, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        return f"{settings.APP_BASE_URL.rstrip('/')}/connect?request={quote(token)}"

    async def _grant(self, db: AsyncSession, column, secret: str) -> Optional[AppGrant]:
        return (await db.execute(select(AppGrant).where(column == _hash(secret)))).scalar_one_or_none()

    async def _person(self, db: AsyncSession, grant: AppGrant) -> Optional[Profile]:
        """Whoever gave the permission, if their account, password and company still allow it."""
        try:
            user = await load_person(db, grant.user_id, int(as_utc(grant.created_at).timestamp()))
        except HTTPException:
            return None
        return user if may_connect(user) else None

    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str) -> Optional[AuthorizationCode]:
        async with database.async_session_factory() as db:
            grant = await self._grant(db, AppGrant.code_hash, authorization_code)
        if not grant:
            return None
        return AuthorizationCode(code=authorization_code, scopes=_scopes(grant), client_id=grant.app_id, subject=grant.user_id, resource=MCP_URL, **json.loads(grant.code_details))

    async def _issue(self, column, secret: str, scopes: list[str], previous: Optional[str] = None) -> OAuthToken:
        """Swaps a code or refresh token for new tokens. The single update makes sure each one works only once."""
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        async with database.async_session_factory() as db:
            swapped = await db.execute(
                update(AppGrant)
                .where(column == _hash(secret))
                .values(
                    code_hash=None, code_details=None, access_hash=_hash(access), access_expires=_now() + ACCESS_LIFE,
                    refresh_hash=_hash(refresh), refresh_expires=_now() + REFRESH_LIFE, previous_refresh_hash=previous,
                )
                .execution_options(synchronize_session=False)
            )
            await db.commit()
        if swapped.rowcount != 1:
            raise TokenError("invalid_grant", "This was already used")
        return OAuthToken(access_token=access, expires_in=int(ACCESS_LIFE.total_seconds()), refresh_token=refresh, scope=" ".join(scopes))

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode) -> OAuthToken:
        return await self._issue(AppGrant.code_hash, authorization_code.code, authorization_code.scopes)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> Optional[RefreshToken]:
        async with database.async_session_factory() as db:
            grant = await self._grant(db, AppGrant.refresh_hash, refresh_token)
            if grant:
                if not await self._person(db, grant):
                    return None
                return RefreshToken(token=refresh_token, client_id=grant.app_id, scopes=_scopes(grant), subject=grant.user_id, expires_at=int(as_utc(grant.refresh_expires).timestamp()))
            # An old token used again means two parties hold it, so nobody keeps access. The first minute is
            # forgiven: the app may have asked twice at once.
            minute_ago = _now() - timedelta(minutes=1)
            await db.execute(delete(AppGrant).where(AppGrant.previous_refresh_hash == _hash(refresh_token), AppGrant.access_expires < minute_ago + ACCESS_LIFE).execution_options(synchronize_session=False))
            await db.commit()
        return None

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        return await self._issue(AppGrant.refresh_hash, refresh_token.token, refresh_token.scopes, previous=_hash(refresh_token.token))

    async def load_access_token(self, token: str) -> Optional[AccessToken]:
        async with database.async_session_factory() as db:
            grant = await self._grant(db, AppGrant.access_hash, token)
            if not grant or as_utc(grant.access_expires) < _now() or not await self._person(db, grant):
                return None
            app = await db.get(ConnectedApp, grant.app_id)
            if not grant.last_used_at or as_utc(grant.last_used_at) < _now() - timedelta(minutes=1):
                grant.last_used_at = _now()
                await db.commit()
            return AccessToken(token=token, client_id=grant.app_id, scopes=_scopes(grant), expires_at=int(as_utc(grant.access_expires).timestamp()), resource=MCP_URL, subject=grant.user_id, claims={"app": app.name})

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        async with database.async_session_factory() as db:
            hashed = _hash(token.token)
            await db.execute(delete(AppGrant).where(or_(AppGrant.access_hash == hashed, AppGrant.refresh_hash == hashed)))
            await db.commit()
