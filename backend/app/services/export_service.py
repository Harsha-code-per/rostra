"""Everything a company has stored, as spreadsheets in one ZIP. The company can take its records elsewhere at any time."""
import csv
import io
import json
import re
import zipfile
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.attendance import Attendance
from app.models.audit import AuditEvent
from app.models.company import Company, Holiday
from app.models.employee import Employee
from app.models.leave import LeaveAdjustment, LeaveRequest, LeaveType
from app.models.payroll import OneOffPayment, PayrollRun, Payslip, SalaryRevision
from app.models.profile import Profile
from app.services.pay_details import NAMES, read_details

FILES = {
    "people": (Employee, Employee.employee_id),
    "attendance": (Attendance, Attendance.work_date),
    "leave-types": (LeaveType, LeaveType.name),
    "leave-requests": (LeaveRequest, LeaveRequest.start_date),
    "leave-corrections": (LeaveAdjustment, LeaveAdjustment.created_at),
    "holidays": (Holiday, Holiday.day),
    "salary-history": (SalaryRevision, SalaryRevision.effective_from),
    "one-off-payments": (OneOffPayment, OneOffPayment.created_at),
    "closed-months": (PayrollRun, PayrollRun.finalized_at),
    "payslips": (Payslip, Payslip.run_id),
    "change-log": (AuditEvent, AuditEvent.created_at),
}


def _cell(value: Any, names: Dict[str, str]) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, str):
        # A leading = + - @ would run as a formula when the file is opened in a spreadsheet.
        return re.sub(r"^(?=[=+\-@\t\r])", "'", names.get(value, value))
    return value


def _zip(sheets: Dict[str, tuple[List[str], List[List[Any]]]]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, (head, rows) in sheets.items():
            text = io.StringIO()
            csv.writer(text).writerows([head, *rows])
            archive.writestr(f"{name}.csv", "\ufeff" + text.getvalue())
    return out.getvalue()


async def export_company(db: AsyncSession, company: Company) -> bytes:
    mine = {}
    for name, (model, order) in FILES.items():
        stmt = select(*model.__table__.columns).where(model.company_id == company.id).order_by(order)
        mine[name] = (await db.execute(stmt)).mappings().all()
    accounts = await db.execute(select(Profile.id, Profile.email).where(Profile.company_id == company.id))
    # Internal ids say nothing to a reader, so each is replaced by what it stands for.
    names = {i: email for i, email in accounts.all()}
    names |= {e["id"]: f"{e['employee_id']} {e['first_name']} {e['last_name']}".strip() for e in mine["people"]}
    names |= {t["id"]: t["name"].value for t in mine["leave-types"]}
    names |= {r["id"]: f"{r['year']}-{r['month']:02}" for r in mine["closed-months"]}

    sheets = {}
    for name, rows in mine.items():
        columns = [c.name for c in FILES[name][0].__table__.columns if c.name not in ("id", "company_id")]
        sheets[name] = ([c.replace("_", " ").capitalize() for c in columns], [[_cell(r[c], names) for c in columns] for r in rows])
    # Bank and tax details are stored encrypted. The company gets its own data in a form it can use.
    head, people = sheets["people"]
    at = head.index("Pay details")
    head[at : at + 1] = NAMES.values()
    for person, cells in zip(mine["people"], people):
        details = read_details(person)
        cells[at : at + 1] = [details.get(k, "") for k in NAMES]
    fields = [c.name for c in Company.__table__.columns if c.name not in ("id", "slug", "domain")]
    sheets["company"] = (["Setting", "Value"], [[f.replace("_", " ").capitalize(), _cell(getattr(company, f), names)] for f in fields])
    return _zip(sheets)
