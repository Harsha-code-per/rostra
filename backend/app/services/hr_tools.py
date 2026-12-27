"""What an AI assistant may do for the signed-in person, used by the in-app assistant and by MCP.

Every tool acts as that person: it calls the same functions as the screens, so it sees no more than they do and
leaves the same entries in the change log. Tools marked `staff` are for HR and admins. Tools marked `changes`
alter data; the in-app assistant only prepares them, and the person confirms.
"""
from dataclasses import dataclass
from datetime import date
from typing import Any, Awaitable, Callable, Literal, Optional

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.attendance import get_my_attendance_history, list_company_attendance
from app.api.company import company_activity, get_holidays, my_activity
from app.api.employees import find_employee
from app.api.leaves import apply_leave, approve_leave, cancel_leave_request, get_my_leaves, reject_leave
from app.api.payroll import get_employee_payroll, get_my_payroll, get_register
from app.core.clock import today_ist
from app.core.permissions import role_value
from app.models.employee import Employee, EmployeeStatus
from app.models.leave import LeaveStatus
from app.models.profile import Profile
from app.schemas.leave import LeaveApplyRequest, LeaveReviewRequest
from app.services.calendar_service import WORK_WEEKS
from app.services.leave_service import get_leave_balances, list_leave_requests


class ToolError(Exception):
    """The message is meant for the assistant and the person."""


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(Args):
    pass


class MonthArgs(Args):
    month: Optional[int] = Field(None, ge=1, le=12, description="1 to 12. Leave out for the current month.")
    year: Optional[int] = Field(None, ge=2000, le=2100)


class DatesArgs(Args):
    start_date: Optional[date] = Field(None, description="YYYY-MM-DD")
    end_date: Optional[date] = Field(None, description="YYYY-MM-DD")


class PeopleArgs(Args):
    search: str = Field("", max_length=100, description="Part of a name, email or employee code. Empty lists everyone.")
    department: str = Field("", max_length=100)


class PersonArgs(Args):
    employee_code: str = Field(max_length=50, description="Such as EMP-004. Use find_people to look it up.")


class PersonMonthArgs(PersonArgs, MonthArgs):
    pass


class LeaveListArgs(Args):
    status: Optional[Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]] = None


class DayArgs(Args):
    day: Optional[date] = Field(None, description="YYYY-MM-DD. Leave out for today.")


class LeaveRequestArgs(Args):
    leave_type: Literal["PAID", "SICK", "CASUAL", "UNPAID"]
    start_date: date = Field(description="YYYY-MM-DD")
    end_date: date = Field(description="YYYY-MM-DD, the last day off")
    half_day: bool = Field(False, description="Half a day off. Only when both dates are the same.")
    reason: str = Field(min_length=3, max_length=2000)


class LeaveIdArgs(Args):
    leave_id: str = Field(max_length=36, description="The id of the leave request")


class DecideLeaveArgs(LeaveIdArgs):
    decision: Literal["APPROVE", "REJECT"]
    comment: str = Field("", max_length=2000, description="Shown to the employee")


def _month(a: MonthArgs) -> tuple[int, int]:
    today = today_ist()
    return a.year or today.year, a.month or today.month


async def my_payslip(db: AsyncSession, me: Profile, a: MonthArgs) -> Any:
    year, month = _month(a)
    return await get_my_payroll(month, year, me, db)


async def my_leave(db: AsyncSession, me: Profile, a: NoArgs) -> Any:
    return await get_my_leaves(me, db)


async def my_attendance(db: AsyncSession, me: Profile, a: DatesArgs) -> Any:
    return await get_my_attendance_history(a.start_date, a.end_date, me, db)


async def who_opened_my_record(db: AsyncSession, me: Profile, a: NoArgs) -> Any:
    return await my_activity(50, 0, me, db)


async def company_calendar(db: AsyncSession, me: Profile, a: NoArgs) -> Any:
    return {"today": today_ist(), "working_week": WORK_WEEKS[me.company.work_week], "holidays": await get_holidays(me, db)}


async def find_people(db: AsyncSession, me: Profile, a: PeopleArgs) -> Any:
    """The directory every colleague can see. Pay and contact details are not in it."""
    like = f"%{a.search.strip()}%"
    stmt = (
        select(Employee)
        .where(
            Employee.company_id == me.company_id,
            Employee.status != EmployeeStatus.TERMINATED,
            or_(Employee.first_name.ilike(like), Employee.last_name.ilike(like), (Employee.first_name + " " + Employee.last_name).ilike(like),
                Employee.email.ilike(like), Employee.employee_id.ilike(like)),
        )
        .order_by(Employee.employee_id)
        .limit(100)
    )
    if a.department:
        stmt = stmt.where(Employee.department.ilike(a.department))
    return [
        {"employee_code": e.employee_id, "name": f"{e.first_name} {e.last_name}".strip(), "department": e.department, "job_title": e.designation,
         "email": e.email, "on_leave": e.status == EmployeeStatus.ON_LEAVE}
        for e in (await db.execute(stmt)).scalars()
    ]


async def person_payslip(db: AsyncSession, me: Profile, a: PersonMonthArgs) -> Any:
    year, month = _month(a)
    return await get_employee_payroll(a.employee_code, month, year, me, db)


async def person_leave(db: AsyncSession, me: Profile, a: PersonArgs) -> Any:
    emp = await find_employee(db, me.company_id, a.employee_code)
    return {
        "balances": await get_leave_balances(db, emp.id, me.company_id),
        "requests": await list_leave_requests(db, company_id=me.company_id, employee_id=emp.id, limit=50),
    }


async def leave_requests(db: AsyncSession, me: Profile, a: LeaveListArgs) -> Any:
    return await list_leave_requests(db, company_id=me.company_id, status_filter=a.status and LeaveStatus(a.status), limit=100)


async def attendance_on_day(db: AsyncSession, me: Profile, a: DayArgs) -> Any:
    return await list_company_attendance(a.day, None, me, db)


async def payroll_checks(db: AsyncSession, me: Profile, a: MonthArgs) -> Any:
    year, month = _month(a)
    register = jsonable_encoder(await get_register(year, month, me, db))
    slips = register.pop("payslips")
    totals = {k: round(sum(s[k] for s in slips), 2) for k in ("gross_salary", "total_deductions", "net_salary")}
    return {**register, "people": len(slips), "totals": totals}


async def payroll_changes(db: AsyncSession, me: Profile, a: MonthArgs) -> Any:
    year, month = _month(a)
    before_year, before_month = (year - 1, 12) if month == 1 else (year, month - 1)
    now, before = [
        {s["employee_id"]: s for s in jsonable_encoder(await get_register(y, m, me, db))["payslips"]} for y, m in ((year, month), (before_year, before_month))
    ]
    changes = []
    for code in now.keys() | before.keys():
        new, old = now.get(code), before.get(code)
        was = {ln["key"]: ln for ln in old["earnings"] + old["deductions"]} if old else {}
        lines = {ln["key"]: ln for ln in new["earnings"] + new["deductions"]} if new else {}
        difference = round((new or {"net_salary": 0})["net_salary"] - (old or {"net_salary": 0})["net_salary"], 2)
        moved = [
            {"line": (lines.get(k) or was[k])["label"], "before": was.get(k, {}).get("amount", 0), "now": lines.get(k, {}).get("amount", 0),
             "why_now": lines.get(k, {}).get("why"), "why_before": was.get(k, {}).get("why")}
            for k in sorted(lines.keys() | was.keys())
            if lines.get(k, {}).get("amount", 0) != was.get(k, {}).get("amount", 0)
        ]
        if moved:
            changes.append({"employee_code": code, "name": (new or old)["employee_name"], "net_before": old and old["net_salary"], "net_now": new and new["net_salary"],
                            "difference": difference, "lines": moved})
    changes.sort(key=lambda c: -abs(c["difference"]))
    return {"month": f"{year}-{month:02}", "compared_with": f"{before_year}-{before_month:02}", "people_with_changes": len(changes), "largest_changes": changes[:40]}


async def change_log(db: AsyncSession, me: Profile, a: NoArgs) -> Any:
    return await company_activity(100, 0, me, db)


async def request_leave(db: AsyncSession, me: Profile, a: LeaveRequestArgs) -> Any:
    return await apply_leave(LeaveApplyRequest(**a.model_dump()), me, db)


async def cancel_leave(db: AsyncSession, me: Profile, a: LeaveIdArgs) -> Any:
    return await cancel_leave_request(a.leave_id, me, db)


async def decide_leave(db: AsyncSession, me: Profile, a: DecideLeaveArgs) -> Any:
    act = approve_leave if a.decision == "APPROVE" else reject_leave
    return await act(a.leave_id, LeaveReviewRequest(hr_comments=a.comment), me, db)


def _span(start: date, end: date) -> str:
    return f"on {start:%d %b %Y}" if start == end else f"from {start:%d %b %Y} to {end:%d %b %Y}"


async def _their_leave(db: AsyncSession, me: Profile, leave_id: str) -> dict:
    found = jsonable_encoder(await list_leave_requests(db, company_id=me.company_id, leave_id=leave_id))
    mine = me.employee and found and found[0]["employee_id"] in (me.employee.id, me.employee.employee_id)
    if not found or not (mine or is_staff(me)):
        raise ToolError("There is no such leave request.")
    r = found[0]
    span = _span(date.fromisoformat(r["start_date"]), date.fromisoformat(r["end_date"]))
    return {"text": f"{'half a day of ' if r['half_day'] else ''}{r['leave_type'].lower()} leave {span}", "name": r["employee_name"], "mine": bool(mine)}


async def _say_request(db: AsyncSession, me: Profile, a: LeaveRequestArgs) -> str:
    return f"Ask for {'half a day of ' if a.half_day else ''}{a.leave_type.lower()} leave {_span(a.start_date, a.end_date)}. Reason: {a.reason}"


async def _say_cancel(db: AsyncSession, me: Profile, a: LeaveIdArgs) -> str:
    leave = await _their_leave(db, me, a.leave_id)
    return f"Cancel {'your' if leave['mine'] else leave['name'] + '’s'} {leave['text']}"


async def _say_decide(db: AsyncSession, me: Profile, a: DecideLeaveArgs) -> str:
    leave = await _their_leave(db, me, a.leave_id)
    return f"{a.decision.capitalize()} {leave['name']}’s {leave['text']}" + (f". Comment: {a.comment}" if a.comment else "")


@dataclass(frozen=True)
class Tool:
    run: Callable[[AsyncSession, Profile, Any], Awaitable[Any]]
    args: type[Args]
    title: str
    description: str
    staff: bool = False
    say: Optional[Callable[[AsyncSession, Profile, Any], Awaitable[str]]] = None  # what a change will do, in words

    @property
    def name(self) -> str:
        return self.run.__name__

    @property
    def changes(self) -> bool:
        return self.say is not None

    @property
    def schema(self) -> dict:
        """Plain JSON Schema. Some providers reject `anyOf` with null, so optional fields are simply not required."""
        raw = self.args.model_json_schema()
        fields = {}
        for name, spec in raw.get("properties", {}).items():
            options = [o for o in spec.pop("anyOf", []) if o.get("type") != "null"]
            fields[name] = {k: v for k, v in {**spec, **(options[0] if options else {})}.items() if k not in ("title", "default")}
        return {"type": "object", "properties": fields, "required": raw.get("required", []), "additionalProperties": False}


TOOLS = {
    t.name: t
    for t in (
        Tool(my_payslip, MonthArgs, "My payslip", "The signed-in person's own payslip for a month. Every line has a `why`. An ESTIMATE can still change; FINAL cannot."),
        Tool(my_leave, NoArgs, "My leave", "The signed-in person's leave balances for this year and their leave requests with ids."),
        Tool(my_attendance, DatesArgs, "My attendance", "The signed-in person's check-ins, check-outs and hours by day."),
        Tool(who_opened_my_record, NoArgs, "Who opened my record", "Who opened or changed the signed-in person's own record, and when."),
        Tool(company_calendar, NoArgs, "Company calendar", "Today's date, the company's working week and its holidays."),
        Tool(find_people, PeopleArgs, "Find people", "The staff directory: name, employee code, department, job title, email and whether they are on leave today."),
        Tool(person_payslip, PersonMonthArgs, "Someone's payslip", "One employee's payslip for a month, with the reason for every line. The employee can see that it was opened.", staff=True),
        Tool(person_leave, PersonArgs, "Someone's leave", "One employee's leave balances and requests.", staff=True),
        Tool(leave_requests, LeaveListArgs, "Leave requests", "The company's leave requests with ids, newest first, optionally only one status.", staff=True),
        Tool(attendance_on_day, DayArgs, "Attendance on a day", "Who was present, absent or on leave on one day.", staff=True),
        Tool(payroll_checks, MonthArgs, "Payroll checks", "Whether a payroll month is open or closed, its totals, and everything that looks wrong and should be fixed before closing.", staff=True),
        Tool(payroll_changes, MonthArgs, "What changed in payroll", "Compares a month's pay with the month before: who gets more or less, by which line, and why.", staff=True),
        Tool(change_log, NoArgs, "Change log", "The latest 100 entries of who changed or opened what in the company.", staff=True),
        Tool(request_leave, LeaveRequestArgs, "Ask for leave", "Asks for leave for the signed-in person. HR still has to approve it.", say=_say_request),
        Tool(cancel_leave, LeaveIdArgs, "Cancel leave", "Cancels a leave request by its id.", say=_say_cancel),
        Tool(decide_leave, DecideLeaveArgs, "Approve or reject leave", "Approves or rejects an employee's leave request by its id.", staff=True, say=_say_decide),
    )
}


def is_staff(user: Profile) -> bool:
    return role_value(user.role) in ("ADMIN", "HR")


def tools_for(user: Profile) -> list[Tool]:
    return [t for t in TOOLS.values() if user.company_id and (is_staff(user) or not t.staff)]


def _checked(user: Profile, name: str, raw: dict) -> tuple[Tool, Args]:
    tool = TOOLS.get(name)
    if tool not in tools_for(user):
        raise ToolError(f"There is no tool called {name} for this person.")
    try:
        return tool, tool.args.model_validate(raw)
    except ValidationError as e:
        raise ToolError("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())) from e


async def use_tool(db: AsyncSession, user: Profile, name: str, raw: dict) -> Any:
    tool, args = _checked(user, name, raw)
    try:
        return jsonable_encoder(await tool.run(db, user, args))
    except HTTPException as e:
        await db.rollback()
        raise ToolError(str(e.detail)) from e


async def describe_change(db: AsyncSession, user: Profile, name: str, raw: dict) -> tuple[str, dict]:
    """What a change would do, in words written here and not by the AI, plus its checked arguments."""
    tool, args = _checked(user, name, raw)
    return await tool.say(db, user, args), args.model_dump(mode="json")
