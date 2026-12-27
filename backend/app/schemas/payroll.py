from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class PayLine(BaseModel):
    key: str
    label: str
    amount: float
    why: str


class PayBreakdown(BaseModel):
    wage: float
    earnings: List[PayLine]
    deductions: List[PayLine]
    employer: List[PayLine]
    gross_salary: float
    total_deductions: float
    net_salary: float


class DaysSummary(BaseModel):
    days_in_month: int
    employed_days: int
    working_days: int
    present_days: float
    paid_leave_days: float
    loss_of_pay_days: float
    unrecorded_days: int
    open_days: int = 0
    paid_days: float


class PayslipOut(PayBreakdown):
    employee_id: str
    employee_name: str
    department: str
    designation: str
    joining_date: date
    company_name: str
    company_address: Optional[str] = None
    month: int
    year: int
    status: Literal["ESTIMATE", "FINAL"]
    finalized_at: Optional[datetime] = None
    attendance_summary: DaysSummary


class PayrollCheck(BaseModel):
    text: str
    blocking: bool = False
    employee_id: Optional[str] = None
    employee_name: Optional[str] = None


class PayrollRegisterOut(BaseModel):
    year: int
    month: int
    status: Literal["OPEN", "FINAL"]
    finalized_by: Optional[str] = None
    finalized_at: Optional[datetime] = None
    payslips: List[PayslipOut]
    checks: List[PayrollCheck]


class PayrollMonth(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


class OneOffIn(PayrollMonth):
    employee_id: str = Field(max_length=50)
    label: str = Field(min_length=2, max_length=100)
    amount: float = Field(ge=-100_000_000, le=100_000_000)  # below zero is taken off the pay


class OneOffOut(BaseModel):
    id: str
    employee_id: str
    employee_name: str
    label: str
    amount: float


class BankPayment(BaseModel):
    employee_id: str
    name: str
    bank_account: str
    bank_ifsc: str
    amount: float


class BankFileOut(BaseModel):
    payments: List[BankPayment]
    missing: List[str]  # people who are owed money but have no account saved


class WageUpdateRequest(BaseModel):
    wage: float = Field(gt=0, le=100_000_000)
    tds: Optional[float] = Field(default=None, ge=0, le=100_000_000)  # empty: Rostra works it out
    effective_from: Optional[date] = None
