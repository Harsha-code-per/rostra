"""Adding many people at once from a spreadsheet saved as CSV."""
import asyncio
import csv
import hashlib
import io
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import HTTPException, status
from pydantic import EmailStr, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.clock import today_ist
from app.core.statutory import STATES
from app.core.security import get_password_hash
from app.models.employee import Employee
from app.models.profile import Profile, UserRole
from app.models.reset_token import PasswordResetToken
from app.services.audit_service import record
from app.services.email_service import email_service
from app.services.pay_details import PayDetails, write_details
from app.services.payroll_service import headcount, start_salary

MAX_PEOPLE = 500
# field -> headings we recognise, compared without spaces, case and punctuation
COLUMNS = {
    "first_name": ("firstname", "first"),
    "last_name": ("lastname", "last", "surname"),
    "email": ("email", "workemail", "emailaddress"),
    "employee_id": ("employeeid", "employeecode", "empid", "empcode", "code"),
    "phone": ("phone", "mobile", "phonenumber", "mobilenumber"),
    "department": ("department", "dept"),
    "designation": ("jobtitle", "designation", "title", "role"),
    "joining_date": ("joiningdate", "dateofjoining", "doj", "joined"),
    "wage": ("monthlywage", "wage", "monthlysalary", "monthlygross", "salary"),
    "work_state": ("workstate", "state"),
    "pan": ("pan", "pannumber"),
    "uan": ("uan", "uannumber", "pfuan"),
    "bank_account": ("bankaccount", "accountnumber", "bankaccountnumber", "accountno"),
    "bank_ifsc": ("ifsc", "ifsccode", "bankifsc"),
}
REQUIRED = ("first_name", "last_name", "email", "department", "designation", "joining_date")
LABELS = {
    "first_name": "First name", "last_name": "Last name", "email": "Work email", "employee_id": "Employee ID", "phone": "Phone",
    "department": "Department", "designation": "Job title", "joining_date": "Joining date", "wage": "Monthly wage",
    "work_state": "Work state", "pan": "PAN", "uan": "UAN", "bank_account": "Bank account", "bank_ifsc": "IFSC",
}


class Row(PayDetails):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    employee_id: Optional[str] = Field(default=None, max_length=50)
    phone: Optional[str] = Field(default=None, max_length=50)
    department: str = Field(min_length=1, max_length=100)
    designation: str = Field(min_length=1, max_length=100)
    joining_date: date
    wage: Optional[float] = Field(default=None, gt=0, le=100_000_000)
    work_state: Optional[Literal[tuple(STATES)]] = None


def _refuse(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, message)


def _day(text: str) -> date:
    """2026-04-01, or the Indian order 01/04/2026, 01-04-2026 and 01.04.2026."""
    parts = [int(p) for p in re.split(r"[-/.]", text)]
    if len(parts) != 3 or not re.match(r"\d", text):
        raise ValueError
    y, m, d = parts if parts[0] > 31 else reversed(parts)
    if y < 1950:
        raise ValueError
    return date(y, m, d)


def _read(text: str) -> List[Dict[str, Any]]:
    """The rows as {field: text}, with the line each one came from."""
    text = text.lstrip("\ufeff")
    first_line = text.split("\n", 1)[0]
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=max(",;\t", key=first_line.count))
    try:
        headings = [re.sub(r"[^a-z]", "", h.lower()) for h in next(reader, [])]
        found = {field: next((i for i, h in enumerate(headings) if h in names), None) for field, names in COLUMNS.items()}
        missing = [LABELS[f] for f in REQUIRED if found[f] is None]
        if missing:
            raise _refuse(f"The first line has to name the columns. Missing: {', '.join(missing)}.")
        rows = []
        for cells in reader:
            if any(c.strip() for c in cells):
                rows.append({"line": reader.line_num, **{f: cells[i].strip() if i is not None and i < len(cells) else "" for f, i in found.items()}})
    except csv.Error as e:
        raise _refuse("This is not a readable CSV file. Save the sheet as CSV and try again.") from e
    if not rows:
        raise _refuse("There is nobody in this file.")
    if len(rows) > MAX_PEOPLE:
        raise _refuse(f"This file has {len(rows)} people. Import at most {MAX_PEOPLE} at a time.")
    return rows


def _check(raw: Dict[str, Any]) -> tuple[Optional[Row], List[str]]:
    values, problems = {k: v or None for k, v in raw.items() if k != "line"}, []
    if any("\ufffd" in v for v in raw.values() if isinstance(v, str)):
        problems.append("Some letters cannot be read. Save the sheet as “CSV UTF-8”")
    if values["wage"]:
        values["wage"] = re.sub(r"[₹,\s]|^Rs\.?", "", values["wage"])
    if values["joining_date"]:
        try:
            values["joining_date"] = _day(values["joining_date"])
        except ValueError:
            problems.append("Joining date is not a date. Write it like 2026-04-01 or 01/04/2026")
            values["joining_date"] = today_ist()  # reported once, above
    if values["work_state"]:  # a code or a name
        given = values["work_state"].strip().lower()
        values["work_state"] = next((code for code, name in STATES.items() if given in (code.lower(), name.lower())), given)
    try:
        row = Row(**values)
    except ValidationError as e:
        for field in dict.fromkeys(err["loc"][0] if err["loc"] else None for err in e.errors()):
            problems.append("The account number and its IFSC belong together" if field is None else f"{LABELS[field]} is {'not valid' if values[field] else 'missing'}")
        return None, problems
    return row, problems


async def import_people(db: AsyncSession, actor: Profile, text: str, save: bool) -> Dict[str, Any]:
    """Checks every row, and saves only when asked to and when nothing is wrong. Everyone is saved or nobody."""
    raws = _read(text)
    checked = [(raw, *_check(raw)) for raw in raws]
    rows = [row for _, row, _ in checked if row]
    emails = [r.email.lower() for r in rows]
    taken_emails = set((await db.execute(select(Profile.email).where(Profile.email.in_(emails)))).scalars())
    codes = set((await db.execute(select(Employee.employee_id).where(Employee.company_id == actor.company_id))).scalars())
    given = [r.employee_id for r in rows if r.employee_id]
    last_number = max((int(m[1]) for c in [*codes, *given] if (m := re.search(r"(\d{1,9})$", c))), default=0)

    people = []
    for raw, row, problems in checked:
        if row:
            email = row.email.lower()
            if email in taken_emails:
                problems.append("This email already has an account")
            if emails.count(email) > 1:
                problems.append("This email is in the file more than once")
            if row.employee_id and row.employee_id in codes:
                problems.append("This employee ID is already used")
            if row.employee_id and given.count(row.employee_id) > 1:
                problems.append("This employee ID is in the file more than once")
            if not row.employee_id:
                last_number += 1
                row.employee_id = f"EMP-{last_number:03}"
        people.append(
            {
                "line": raw["line"],
                "name": f"{raw['first_name']} {raw['last_name']}".strip(),
                "email": raw["email"].lower(),
                "employee_id": row.employee_id if row else raw["employee_id"],
                "joining_date": row.joining_date if row else None,
                "wage": row.wage if row else None,
                "problems": problems,
            }
        )

    limit = actor.company.max_employees
    if limit is not None and await headcount(db, actor.company_id) + len(raws) > limit:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, f"Your plan allows up to {limit} employees. Contact Rostra to upgrade.")
    out = {"people": people, "saved": False, "emailed": email_service.configured}
    if not save or any(p["problems"] for p in people):
        return out

    # Nobody knows this password. Each person sets their own through a personal link.
    unknown = await asyncio.to_thread(get_password_hash, secrets.token_urlsafe(32))
    expires = datetime.now(timezone.utc) + timedelta(days=settings.TEMP_PASSWORD_EXPIRE_DAYS)
    added = []
    for row, person in zip(rows, people):
        profile = Profile(company_id=actor.company_id, email=person["email"], password_hash=unknown, role=UserRole.EMPLOYEE, must_reset_password=True)
        db.add(profile)
        added.append((row, person, profile))
    try:
        await db.flush()
        for row, person, profile in added:
            person["employee"] = Employee(
                company_id=actor.company_id, user_id=profile.id, email=person["email"],
                **row.model_dump(exclude={"email", "wage", *PayDetails.model_fields}),
            )
            write_details(person["employee"], PayDetails(**row.model_dump(include=set(PayDetails.model_fields))))
            db.add(person["employee"])
        await db.flush()
        for row, person, profile in added:
            employee, token = person.pop("employee"), secrets.token_urlsafe(32)
            db.add(PasswordResetToken(user_id=profile.id, token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=expires))
            person["link"] = f"{settings.APP_BASE_URL}/reset-password?token={token}"
            record(db, actor, "people", f"added them as employee, joining {row.joining_date:%d %b %Y}", employee)
            if row.wage:
                start_salary(db, actor, employee, row.wage)
        await db.commit()
    except IntegrityError as e:  # someone else added one of them a moment earlier
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone in this file was just added. Check the file again.") from e
    for person in people:
        email_service.send_in_background(
            email_service.send_welcome_link_email, to_email=person["email"], recipient_name=person["name"], company_name=actor.company.name, link=person["link"]
        )
    return {**out, "saved": True}
