from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.employees import find_employee
from app.core.clock import today_ist
from app.core.permissions import get_current_user, may_manage, require_roles, role_value
from app.core.statutory import ESI_WAGE_LIMIT, money
from app.database import get_db
from app.models.employee import Employee
from app.models.payroll import OneOffPayment
from app.models.profile import Profile
from app.schemas.payroll import BankFileOut, OneOffIn, OneOffOut, PayBreakdown, PayrollMonth, PayrollRegisterOut, PayslipOut, WageUpdateRequest
from app.services.audit_service import record_view
from app.services.payroll_service import (
    add_one_off,
    bank_file,
    calculate_pay,
    finalize_payroll,
    get_payslip,
    one_offs_of,
    payroll_register,
    remove_one_off,
    reopen_payroll,
    salary_components,
    set_salary,
    statutory_wages,
)

router = APIRouter(tags=["Payroll"])
STAFF = require_roles(["ADMIN", "HR"])


def _full_month(actor: Profile, emp: Employee, wage: Decimal, tds: Optional[Decimal]) -> dict:
    """A whole month at this wage, under the company's current settings."""
    company, today = actor.company, today_ist()
    low_paid = statutory_wages(wage, salary_components(wage)["hra"]) <= ESI_WAGE_LIMIT
    return calculate_pay(
        wage, today.year, today.month, state=emp.work_state or company.state, tds=tds, pf=company.pf_enabled and emp.pf_member,
        pf_capped=company.pf_capped, esi=company.esi_enabled and low_paid, pt_exempt=emp.pt_exempt,
    )


@router.get("/payroll/me", response_model=PayslipOut)
async def get_my_payroll(
    month: Optional[int] = Query(None, ge=1, le=12),
    year: Optional[int] = Query(None, ge=2000, le=2100),
    current_user: Profile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.employee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee profile not found")
    return await get_payslip(db, current_user.employee, current_user.company, month, year)


@router.get("/payroll/register", response_model=PayrollRegisterOut)
async def get_register(
    year: int = Query(ge=2000, le=2100),
    month: int = Query(ge=1, le=12),
    current_user: Profile = Depends(STAFF),
    db: AsyncSession = Depends(get_db),
):
    await record_view(db, current_user, "opened the payroll register, which shows everyone's pay")
    return await payroll_register(db, current_user.company, year, month)


@router.post("/payroll/runs", response_model=PayrollRegisterOut, status_code=status.HTTP_201_CREATED)
async def close_month(req: PayrollMonth, current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)):
    return await finalize_payroll(db, current_user.company, current_user, req.year, req.month)


@router.delete("/payroll/runs/{year}/{month}", response_model=PayrollRegisterOut)
async def reopen_month(
    year: int, month: int, current_user: Profile = Depends(require_roles(["ADMIN"])), db: AsyncSession = Depends(get_db)
):
    return await reopen_payroll(db, current_user.company, current_user, year, month)


@router.get("/payroll/runs/{year}/{month}/bank-file", response_model=BankFileOut)
async def get_bank_file(year: int, month: int, current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)):
    if not 1 <= month <= 12:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no such month")
    return await bank_file(db, current_user, year, month)


@router.get("/payroll/one-offs", response_model=List[OneOffOut])
async def list_one_offs(
    year: int = Query(ge=2000, le=2100), month: int = Query(ge=1, le=12), current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)
):
    return await one_offs_of(db, current_user.company_id, year, month)


@router.post("/payroll/one-offs", response_model=List[OneOffOut], status_code=status.HTTP_201_CREATED)
async def create_one_off(req: OneOffIn, current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)):
    emp = await find_employee(db, current_user.company_id, req.employee_id)
    if not may_manage(current_user, emp.profile):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an admin can change this person's pay")
    if not money(req.amount):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter an amount")
    await add_one_off(db, current_user, emp, req.year, req.month, req.label.strip(), req.amount)
    return await one_offs_of(db, current_user.company_id, req.year, req.month)


@router.delete("/payroll/one-offs/{one_off_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_one_off(one_off_id: str, current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)):
    stmt = select(OneOffPayment).where(OneOffPayment.id == one_off_id, OneOffPayment.company_id == current_user.company_id)
    one_off = (await db.execute(stmt.options(selectinload(OneOffPayment.employee).selectinload(Employee.profile)))).scalar_one_or_none()
    if not one_off:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This one-off amount no longer exists")
    if not may_manage(current_user, one_off.employee.profile):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an admin can change this person's pay")
    await remove_one_off(db, current_user, one_off)


@router.get("/admin/payroll/{id_or_emp_id}", response_model=PayslipOut)
@router.get("/payroll/{id_or_emp_id}", response_model=PayslipOut)
async def get_employee_payroll(
    id_or_emp_id: str,
    month: Optional[int] = Query(None, ge=1, le=12),
    year: Optional[int] = Query(None, ge=2000, le=2100),
    current_user: Profile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)
    is_own = current_user.employee and current_user.employee.id == emp.id
    if role_value(current_user.role) not in ("ADMIN", "HR") and not is_own:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: You do not have permission to view this employee's payroll details",
        )
    await record_view(db, current_user, "looked at the payslip", emp)
    return await get_payslip(db, emp, current_user.company, month, year)


@router.put("/admin/payroll/{id_or_emp_id}/salary", response_model=PayBreakdown)
@router.put("/payroll/{id_or_emp_id}/salary", response_model=PayBreakdown)
async def update_salary(
    id_or_emp_id: str, req: WageUpdateRequest, current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)
):
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)
    if not may_manage(current_user, emp.profile):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only an admin can change this person's pay")
    salary = await set_salary(db, current_user, emp, req.wage, req.tds, req.effective_from)
    await db.commit()
    return _full_month(current_user, emp, salary.wage, salary.tds)


@router.post("/admin/payroll/{id_or_emp_id}/calculate", response_model=PayBreakdown)
@router.post("/payroll/{id_or_emp_id}/calculate", response_model=PayBreakdown)
async def preview_salary(
    id_or_emp_id: str, req: WageUpdateRequest, current_user: Profile = Depends(STAFF), db: AsyncSession = Depends(get_db)
):
    emp = await find_employee(db, current_user.company_id, id_or_emp_id)
    return _full_month(current_user, emp, money(req.wage), None if req.tds is None else money(req.tds))
