from datetime import date
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import get_current_user, require_roles
from app.core.statutory import NO_PROFESSIONAL_TAX, STATES, knows_professional_tax
from app.database import get_db
from app.models.company import Company, Holiday
from app.models.leave import LeaveType, LeaveTypeEnum
from app.models.profile import Profile
from app.schemas.company import AuditEventOut, CompanySettings, CompanySettingsOut, HolidayIn, HolidayOut
from app.services.audit_service import list_events, record
from app.services.export_service import export_company
from app.services.leave_service import get_or_create_leave_type

router = APIRouter(tags=["Company settings"])
ADMIN = require_roles(["ADMIN"])
STAFF = require_roles(["ADMIN", "HR"])
LEAVE_WITH_ALLOWANCE = (LeaveTypeEnum.PAID, LeaveTypeEnum.SICK, LeaveTypeEnum.CASUAL)


async def _settings(db: AsyncSession, company: Company) -> dict:
    types = {t: await get_or_create_leave_type(db, company.id, t) for t in LEAVE_WITH_ALLOWANCE}
    holidays = await db.execute(select(Holiday).where(Holiday.company_id == company.id).order_by(Holiday.day))
    return {
        **{f: getattr(company, f) for f in CompanySettings.model_fields if f not in ("leave_days", "carry_forward")},
        "leave_days": {t.value: lt.default_allocation for t, lt in types.items()},
        "carry_forward": {t.value: lt.carry_forward for t, lt in types.items()},
        "holidays": [{"id": h.id, "day": h.day, "name": h.name} for h in holidays.scalars()],
        "states": [
            {"code": code, "name": name, "professional_tax": "none" if code in NO_PROFESSIONAL_TAX else "calculated" if knows_professional_tax(code) else "unsupported"}
            for code, name in STATES.items()
        ],
    }


@router.get("/company/settings", response_model=CompanySettingsOut)
async def get_settings(current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)):
    return await _settings(db, current_user.company)


@router.put("/company/settings", response_model=CompanySettingsOut)
async def update_settings(req: CompanySettings, current_user: Profile = Depends(ADMIN), db: AsyncSession = Depends(get_db)):
    if req.state is not None and req.state not in STATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown state")
    if any(not 0 <= n <= 366 for n in [*req.leave_days.values(), *req.carry_forward.values()]):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Leave days must be between 0 and 366")
    company, changed = current_user.company, []
    for field, value in req.model_dump(exclude={"leave_days", "carry_forward"}).items():
        if getattr(company, field) != value:
            setattr(company, field, value)
            changed.append(field.replace("_", " ").replace("pf", "PF").replace("esi", "ESI").replace("require two step", "required two-step sign-in"))
    for name in sorted(req.leave_days.keys() | req.carry_forward.keys()):
        leave_type = (await db.execute(select(LeaveType).where(LeaveType.company_id == company.id, LeaveType.name == LeaveTypeEnum(name)))).scalar_one_or_none()
        leave_type = leave_type or await get_or_create_leave_type(db, company.id, LeaveTypeEnum(name))
        for field, value, words in (("default_allocation", req.leave_days.get(name), "leave days"), ("carry_forward", req.carry_forward.get(name), "leave carried over")):
            if value is not None and getattr(leave_type, field) != value:
                setattr(leave_type, field, value)
                changed.append(f"{name.lower()} {words}")
    if changed:
        record(db, current_user, "settings", f"changed company settings: {', '.join(changed)}")
    await db.commit()
    return await _settings(db, company)


@router.get("/company/export", response_class=Response)
async def export_data(current_user: Profile = Depends(ADMIN), db: AsyncSession = Depends(get_db)):
    data = await export_company(db, current_user.company)
    record(db, current_user, "viewed", "downloaded all company data, which includes everyone's contact details and pay")
    await db.commit()
    return Response(data, media_type="application/zip")


@router.get("/company/holidays", response_model=List[HolidayOut])
async def get_holidays(current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    stmt = select(Holiday).where(Holiday.company_id == current_user.company_id).order_by(Holiday.day)
    return [{"id": h.id, "day": h.day, "name": h.name} for h in (await db.execute(stmt)).scalars()]


@router.post("/company/holidays", response_model=HolidayOut, status_code=status.HTTP_201_CREATED)
async def add_holiday(req: HolidayIn, current_user: Profile = Depends(ADMIN), db: AsyncSession = Depends(get_db)):
    holiday = Holiday(company_id=current_user.company_id, day=req.day, name=req.name.strip())
    db.add(holiday)
    record(db, current_user, "settings", f"added the holiday {holiday.name} on {req.day:%d %b %Y}")
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "There is already a holiday on that day")
    return {"id": holiday.id, "day": holiday.day, "name": holiday.name}


@router.delete("/company/holidays/{day}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_holiday(day: date, current_user: Profile = Depends(ADMIN), db: AsyncSession = Depends(get_db)):
    stmt = select(Holiday).where(Holiday.company_id == current_user.company_id, Holiday.day == day)
    holiday = (await db.execute(stmt)).scalar_one_or_none()
    if not holiday:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No holiday on that day")
    await db.delete(holiday)
    record(db, current_user, "settings", f"removed the holiday {holiday.name} on {day:%d %b %Y}")
    await db.commit()


@router.get("/activity", response_model=List[AuditEventOut])
async def company_activity(
    limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0), current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)
):
    return await list_events(db, current_user.company_id, limit, offset)


@router.get("/activity/me", response_model=List[AuditEventOut])
async def my_activity(
    limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0), current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Who opened or changed the caller's own record."""
    if not current_user.employee:
        return []
    return await list_events(db, current_user.company_id, limit, offset, about=current_user.employee)
