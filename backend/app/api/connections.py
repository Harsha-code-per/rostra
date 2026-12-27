from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import AnyUrl, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import as_utc
from app.core.limiter import limiter
from app.core.permissions import get_current_user, require_roles
from app.database import get_db
from app.models.ai import AppGrant, ConnectedApp
from app.models.profile import Profile
from app.services.audit_service import record
from app.services.connected_apps import MCP_URL, approve, decline, destination, may_connect, read_request

router = APIRouter(tags=["Connected apps"])


class ConnectRequest(BaseModel):
    request: str = Field(max_length=8000)


class ConnectDecision(ConnectRequest):
    approve: bool
    may_change: bool = False


class ConnectPreview(BaseModel):
    app: str
    sends_to: str
    wants_change: bool
    allowed: bool


class Redirect(BaseModel):
    url: str


class ConnectionOut(BaseModel):
    id: str
    app: str
    may_change: bool
    connected_at: datetime
    last_used_at: Optional[datetime] = None


class MyConnections(BaseModel):
    allowed: bool
    address: str
    connections: List[ConnectionOut]


class AppAccess(BaseModel):
    audience: Literal["OFF", "STAFF", "EVERYONE"]


@router.post("/connections/preview", response_model=ConnectPreview)
async def preview_connection(req: ConnectRequest, current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    app, asked = await read_request(db, req.request)
    return {
        "app": app.name,
        "sends_to": destination(AnyUrl(asked["code"]["redirect_uri"])),
        "wants_change": "change" in asked["scopes"],
        "allowed": may_connect(current_user),
    }


@router.post("/connections", response_model=Redirect)
@limiter.limit("20/minute")
async def decide_connection(request: Request, req: ConnectDecision, current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"url": await approve(db, current_user, req.request, req.may_change) if req.approve else await decline(db, req.request)}


@router.get("/connections", response_model=MyConnections)
async def my_connections(current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    stmt = (
        select(AppGrant, ConnectedApp.name)
        .join(ConnectedApp, ConnectedApp.id == AppGrant.app_id)
        .where(AppGrant.user_id == current_user.id, AppGrant.access_hash.is_not(None))
        .order_by(AppGrant.created_at.desc())
    )
    return {
        "allowed": may_connect(current_user),
        "address": MCP_URL,
        "connections": [
            {"id": g.id, "app": name, "may_change": g.may_change, "connected_at": as_utc(g.created_at), "last_used_at": g.last_used_at and as_utc(g.last_used_at)}
            for g, name in (await db.execute(stmt)).all()
        ],
    }


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(connection_id: str, current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    grant = await db.get(AppGrant, connection_id)
    if not grant or grant.user_id != current_user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no such connection")
    app = await db.get(ConnectedApp, grant.app_id)
    await db.delete(grant)
    record(db, current_user, "account", f"disconnected {app.name} from their account", current_user.employee)
    await db.commit()


@router.get("/company/connections", response_model=AppAccess)
async def get_app_access(current_user: Profile = Depends(require_roles(["ADMIN"]))):
    return {"audience": current_user.company.app_access}


@router.put("/company/connections", response_model=AppAccess)
async def set_app_access(req: AppAccess, current_user: Profile = Depends(require_roles(["ADMIN"])), db: AsyncSession = Depends(get_db)):
    """Takes effect on the next call of every connected app."""
    if current_user.company.app_access != req.audience:
        current_user.company.app_access = req.audience
        who = {"OFF": "nobody", "STAFF": "HR and admins", "EVERYONE": "everyone"}[req.audience]
        record(db, current_user, "settings", f"changed who may connect their own AI assistant to {who}")
        await db.commit()
    return req
