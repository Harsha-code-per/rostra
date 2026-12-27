from datetime import timezone
from typing import List, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.core.security import decode_access_token
from app.models.profile import Profile, UserRole
from app.models.employee import Employee

security_scheme = HTTPBearer(auto_error=False)


# Which accounts each role may create, and later end. SUPER_ADMIN and ADMIN are never reachable through the API.
MANAGED_ROLES = {"ADMIN": {"HR", "EMPLOYEE"}, "HR": {"EMPLOYEE"}}


def role_value(role) -> str:
    return role.value if isinstance(role, UserRole) else str(role)


async def get_signed_in_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: AsyncSession = Depends(get_db),
) -> Profile:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return await load_person(db, user_id, payload.get("iat"))


async def load_person(db: AsyncSession, user_id: str, issued_at: Optional[int]) -> Profile:
    """The account behind a session or a connected app, refused once it, its password or its workspace no longer allows it."""
    stmt = (
        select(Profile)
        .where(Profile.id == user_id)
        .options(
            selectinload(Profile.company),
            selectinload(Profile.employee).selectinload(Employee.salary_structure),
        )
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User associated with this token does not exist",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.may_sign_in:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account has been deactivated or disabled",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.company and (not user.company.is_active or user.company.status != "ACTIVE"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This workspace is suspended. Contact your administrator or Rostra support.",
        )

    if user.password_changed_at and issued_at is not None:
        pwd_dt = user.password_changed_at
        if pwd_dt.tzinfo is None:
            pwd_dt = pwd_dt.replace(tzinfo=timezone.utc)
        pwd_changed_ts = int(pwd_dt.timestamp())
        if issued_at < pwd_changed_ts:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been invalidated due to password change. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    return user


async def get_user_with_password(user: Profile = Depends(get_signed_in_user)) -> Profile:
    """Everyone except people still on their one-time password, who may only set a new one."""
    if user.must_reset_password:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Set your own password first, then sign in again.")
    return user


async def get_current_user(user: Profile = Depends(get_user_with_password)) -> Profile:
    """Also leaves out people who still have to set up the two-step sign-in their company requires."""
    if user.owes_two_step:
        raise HTTPException(status.HTTP_428_PRECONDITION_REQUIRED, "Your company requires two-step sign-in. Set it up to go on.")
    return user


def may_manage(actor: Profile, subject: Profile) -> bool:
    """Admins manage everyone; HR manages employees but not itself, other HR staff or admins."""
    return role_value(actor.role) == "ADMIN" or role_value(subject.role) in MANAGED_ROLES.get(role_value(actor.role), set())


def require_roles(allowed_roles: List[str]):
    async def role_checker(current_user: Profile = Depends(get_current_user)) -> Profile:
        user_role = role_value(current_user.role)
        if user_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Requires one of roles {allowed_roles}, but current role is {user_role}",
            )
        return current_user

    return role_checker
