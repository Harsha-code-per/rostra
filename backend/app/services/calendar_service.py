from datetime import date, timedelta
from typing import Iterator

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company, Holiday
from app.models.payroll import PayrollRun

WORK_WEEKS = {
    "MON_FRI": "Monday to Friday",
    "MON_SAT": "Monday to Saturday",
    "ALT_SAT": "Monday to Saturday, second and fourth Saturday off",
}


class WorkCalendar:
    def __init__(self, work_week: str, holidays: set[date]):
        self.work_week, self.holidays = work_week, holidays

    def is_working(self, day: date) -> bool:
        if day.weekday() == 6 or day in self.holidays:
            return False
        if day.weekday() == 5:
            return self.work_week == "MON_SAT" or (self.work_week == "ALT_SAT" and (day.day - 1) // 7 not in (1, 3))
        return True

    def working_days(self, start: date, end: date) -> list[date]:
        return [d for d in days(start, end) if self.is_working(d)]


def days(start: date, end: date) -> Iterator[date]:
    return (start + timedelta(days=i) for i in range((end - start).days + 1))


async def load_calendar(db: AsyncSession, company_id: str) -> WorkCalendar:
    work_week = (await db.execute(select(Company.work_week).where(Company.id == company_id))).scalar_one()
    holidays = (await db.execute(select(Holiday.day).where(Holiday.company_id == company_id))).scalars().all()
    return WorkCalendar(work_week, set(holidays))


async def assert_months_open(db: AsyncSession, company_id: str, start: date, end: date) -> None:
    """Refuses a change that would contradict payslips already issued."""
    key = PayrollRun.year * 100 + PayrollRun.month
    closed = (
        await db.execute(
            select(PayrollRun)
            .where(PayrollRun.company_id == company_id, key.between(start.year * 100 + start.month, end.year * 100 + end.month))
            .order_by(key)
            .limit(1)
        )
    ).scalar_one_or_none()
    if closed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payroll for {date(closed.year, closed.month, 1):%B %Y} is closed. An admin has to reopen it before this can change.",
        )
