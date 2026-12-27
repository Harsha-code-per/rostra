from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.core.statutory import STATES
from app.core.clock import today_ist
from app.core.permissions import MANAGED_ROLES, get_current_user, may_manage, require_roles, role_value
from app.models.profile import Profile
from app.models.employee import Employee, EmployeeStatus
from app.services.audit_service import record, record_view
from app.services.calendar_service import assert_months_open
from app.services.import_service import import_people
from app.models.notification import Notification
from app.services.pay_details import NAMES, PayDetails, masked, read_details, write_details
from app.services.leave_service import sync_leave_status
from app.services.payroll_service import headcount, set_salary
from app.services.sign_in_service import turn_off
from app.schemas.employee import EmployeeOut, EmployeeUpdate, ImportOut, ImportRequest, MaskedPayDetails

router = APIRouter(prefix="/employees", tags=["Employees"])

SELF_EDITABLE = {"phone", "address", "avatar_url", "emergency_contact"}
FIELD_NAMES = {"avatar_url": "photo", "pf_member": "provident fund membership", "pt_exempt": "professional tax exemption", "designation": "job title"}


async def find_employee(db: AsyncSession, company_id: str, ref: str) -> Employee:
    """By code (EMP-001) or id, only inside the caller's company."""
    stmt = (
        select(Employee)
        .where(Employee.company_id == company_id, or_(Employee.id == ref, Employee.employee_id == ref))
        .options(selectinload(Employee.salary_structure), selectinload(Employee.profile))
    )
    emp = (await db.execute(stmt)).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Employee {ref} not found in this company")
    return emp


def employee_to_out(emp: Employee, include_private: bool = True) -> EmployeeOut:
    """Colleagues get the directory entry; pay, phone, address and emergency contact are for the person and HR."""
    wage_val = (emp.salary_structure.wage if emp.salary_structure else 0.0) if include_private else 0.0
    return EmployeeOut(
        id=emp.id,
        user_id=emp.user_id,
        employee_id=emp.employee_id,
        first_name=emp.first_name,
        last_name=emp.last_name,
        email=emp.email,
        phone=emp.phone if include_private else None,
        department=emp.department,
        designation=emp.designation,
        manager_id=emp.manager_id,
        joining_date=emp.joining_date,
        status=emp.status.value if hasattr(emp.status, "value") else str(emp.status),
        avatar_url=emp.avatar_url,
        address=emp.address if include_private else None,
        emergency_contact=(emp.emergency_contact or {}) if include_private else {},
        wage=wage_val,
        tds=emp.salary_structure.tds if emp.salary_structure and include_private else None,
        work_state=emp.work_state if include_private else None,
        last_working_day=emp.last_working_day if include_private else None,
        pf_member=emp.pf_member if include_private else None,
        pt_exempt=emp.pt_exempt if include_private else None,
        created_at=emp.created_at,
        updated_at=emp.updated_at,
    )


@router.get("/me", response_model=EmployeeOut)
async def get_my_employee_profile(
    current_user: Profile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.employee:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee profile not found for this user account",
        )

    await sync_leave_status(db, current_user.company_id)
    emp = await find_employee(db, current_user.company_id, current_user.employee.id)
    return employee_to_out(emp, include_private=True)


@router.get("", response_model=List[EmployeeOut])
async def list_employees(
    department: Optional[str] = Query(None, description="Filter by department"),
    status: Optional[EmployeeStatus] = Query(None, description="Filter by status"),
    search: Optional[str] = Query(None, max_length=100, description="Search by name, email, or employee ID"),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: Profile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await sync_leave_status(db, current_user.company_id)
    stmt = (
        select(Employee)
        .where(Employee.company_id == current_user.company_id)
        .options(selectinload(Employee.salary_structure))
        .order_by(Employee.employee_id.asc())
    )

    if department and department.lower() != "all":
        stmt = stmt.where(Employee.department == department)

    if status:
        stmt = stmt.where(Employee.status == status)

    if search:
        s = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Employee.first_name.ilike(s),
                Employee.last_name.ilike(s),
                Employee.email.ilike(s),
                Employee.employee_id.ilike(s),
            )
        )

    result = await db.execute(stmt.limit(limit).offset(offset))
    employees = result.scalars().all()
    user_role = str(current_user.role.value if hasattr(current_user.role, "value") else current_user.role)
    is_admin_or_hr = user_role in ["ADMIN", "HR"]
    if is_admin_or_hr:
        await record_view(db, current_user, "opened the staff list, which shows everyone's contact details and pay")

    return [
        employee_to_out(
            e,
            include_private=(is_admin_or_hr or (current_user.employee and current_user.employee.id == e.id)),
        )
        for e in employees
    ]


@router.post("/import", response_model=ImportOut)
async def import_from_spreadsheet(req: ImportRequest, current_user: Profile = Depends(require_roles(["ADMIN", "HR"])), db: AsyncSession = Depends(get_db)):
    """Without `save` it only checks the file. With `save` it adds everyone, or nobody when something is wrong."""
    return await import_people(db, current_user, req.csv, req.save)


@router.get("/{id_or_emp_id}", response_model=EmployeeOut)
async def get_employee(
    id_or_emp_id: str,
    current_user: Profile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)

    user_role = str(current_user.role.value if hasattr(current_user.role, "value") else current_user.role)
    is_admin_or_hr = user_role in ["ADMIN", "HR"]
    can_see_private = is_admin_or_hr or (
        current_user.employee and (current_user.employee.id == emp.id or current_user.employee.employee_id == emp.employee_id)
    )

    if can_see_private:
        await record_view(db, current_user, "opened the full profile", emp)
    return employee_to_out(emp, include_private=can_see_private)


@router.put("/{id_or_emp_id}", response_model=EmployeeOut)
async def update_employee(
    id_or_emp_id: str,
    updates: EmployeeUpdate,
    current_user: Profile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)

    user_role = str(current_user.role.value if hasattr(current_user.role, "value") else current_user.role)
    is_admin_or_hr = user_role in ["ADMIN", "HR"]
    is_own_profile = current_user.employee and current_user.employee.id == emp.id

    if not is_admin_or_hr and not is_own_profile:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to modify this employee's profile",
        )

    changes = updates.model_dump(exclude_unset=True)
    if not is_admin_or_hr:
        changes = {k: v for k, v in changes.items() if k in SELF_EDITABLE}
    changes = {k: v for k, v in changes.items() if v is not None or k in ("last_working_day", "work_state")}
    if changes.get("work_state") and changes["work_state"] not in STATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a state from the list")
    wage, tds = changes.pop("wage", None), changes.pop("tds", None)
    changes = {k: v for k, v in changes.items() if v != getattr(emp, k)}
    if emp.salary_structure:  # forms send the whole record back; an unchanged figure is not a change
        wage = None if wage == float(emp.salary_structure.wage) else wage
        tds = None if tds is None or tds == emp.salary_structure.tds else tds

    # Pay, deductions and access follow the same rule as creating the account.
    ends_or_restores = "status" in changes and EmployeeStatus.TERMINATED in (changes["status"], emp.status)
    if ends_or_restores and role_value(emp.profile.role) not in MANAGED_ROLES[user_role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{user_role} accounts cannot end or restore this person's access")
    if (wage is not None or tds is not None or changes.keys() & {"pf_member", "pt_exempt", "work_state", "joining_date"}) and not may_manage(current_user, emp.profile):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an admin can change this person's pay")

    today = today_ist()
    if changes.get("status") == EmployeeStatus.ON_LEAVE or (emp.status == EmployeeStatus.ON_LEAVE and changes.get("status") == EmployeeStatus.ACTIVE):
        del changes["status"]  # follows from approved leave, see sync_leave_status
    if changes.get("status") == EmployeeStatus.TERMINATED:
        changes.setdefault("last_working_day", today)
    elif ends_or_restores:
        company = current_user.company
        if company.max_employees is not None and await headcount(db, company.id) >= company.max_employees:
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, f"Your plan allows up to {company.max_employees} employees. Contact Rostra to upgrade.")
        changes["last_working_day"] = None
    elif "last_working_day" in changes and emp.status != EmployeeStatus.TERMINATED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "End their employment to set a last working day")
    joining = changes.get("joining_date", emp.joining_date)
    leaving = changes.get("last_working_day", emp.last_working_day)
    if leaving and not joining <= leaving <= today:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The last working day must be between their joining date and today")
    for field in ("joining_date", "last_working_day"):
        if field in changes:
            moved = [d for d in (getattr(emp, field), changes[field]) if d]
            await assert_months_open(db, emp.company_id, min(moved), max(moved))

    for field, value in changes.items():
        setattr(emp, field, value)
    if changes:
        words = ", ".join(FIELD_NAMES.get(k, k.replace("_", " ")) for k in changes)
        record(db, current_user, "people", f"changed {words}", emp)
    if wage is not None or tds is not None:
        await set_salary(db, current_user, emp, wage, tds if tds is not None or not emp.salary_structure else emp.salary_structure.tds)
    await db.commit()

    await db.refresh(emp)
    await db.refresh(emp, ["salary_structure"])
    return employee_to_out(emp)


@router.get("/{id_or_emp_id}/pay-details", response_model=MaskedPayDetails)
async def get_pay_details(id_or_emp_id: str, current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)
    if emp.user_id != current_user.id and role_value(current_user.role) not in ("ADMIN", "HR"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot see this person's bank and tax details")
    return masked(read_details(emp))


@router.put("/{id_or_emp_id}/pay-details", response_model=MaskedPayDetails)
async def update_pay_details(
    id_or_emp_id: str, req: PayDetails, current_user: Profile = Depends(require_roles(["ADMIN", "HR"])), db: AsyncSession = Depends(get_db)
):
    """Only HR changes these, and the person is always told: a changed bank account is how salaries get stolen."""
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)
    if not may_manage(current_user, emp.profile):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an admin can change this person's bank and tax details")
    changed = write_details(emp, req)
    if changed:
        words = ", ".join(NAMES[k] for k in changed)
        if changed.get("bank_account"):
            words += f" (now ending {changed['bank_account'][-4:]})"
        record(db, current_user, "people", f"changed {words}", emp)
        db.add(Notification(company_id=emp.company_id, user_id=emp.user_id, type="PAY_DETAILS", title="Your bank or tax details changed", message=f"Changed: {words}. If you did not ask for this, tell HR now."))
        await db.commit()
    return masked(read_details(emp))


@router.delete("/{id_or_emp_id}/two-step", status_code=status.HTTP_204_NO_CONTENT)
async def reset_two_step(id_or_emp_id: str, current_user: Profile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """For someone who lost both their phone and their recovery codes. Their password is still needed to sign in."""
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)
    if role_value(emp.profile.role) not in MANAGED_ROLES.get(role_value(current_user.role), set()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot reset two-step sign-in for this person")
    if emp.profile.totp_enabled:
        turn_off(emp.profile)
        record(db, current_user, "people", "turned off two-step sign-in", emp)
        await db.commit()
