from datetime import date, datetime, timezone
from typing import Optional, List, Dict, Any
from fastapi import HTTPException, status
from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.clock import as_utc, today_ist
from app.models.leave import LeaveAdjustment, LeaveRequest, LeaveType, LeaveTypeEnum, LeaveStatus
from app.models.company import Company
from app.models.employee import Employee, EmployeeStatus
from app.models.attendance import Attendance, AttendanceStatus
from app.models.profile import Profile, UserRole
from app.models.notification import Notification
from app.services.audit_service import record as audit
from app.services.calendar_service import WorkCalendar, assert_months_open, load_calendar


MAX_LEAVE_DAYS = 90

DEFAULT_QUOTAS = {
    "PAID": 15,
    "SICK": 10,
    "CASUAL": 7,
    "UNPAID": 0,
}


async def sync_leave_status(db: AsyncSession, company_id: str) -> None:
    """ON_LEAVE simply means 'has approved leave today', so it is refreshed whenever the staff list is read."""
    today = today_ist()
    away = exists().where(
        LeaveRequest.employee_id == Employee.id,
        LeaveRequest.status == LeaveStatus.APPROVED,
        LeaveRequest.start_date <= today,
        LeaveRequest.end_date >= today,
        LeaveRequest.half_day.is_(False),  # they work the other half
    )
    for old, new, condition in ((EmployeeStatus.ACTIVE, EmployeeStatus.ON_LEAVE, away), (EmployeeStatus.ON_LEAVE, EmployeeStatus.ACTIVE, ~away)):
        await db.execute(
            update(Employee)
            .where(Employee.company_id == company_id, Employee.status == old, condition)
            .values(status=new, updated_at=Employee.updated_at)
        )
    await db.commit()


async def get_or_create_leave_type(db: AsyncSession, company_id: str, type_enum: LeaveTypeEnum) -> LeaveType:
    stmt = select(LeaveType).where(
        LeaveType.company_id == company_id,
        LeaveType.name == type_enum,
    )
    result = await db.execute(stmt)
    lt = result.scalar_one_or_none()
    if not lt:
        lt = LeaveType(
            company_id=company_id,
            name=type_enum,
            is_paid=(type_enum != LeaveTypeEnum.UNPAID),
            default_allocation=DEFAULT_QUOTAS.get(type_enum.value, 10),
            description=f"{type_enum.value} Leave",
        )
        db.add(lt)
        await db.commit()
        await db.refresh(lt)
    return lt


async def apply_for_leave(
    db: AsyncSession,
    employee: Employee,
    company_id: str,
    leave_type_enum: LeaveTypeEnum,
    start_date: date,
    end_date: date,
    reason: str,
    attachment_url: Optional[str] = None,
    half_day: bool = False,
) -> LeaveRequest:
    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="End date cannot be earlier than start date",
        )

    if half_day and start_date != end_date:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A half day is for one date. Send a separate request for the other days.")

    if (end_date - start_date).days >= MAX_LEAVE_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A single leave request cannot exceed {MAX_LEAVE_DAYS} days",
        )

    # Only working days use up leave: weekly offs and holidays inside the range are free.
    calendar = await load_calendar(db, company_id)
    computed_days = len(calendar.working_days(start_date, end_date))
    if not computed_days:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Those days are already off. There is nothing to apply for.")
    if half_day:
        computed_days = 0.5
    await assert_months_open(db, company_id, start_date, end_date)

    clash = (
        await db.execute(
            select(LeaveRequest).where(
                LeaveRequest.employee_id == employee.id,
                LeaveRequest.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED]),
                LeaveRequest.start_date <= end_date,
                LeaveRequest.end_date >= start_date,
            ).limit(1)
        )
    ).scalar_one_or_none()
    if clash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You already have {clash.status.value.lower()} leave from {clash.start_date:%d %b} to {clash.end_date:%d %b}.",
        )

    leave_type = await get_or_create_leave_type(db, company_id, leave_type_enum)
    if leave_type.is_paid:
        for year in range(start_date.year, end_date.year + 1):
            needed = 0.5 if half_day else _days_in_year(calendar, start_date, end_date, year)
            balance = (await get_leave_balances(db, employee.id, company_id, year))[leave_type_enum.value]
            free = balance["remaining"] - balance["pending"]
            if needed > free:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    f"That needs {needed:g} {'day' if needed == 1 else 'days'}, but you have {max(0, free):g} {leave_type_enum.value.lower()} leave days left for {year}. "
                    "Apply for fewer days, or use unpaid leave for the rest.",
                )

    leave_req = LeaveRequest(
        company_id=company_id,
        employee_id=employee.id,
        leave_type_id=leave_type.id,
        start_date=start_date,
        end_date=end_date,
        total_days=computed_days,
        half_day=half_day,
        reason=reason,
        attachment_url=attachment_url,
        status=LeaveStatus.PENDING,
    )
    db.add(leave_req)

    # Dispatch notification to HR users in this company
    hr_stmt = select(Profile).where(
        Profile.company_id == company_id,
        Profile.role.in_([UserRole.HR, UserRole.ADMIN]),
    )
    hr_result = await db.execute(hr_stmt)
    hr_users = hr_result.scalars().all()

    for hr_user in hr_users:
        notif = Notification(
            company_id=company_id,
            user_id=hr_user.id,
            type="LEAVE_SUBMITTED",
            title=f"New Leave Request from {employee.first_name} {employee.last_name}",
            message=f"{computed_days:g} day(s) {leave_type_enum.value} leave applied for {start_date} to {end_date}.",
        )
        db.add(notif)

    await db.commit()
    await db.refresh(leave_req)
    return leave_req


async def review_leave_request(
    db: AsyncSession,
    leave_id: str,
    company_id: str,
    new_status: LeaveStatus,
    hr_comments: Optional[str],
    reviewer: Profile,
) -> LeaveRequest:
    stmt = (
        select(LeaveRequest)
        .where(
            LeaveRequest.company_id == company_id,
            LeaveRequest.id == leave_id,
        )
        .options(
            selectinload(LeaveRequest.employee).selectinload(Employee.profile),
            selectinload(LeaveRequest.leave_type),
        )
    )
    result = await db.execute(stmt)
    req = result.scalar_one_or_none()

    if not req:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Leave request not found in this company",
        )

    if req.employee.user_id == reviewer.id:
        others = await db.execute(
            select(func.count())
            .select_from(Profile)
            .join(Employee, Employee.user_id == Profile.id)
            .where(
                Profile.company_id == company_id,
                Profile.id != reviewer.id,
                Profile.role.in_([UserRole.ADMIN, UserRole.HR]),
                Profile.is_active,
                Employee.status != EmployeeStatus.TERMINATED,
            )
        )
        if others.scalar_one():
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Someone else in HR has to decide your own leave.")

    if req.status != LeaveStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This leave request was already {req.status.value.lower()}",
        )

    req.status = new_status
    req.hr_comments = hr_comments or ""
    req.reviewed_by = reviewer.id
    req.reviewed_at = datetime.now(timezone.utc)

    if new_status == LeaveStatus.APPROVED:
        await assert_months_open(db, company_id, req.start_date, req.end_date)
    if new_status == LeaveStatus.APPROVED and not req.half_day:  # on a half day they still check in
        calendar = await load_calendar(db, company_id)
        emp = req.employee

        # Populate / update attendance records for each working day in the leave range (one query, not one per day)
        existing = (
            await db.execute(
                select(Attendance).where(
                    Attendance.company_id == company_id,
                    Attendance.employee_id == emp.id,
                    Attendance.work_date.between(req.start_date, req.end_date),
                )
            )
        ).scalars().all()
        by_date = {a.work_date: a for a in existing}
        note = f"Approved {req.leave_type.name.value} Leave"
        for day in calendar.working_days(req.start_date, req.end_date):
            att = by_date.get(day)
            if att and att.check_in:
                continue  # they came to work after all; the day counts as worked
            if att:
                att.status, att.notes = AttendanceStatus.ON_LEAVE, note
            else:
                db.add(
                    Attendance(
                        company_id=company_id, employee_id=emp.id, work_date=day, total_hours=0.0, status=AttendanceStatus.ON_LEAVE, notes=note
                    )
                )

    # Notify employee
    if req.employee and req.employee.profile:
        notif = Notification(
            company_id=company_id,
            user_id=req.employee.profile.id,
            type=f"LEAVE_{new_status.value}",
            title=f"Leave Request {new_status.value.capitalize()}",
            message=f"Your {req.leave_type.name.value} leave ({req.start_date} to {req.end_date}) was {new_status.value.lower()} by {reviewer.email}. Note: {hr_comments or 'None'}",
        )
        db.add(notif)

    audit(db, reviewer, "leave", f"{new_status.value.lower()} {req.leave_type.name.value.lower()} leave from {req.start_date:%d %b} to {req.end_date:%d %b %Y}", req.employee)
    await db.commit()
    await sync_leave_status(db, company_id)
    await db.refresh(req)
    return req


async def cancel_leave(db: AsyncSession, leave_id: str, actor: Profile) -> LeaveRequest:
    """People can withdraw their own request until it starts; HR and admins can cancel anyone's at any time."""
    stmt = (
        select(LeaveRequest)
        .where(LeaveRequest.company_id == actor.company_id, LeaveRequest.id == leave_id)
        .options(selectinload(LeaveRequest.employee), selectinload(LeaveRequest.leave_type))
    )
    req = (await db.execute(stmt)).scalar_one_or_none()
    own = req is not None and req.employee.user_id == actor.id
    is_staff = actor.role in (UserRole.ADMIN, UserRole.HR)
    if not req or not (own or is_staff):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Leave request not found in this company")
    if req.status not in (LeaveStatus.PENDING, LeaveStatus.APPROVED):
        raise HTTPException(status.HTTP_409_CONFLICT, f"This leave request was already {req.status.value.lower()}")
    if req.status == LeaveStatus.APPROVED:
        if req.start_date <= today_ist() and not is_staff:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This leave has already started. Ask HR to change it.")
        await assert_months_open(db, actor.company_id, req.start_date, req.end_date)
        if not req.half_day:
            await db.execute(
                delete(Attendance).where(
                    Attendance.employee_id == req.employee_id,
                    Attendance.work_date.between(req.start_date, req.end_date),
                    Attendance.status == AttendanceStatus.ON_LEAVE,
                    Attendance.check_in.is_(None),
                )
            )
    req.status = LeaveStatus.CANCELLED
    audit(db, actor, "leave", f"cancelled {req.leave_type.name.value.lower()} leave from {req.start_date:%d %b} to {req.end_date:%d %b %Y}", req.employee)
    if not own:
        db.add(Notification(company_id=req.company_id, user_id=req.employee.user_id, type="LEAVE_CANCELLED", title="Leave cancelled", message=f"Your leave from {req.start_date} to {req.end_date} was cancelled by HR."))
    await db.commit()
    await sync_leave_status(db, actor.company_id)
    return req


def _days_in_year(calendar: WorkCalendar, start: date, end: date, year: int) -> int:
    return len(calendar.working_days(max(start, date(year, 1, 1)), min(end, date(year, 12, 31))))


async def get_leave_balances(db: AsyncSession, employee_id: str, company_id: str, year: Optional[int] = None) -> Dict[str, Dict[str, float]]:
    """Balances for one calendar year. Unused days move into the next year up to the limit of their leave type.

    shortcut: earlier years are counted with today's allowance and limit, keep them per year when a company changes its policy."""
    this_year = today_ist().year
    year = year or this_year
    joined, company_since = (
        await db.execute(select(Employee.joining_date, Company.created_at).join(Company, Company.id == Employee.company_id).where(Employee.id == employee_id))
    ).one()
    # Leave taken before the company used Rostra is unknown, so nothing carries over from those years. HR can add it by hand.
    first = min(year, max(joined.year, as_utc(company_since).year))
    calendar = await load_calendar(db, company_id)
    requests = (
        await db.execute(
            select(LeaveRequest)
            .where(
                LeaveRequest.company_id == company_id,
                LeaveRequest.employee_id == employee_id,
                LeaveRequest.status.in_([LeaveStatus.APPROVED, LeaveStatus.PENDING]),
                LeaveRequest.start_date <= date(year, 12, 31),
                LeaveRequest.end_date >= date(first, 1, 1),
            )
            .options(selectinload(LeaveRequest.leave_type))
        )
    ).scalars().all()
    types = (await db.execute(select(LeaveType).where(LeaveType.company_id == company_id))).scalars().all()
    quotas = {**DEFAULT_QUOTAS, **{t.name.value: t.default_allocation for t in types}}
    limits = {t.name.value: t.carry_forward for t in types if t.is_paid}
    adjustments: Dict[tuple[str, int], float] = {}
    rows = await db.execute(
        select(LeaveType.name, LeaveAdjustment.year, LeaveAdjustment.days)
        .join(LeaveType, LeaveType.id == LeaveAdjustment.leave_type_id)
        .where(LeaveAdjustment.company_id == company_id, LeaveAdjustment.employee_id == employee_id)
    )
    for name, y, days in rows.all():
        adjustments[name.value, y] = adjustments.get((name.value, y), 0) + float(days)

    out: Dict[str, Dict[str, float]] = {}
    for y in range(first, year + 1):
        used, pending = dict.fromkeys(quotas, 0.0), dict.fromkeys(quotas, 0.0)
        for req in requests:
            days = _days_in_year(calendar, req.start_date, req.end_date, y)
            (used if req.status == LeaveStatus.APPROVED else pending)[req.leave_type.name.value] += days / 2 if req.half_day else days
        before, out = out, {}
        for name, quota in quotas.items():
            # Days still open this year can be used until 31 December, so next year does not count on them yet.
            left = before[name]["allocated"] - before[name]["used"] if before and y <= this_year else 0
            carried = max(0.0, min(float(limits.get(name, 0)), left))
            adjusted = adjustments.get((name, y), 0.0)
            allocated = quota + carried + adjusted
            out[name] = {
                "allocated": allocated,
                "carried": carried,
                "adjusted": adjusted,
                "used": used[name],
                "pending": pending[name],
                "remaining": max(0.0, allocated - used[name]),
            }
    return out


async def adjust_balance(db: AsyncSession, actor: Profile, employee: Employee, type_enum: LeaveTypeEnum, days: float, reason: str) -> None:
    """Changes this year's balance for one person, on the record."""
    leave_type = await get_or_create_leave_type(db, employee.company_id, type_enum)
    year = today_ist().year
    db.add(LeaveAdjustment(company_id=employee.company_id, employee_id=employee.id, leave_type_id=leave_type.id, year=year, days=days, reason=reason))
    audit(db, actor, "leave", f"{'added' if days > 0 else 'took away'} {abs(days):g} {type_enum.value.lower()} leave days for {year}: {reason}", employee)
    await db.commit()


async def list_leave_requests(
    db: AsyncSession,
    company_id: str,
    employee_id: Optional[str] = None,
    status_filter: Optional[LeaveStatus] = None,
    leave_id: Optional[str] = None,
    limit: int = 500,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    stmt = (
        select(LeaveRequest)
        .where(LeaveRequest.company_id == company_id)
        .options(
            selectinload(LeaveRequest.employee),
            selectinload(LeaveRequest.leave_type),
            selectinload(LeaveRequest.reviewer),
        )
        .order_by(LeaveRequest.created_at.desc())
    )

    if employee_id:
        stmt = stmt.where(LeaveRequest.employee_id == employee_id)
    if status_filter:
        stmt = stmt.where(LeaveRequest.status == status_filter)
    if leave_id:
        stmt = stmt.where(LeaveRequest.id == leave_id)

    result = await db.execute(stmt.limit(limit).offset(offset))
    requests = result.scalars().all()

    items = []
    for r in requests:
        emp = r.employee
        reviewer_name = r.reviewer.email if r.reviewer else None
        items.append({
            "id": r.id,
            "employee_id": emp.employee_id if emp else "",
            "employee_name": f"{emp.first_name} {emp.last_name}" if emp else "Unknown",
            "department": emp.department if emp else "General",
            "avatar_url": emp.avatar_url if emp else None,
            "leave_type": r.leave_type.name.value if r.leave_type else "PAID",
            "start_date": r.start_date,
            "end_date": r.end_date,
            "total_days": float(r.total_days),
            "half_day": r.half_day,
            "reason": r.reason,
            "attachment_url": r.attachment_url,
            "status": r.status.value,
            "hr_comments": r.hr_comments,
            "reviewed_by": reviewer_name,
            "reviewed_at": r.reviewed_at,
            "created_at": r.created_at,
        })

    return items

