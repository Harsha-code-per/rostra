from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, time
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import IST, as_utc, today_ist
from app.models.audit import AuditEvent
from app.models.employee import Employee
from app.models.profile import Profile


_through: ContextVar[str] = ContextVar("through", default="")


@contextmanager
def acting_through(app: str):
    """Entries made inside say which assistant the person used."""
    token = _through.set(f" through {app}")
    try:
        yield
    finally:
        _through.reset(token)


def actor_name(actor: Profile) -> str:
    emp = actor.employee
    return f"{emp.first_name} {emp.last_name}".strip() if emp else ("Rostra" if actor.company_id is None else actor.email)


def record(db: AsyncSession, actor: Profile, action: str, summary: str, subject: Optional[Employee] = None, company_id: Optional[str] = None) -> None:
    """Adds an entry to the caller's transaction, so a change and its record are saved together or not at all."""
    db.add(
        AuditEvent(
            company_id=company_id or actor.company_id,
            actor_id=actor.id,
            actor_name=actor_name(actor),
            subject_id=subject.id if subject else None,
            action=action,
            summary=summary + _through.get(),
        )
    )


async def record_view(db: AsyncSession, actor: Profile, summary: str, subject: Optional[Employee] = None) -> None:
    """Who looked at private details: one entry per viewer, person and day. Looking at your own is not logged."""
    if subject and actor.employee and actor.employee.id == subject.id:
        return
    seen = await db.execute(
        select(AuditEvent.id)
        .where(
            AuditEvent.actor_id == actor.id,
            AuditEvent.action == "viewed",
            AuditEvent.summary == summary + _through.get(),
            AuditEvent.subject_id == (subject.id if subject else None),
            AuditEvent.created_at >= datetime.combine(today_ist(), time.min, IST),
        )
        .limit(1)
    )
    if not seen.scalar_one_or_none():
        record(db, actor, "viewed", summary, subject)
        await db.commit()


async def list_events(db: AsyncSession, company_id: Optional[str], limit: int, offset: int, about: Optional[Employee] = None) -> list[dict]:
    stmt = (
        select(AuditEvent, Employee.first_name, Employee.last_name)
        .outerjoin(Employee, Employee.id == AuditEvent.subject_id)
        .where(AuditEvent.company_id == company_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if about:
        # Entries without a subject that touch everyone's details, such as opening the payroll register.
        everyone = and_(AuditEvent.subject_id.is_(None), AuditEvent.action.in_(["viewed", "payroll"]))
        stmt = stmt.where(or_(AuditEvent.subject_id == about.id, everyone), AuditEvent.created_at >= about.created_at)
    return [
        {
            "id": e.id,
            "at": as_utc(e.created_at),
            "actor": e.actor_name,
            "action": e.action,
            "summary": e.summary,
            "about": f"{first} {last}".strip() if first else None,
        }
        for e, first, last in (await db.execute(stmt)).all()
    ]
