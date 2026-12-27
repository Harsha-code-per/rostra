from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, NamedTuple, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import as_utc, month_bounds, next_month, today_ist
from app.core.statutory import (
    ESI_EMPLOYEE_RATE,
    ESI_EMPLOYER_RATE,
    ESI_WAGE_LIMIT,
    INCOME_TAX_CHECKED_UNTIL,
    INCOME_TAX_FROM,
    PF_ADMIN_AND_EDLI_RATE,
    STANDARD_DEDUCTION,
    STATES,
    esi_contribution,
    half_year_start,
    income_tax,
    is_half_yearly,
    knows_professional_tax,
    money,
    pf_ceiling,
    pf_contribution,
    professional_tax,
    tax_year_start,
)
from app.models.attendance import Attendance, AttendanceStatus
from app.models.company import Company
from app.models.employee import Employee, EmployeeStatus
from app.models.leave import LeaveRequest, LeaveStatus, LeaveType
from app.models.notification import Notification
from app.models.payroll import OneOffPayment, PayrollRun, Payslip, SalaryRevision, SalaryStructure
from app.models.profile import Profile
from app.schemas.payroll import PayslipOut
from app.services.audit_service import actor_name, record
from app.services.calendar_service import WorkCalendar, assert_months_open, load_calendar
from app.services.pay_details import read_details

ZERO = Decimal(0)
TAX_FREE_ANNUAL_WAGE = Decimal(1_275_000)  # new regime: rebate limit 12,00,000 + standard deduction 75,000


def inr(amount) -> str:
    """Rupees with Indian digit grouping: 1,25,000 or 1,25,000.50."""
    whole, paise = f"{money(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail]) + ("" if paise == "00" else f".{paise}")


def _days(n: Decimal) -> str:
    text = f"{n.normalize():f}"
    return f"{text} day" if n == 1 else f"{text} days"


def salary_components(wage) -> Dict[str, Decimal]:
    """Splits a full month's gross. Basic is half of it and HRA half of basic; the parts always add up to the wage."""
    wage = money(wage)
    basic = money(wage * Decimal("0.5"))
    hra = money(basic * Decimal("0.5"))
    bonus = lta = money(basic * Decimal("0.0833"))
    standard = min(Decimal("4167.00"), wage - (basic + hra + bonus + lta))
    return {
        "basic": basic,
        "hra": hra,
        "standard_allowance": standard,
        "performance_bonus": bonus,
        "lta": lta,
        "fixed_allowance": wage - (basic + hra + standard + bonus + lta),
    }


EARNINGS = {
    "basic": ("Basic", "50% of the monthly wage"),
    "hra": ("House rent allowance", "50% of basic"),
    "standard_allowance": ("Standard allowance", "A fixed ₹4,167 a month"),
    "performance_bonus": ("Performance bonus", "8.33% of basic"),
    "lta": ("Leave travel allowance", "8.33% of basic"),
    "fixed_allowance": ("Fixed allowance", "What is left of the monthly wage"),
}


def statutory_wages(gross: Decimal, hra: Decimal) -> Decimal:
    # Wages under the labour codes leave out HRA. It is a quarter of pay here, so the 50% add-back never applies.
    return gross - hra


class TaxYear(NamedTuple):
    """What the rest of a tax year (April to March) adds to one month's income tax."""

    other_income: Decimal  # paid or expected in its other months
    deducted: Decimal  # on payslips already issued
    months: int  # this month and every other one without an issued payslip


def calculate_pay(
    wage,
    year: int,
    month: int,
    *,
    state: Optional[str] = None,
    paid_days: Optional[Decimal] = None,
    tds: Optional[Decimal] = None,
    tax_year: Optional[TaxYear] = None,
    one_offs: tuple = (),
    pf: bool = True,
    pf_capped: bool = True,
    esi: bool = False,
    pt_exempt: bool = False,
    half_year_income: Optional[Decimal] = None,
    last_month: bool = False,
) -> Dict[str, Any]:
    """One month's pay with the reason for every line. `paid_days` defaults to the whole month.

    Income tax is worked out unless `tds` is given; without `tax_year` every other month is taken to be like this one."""
    month_days = monthrange(year, month)[1]
    paid = Decimal(month_days) if paid_days is None else Decimal(paid_days)
    share = paid / month_days
    part = "" if paid == month_days else f", for {_days(paid)} of {month_days}"

    full = salary_components(wage)
    earned = {k: money(v * share) for k, v in full.items()}
    reasons = {k: why for k, (_, why) in EARNINGS.items()}
    if not full["fixed_allowance"]:  # low wages are used up before the standard allowance is full
        reasons["standard_allowance"] = "What is left of the monthly wage"
    earnings = [
        {"key": k, "label": label, "amount": earned[k], "why": f"{reasons[k]}{part}."}
        for k, (label, _) in EARNINGS.items()
        if full[k] or k == "basic"
    ]
    gross = sum(earned.values(), ZERO)
    wages = statutory_wages(gross, earned["hra"])

    # One-off amounts count for income and professional tax, but not for PF and ESI, which follow regular wages.
    extra = [{"key": f"one_off_{o.id}", "label": o.label, "amount": o.amount, "why": "A one-off payment for this month."} for o in one_offs if o.amount > 0]
    earnings += extra
    gross += sum((e["amount"] for e in extra), ZERO)

    deductions: List[Dict[str, Any]] = []
    employer: List[Dict[str, Any]] = []
    if pf and wages:
        amount, ceiling = pf_contribution(wages, year, month, pf_capped), pf_ceiling(year, month)
        limited = pf_capped and wages > ceiling
        base = f"{inr(ceiling)}, the legal ceiling" if limited else f"{inr(wages)}, your pay without HRA"
        deductions.append({"key": "pf", "label": "Provident fund", "amount": amount, "why": f"12% of {base}. It goes into your own PF account."})
        employer.append({"key": "pf", "label": "Provident fund", "amount": amount, "why": "The company matches your 12%."})
        charge = money(min(wages, ceiling) * PF_ADMIN_AND_EDLI_RATE)
        employer.append({"key": "pf_charges", "label": "PF insurance and admin", "amount": charge, "why": "0.5% life insurance (EDLI) and 0.5% admin charge."})
    if esi and wages:
        deductions.append({"key": "esi", "label": "Employees' State Insurance", "amount": esi_contribution(wages, ESI_EMPLOYEE_RATE), "why": f"0.75% of {inr(wages)}, for medical cover."})
        employer.append({"key": "esi", "label": "Employees' State Insurance", "amount": esi_contribution(wages, ESI_EMPLOYER_RATE), "why": f"3.25% of {inr(wages)}."})
    income = gross if half_year_income is None else half_year_income
    pt = ZERO if pt_exempt else professional_tax(state, year, month, gross, income, last_month)
    if pt:
        basis = f"half-year pay of {inr(income)}" if is_half_yearly(state) else f"monthly pay of {inr(gross)}"
        deductions.append({"key": "professional_tax", "label": "Professional tax", "amount": pt, "why": f"{STATES[state]} charges this on {basis}."})
    why = "The monthly amount HR set for you."
    if tds is None:
        rest, start = tax_year or TaxYear(gross * 11, ZERO, 12), tax_year_start(year, month)
        annual = rest.other_income + gross
        yearly = income_tax(max(ZERO, annual - STANDARD_DEDUCTION)) if start >= INCOME_TAX_FROM else ZERO
        tds = max(ZERO, (yearly - rest.deducted) / rest.months).quantize(Decimal(1), ROUND_HALF_UP)
        why = (
            f"Your pay from April {start.year} to March {start.year + 1} comes to about {inr(annual)}. Less the {inr(STANDARD_DEDUCTION)} "
            f"standard deduction, the tax on it is {inr(yearly)}, spread over the months. New tax regime."
        )
    tds = min(money(tds), max(ZERO, gross - sum((d["amount"] for d in deductions), ZERO)))
    if tds:
        deductions.append({"key": "tds", "label": "Income tax (TDS)", "amount": tds, "why": why})
    deductions += [{"key": f"one_off_{o.id}", "label": o.label, "amount": -o.amount, "why": "A one-off deduction for this month."} for o in one_offs if o.amount < 0]

    total = sum((d["amount"] for d in deductions), ZERO)
    return {
        "wage": money(wage),
        "earnings": earnings,
        "deductions": deductions,
        "employer": employer,
        "gross_salary": gross,
        "total_deductions": total,
        "net_salary": gross - total,
    }


def count_days(
    calendar: WorkCalendar,
    start: date,
    end: date,
    attendance: Dict[date, Attendance],
    leaves: List[tuple[date, date, bool, bool]],
    today: date,
) -> Dict[str, Any]:
    """Decides each working day once: worked, paid leave, or loss of pay. Weekly offs and holidays are paid.

    `leaves` holds approved leave as (first day, last day, paid, half day)."""
    present = paid_leave = lost = ZERO
    unrecorded, open_days = [], []
    half = Decimal("0.5")
    working = calendar.working_days(start, end)
    for day in working:
        rec = attendance.get(day)
        on_leave, half_leave = next(((is_paid, is_half) for s, e, is_paid, is_half in leaves if s <= day <= e), (None, False))
        if rec and rec.check_in and not rec.check_out and day < today:
            open_days.append(day)
        if half_leave:  # each half is decided on its own, however long they worked
            paid_leave += half * on_leave
            lost += half * (not on_leave)
            if rec and rec.status in (AttendanceStatus.PRESENT, AttendanceStatus.HALF_DAY):
                present += half
            elif rec and rec.status == AttendanceStatus.ON_LEAVE:
                paid_leave += half
            elif rec or day < today:
                lost += half
                if not rec:
                    unrecorded.append(day)
        elif rec and rec.status == AttendanceStatus.PRESENT:
            present += 1
        elif rec and rec.status == AttendanceStatus.HALF_DAY:
            present += half
            if on_leave:
                paid_leave += half
            else:
                lost += half
        elif on_leave is not None:
            paid_leave += on_leave
            lost += not on_leave
        elif rec and rec.status == AttendanceStatus.ON_LEAVE:
            paid_leave += 1
        elif rec:
            lost += 1
        elif day < today:  # today and later are not over yet, so they are not held against anyone
            unrecorded.append(day)
            lost += 1
    employed = (end - start).days + 1
    # Someone who worked no day at all does not earn the weekends in between.
    paid = ZERO if working and lost == len(working) else Decimal(employed) - lost
    return {
        "employed_days": employed,
        "working_days": len(working),
        "present_days": present,
        "paid_leave_days": paid_leave,
        "loss_of_pay_days": lost,
        "unrecorded_days": len(unrecorded),
        "open_days": len(open_days),
        "paid_days": paid,
    }


def _effective(revisions: List[SalaryRevision], day: date) -> Optional[SalaryRevision]:
    """The salary on a day. The first one ever set also covers the time before it."""
    return next((r for r in reversed(revisions) if r.effective_from <= day), revisions[0] if revisions else None)


def _group(rows) -> Dict[str, list]:
    out: Dict[str, list] = {}
    for r in rows:
        out.setdefault(r.employee_id, []).append(r)
    return out


async def get_run(db: AsyncSession, company_id: str, year: int, month: int) -> Optional[PayrollRun]:
    stmt = select(PayrollRun).where(PayrollRun.company_id == company_id, PayrollRun.year == year, PayrollRun.month == month)
    return (await db.execute(stmt)).scalar_one_or_none()


async def build_payslips(
    db: AsyncSession, company: Company, year: int, month: int, employee: Optional[Employee] = None
) -> List[Dict[str, Any]]:
    """Works out the month for everyone employed in it (or one person) from attendance, leave and wage history."""
    first, last = month_bounds(year, month)
    today = today_ist()

    def mine(column):
        return [column == employee.id] if employee else []

    stmt = select(Employee).where(
        Employee.company_id == company.id,
        Employee.joining_date <= last,
        or_(Employee.last_working_day.is_(None), Employee.last_working_day >= first),
        *mine(Employee.id),
    )
    people = (await db.execute(stmt.order_by(Employee.employee_id))).scalars().all()
    calendar = await load_calendar(db, company.id)
    revisions = _group(
        (
            await db.execute(
                select(SalaryRevision)
                .where(SalaryRevision.company_id == company.id, *mine(SalaryRevision.employee_id))
                .order_by(SalaryRevision.effective_from)
            )
        ).scalars()
    )
    attendance = _group(
        (
            await db.execute(
                select(Attendance).where(
                    Attendance.company_id == company.id, Attendance.work_date.between(first, last), *mine(Attendance.employee_id)
                )
            )
        ).scalars()
    )
    leaves = _group(
        (
            await db.execute(
                select(LeaveRequest.employee_id, LeaveRequest.start_date, LeaveRequest.end_date, LeaveType.is_paid, LeaveRequest.half_day)
                .join(LeaveType)
                .where(
                    LeaveRequest.company_id == company.id,
                    LeaveRequest.status == LeaveStatus.APPROVED,
                    LeaveRequest.start_date <= last,
                    LeaveRequest.end_date >= first,
                    *mine(LeaveRequest.employee_id),
                )
            )
        ).all()
    )
    half_year = half_year_start(year, month)
    tax_year = [tax_year_start(year, month)]
    while len(tax_year) < 12:
        tax_year.append(next_month(tax_year[-1]))
    period = PayrollRun.year * 100 + PayrollRun.month
    rows = await db.execute(
        select(Payslip.employee_id, period, Payslip.gross, Payslip.tds)
        .join(PayrollRun)
        .where(Payslip.company_id == company.id, period.between(*(d.year * 100 + d.month for d in (tax_year[0], tax_year[-1]))), *mine(Payslip.employee_id))
    )
    issued = {(emp_id, ym): (gross, tds) for emp_id, ym, gross, tds in rows.all()}
    one_offs = _group(
        (
            await db.execute(
                select(OneOffPayment)
                .where(OneOffPayment.company_id == company.id, OneOffPayment.year == year, OneOffPayment.month == month, *mine(OneOffPayment.employee_id))
                .order_by(OneOffPayment.created_at)
            )
        ).scalars()
    )

    slips = []
    for emp in people:
        start, end = max(first, emp.joining_date), min(last, emp.last_working_day or last)
        counts = count_days(
            calendar,
            start,
            end,
            {a.work_date: a for a in attendance.get(emp.id, [])},
            [(lv.start_date, lv.end_date, lv.is_paid, lv.half_day) for lv in leaves.get(emp.id, [])],
            today,
        )
        history = revisions.get(emp.id, [])
        current = _effective(history, last)
        wage = current.wage if current else ZERO

        # ESI is decided when a contribution period (or the job) starts and then holds until the period ends.
        entry = _effective(history, max(half_year, emp.joining_date))
        entry_wage = entry.wage if entry else ZERO
        covered = company.esi_enabled and statutory_wages(entry_wage, salary_components(entry_wage)["hra"]) <= ESI_WAGE_LIMIT

        state = emp.work_state or company.state
        extras = one_offs.get(emp.id, [])
        income = None
        if is_half_yearly(state):
            income = money(wage * counts["paid_days"] / last.day) + sum((o.amount for o in extras if o.amount > 0), ZERO)
            cursor = max(half_year, emp.joining_date.replace(day=1))
            while cursor < first:
                rev = _effective(history, cursor)
                income += issued.get((emp.id, cursor.year * 100 + cursor.month), (rev.wage if rev else ZERO, ZERO))[0]
                cursor = next_month(cursor)

        # Months without an issued payslip are taken at full pay and as having carried their share of the tax.
        other_income = deducted = ZERO
        months = 1
        for m in tax_year:
            _, m_end = month_bounds(m.year, m.month)
            employed = (min(m_end, emp.last_working_day or m_end) - max(m, emp.joining_date)).days + 1
            if m != first and (slip := issued.get((emp.id, m.year * 100 + m.month))):
                other_income, deducted = other_income + slip[0], deducted + slip[1]
            elif m != first and employed > 0:
                rev = _effective(history, m_end)
                other_income += money((rev.wage if rev else ZERO) * employed / m_end.day)
                months += 1

        details = read_details(emp)
        slips.append(
            {
                "state": state,
                "has_pan": "pan" in details,
                "has_bank": "bank_account" in details,
                "tax_set_by_hr": current is not None and current.tds is not None,
                "employee_id": emp.employee_id,
                "employee_uuid": emp.id,
                "employee_name": f"{emp.first_name} {emp.last_name}".strip(),
                "department": emp.department,
                "designation": emp.designation,
                "joining_date": emp.joining_date,
                "company_name": company.name,
                "company_address": company.registered_address,
                "month": month,
                "year": year,
                "status": "ESTIMATE",
                **calculate_pay(
                    wage,
                    year,
                    month,
                    state=state,
                    paid_days=counts["paid_days"],
                    tds=current.tds if current else None,
                    tax_year=TaxYear(other_income, deducted, months),
                    one_offs=extras,
                    pf=company.pf_enabled and emp.pf_member,
                    pf_capped=company.pf_capped,
                    esi=covered,
                    pt_exempt=emp.pt_exempt,
                    half_year_income=income,
                    last_month=emp.last_working_day is not None and emp.last_working_day <= last,
                ),
                "attendance_summary": {"days_in_month": last.day, **counts},
            }
        )
    return slips


async def get_payslip(db: AsyncSession, employee: Employee, company: Company, month: Optional[int], year: Optional[int]) -> Dict[str, Any]:
    today = today_ist()
    year, month = year or today.year, month or today.month
    run = await get_run(db, company.id, year, month)
    if run:
        stmt = select(Payslip.data).where(Payslip.run_id == run.id, Payslip.employee_id == employee.id)
        data = (await db.execute(stmt)).scalar_one_or_none()
        if data:
            return data
    slips = [] if run else await build_payslips(db, company, year, month, employee)
    if not slips:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"There is no payslip for {date(year, month, 1):%B %Y}.")
    return slips[0]


async def payroll_register(db: AsyncSession, company: Company, year: int, month: int) -> Dict[str, Any]:
    run = await get_run(db, company.id, year, month)
    if run:
        stmt = select(Payslip.data).where(Payslip.run_id == run.id)
        slips = sorted((await db.execute(stmt)).scalars().all(), key=lambda s: s["employee_id"])
        return {"year": year, "month": month, "status": "FINAL", "finalized_by": run.finalized_by, "finalized_at": as_utc(run.finalized_at), "payslips": slips, "checks": []}
    slips = await build_payslips(db, company, year, month)
    return {"year": year, "month": month, "status": "OPEN", "payslips": slips, "checks": await _checks(db, company, year, month, slips)}


async def _checks(db: AsyncSession, company: Company, year: int, month: int, slips: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What a careful payroll person would ask before closing the month."""
    out: List[Dict[str, Any]] = []

    def add(text: str, slip: Optional[Dict[str, Any]] = None, blocking: bool = False):
        out.append({"text": text, "blocking": blocking, "employee_id": slip["employee_id"] if slip else None, "employee_name": slip["employee_name"] if slip else None})

    if not company.state:
        add("Choose your state in Settings. It decides professional tax.", blocking=True)
    for state in sorted({s["state"] for s in slips if s["state"] and not knows_professional_tax(s["state"])}):
        add(f"Rostra does not work out professional tax for {STATES[state]} yet, so none is deducted. Ask your accountant what applies.")
    if date(year, month, 1) > INCOME_TAX_CHECKED_UNTIL:
        add(f"Income tax still uses the rates of {INCOME_TAX_CHECKED_UNTIL.year - 1}-{INCOME_TAX_CHECKED_UNTIL.year % 100}. Ask your accountant whether they have changed.")
    no_bank = [s["employee_name"] for s in slips if s["wage"] and not s["has_bank"]]
    if no_bank and any(s["has_bank"] for s in slips):  # nobody has one: the company pays without the bank file
        add(f"No bank account saved, so not in the bank payments: {', '.join(no_bank)}.")

    first, last = month_bounds(year, month)
    previous = date(year - (month == 1), (month - 2) % 12 + 1, 1)
    before_run = await get_run(db, company.id, previous.year, previous.month)
    before = {}
    if before_run:
        before = dict((await db.execute(select(Payslip.employee_id, Payslip.net).where(Payslip.run_id == before_run.id))).all())
    waiting = (
        await db.execute(
            select(LeaveRequest.employee_id).where(
                LeaveRequest.company_id == company.id,
                LeaveRequest.status == LeaveStatus.PENDING,
                LeaveRequest.start_date <= last,
                LeaveRequest.end_date >= first,
            )
        )
    ).scalars().all()

    for s in slips:
        a = s["attendance_summary"]
        if not s["wage"]:
            add("has no salary set and will be paid nothing", s)
            continue
        if a["unrecorded_days"]:
            n = a["unrecorded_days"]
            add(f"has {n} working day{'s' if n != 1 else ''} with no attendance or leave. Counted as unpaid", s)
        if a["open_days"]:
            n = a["open_days"]
            add(f"did not check out on {n} day{'s' if n != 1 else ''}. Counted as full days", s)
        if s["employee_uuid"] in waiting:
            add("has a leave request for this month that nobody has decided", s)
        taxed = any(d["key"] == "tds" for d in s["deductions"])
        if s["tax_set_by_hr"] and not taxed and s["wage"] * 12 > TAX_FREE_ANNUAL_WAGE:
            add(f"earns {inr(s['wage'] * 12)} a year but their income tax (TDS) is set to nothing", s)
        if taxed and not s["has_pan"]:
            add("pays income tax but has no PAN saved. Without a PAN a higher rate can apply", s)
        if s["net_salary"] < 0:
            add("owes more in deductions than they earn. Lower a one-off deduction", s, blocking=True)
        old = before.get(s["employee_uuid"])
        if old and abs(s["net_salary"] - old) > old / 4:
            add(f"gets {inr(s['net_salary'])}, against {inr(old)} last month", s)

    if not company.pf_enabled and len(slips) >= 20:
        add("Provident fund is off, but companies with 20 or more people normally have to register for it.")
    low_paid = [s for s in slips if s["wage"] and statutory_wages(s["wage"], salary_components(s["wage"])["hra"]) <= ESI_WAGE_LIMIT]
    if not company.esi_enabled and len(slips) >= 10 and low_paid:
        add(f"ESI is off, but {len(low_paid)} of your people earn little enough to be covered. Most companies with 10 or more people have to register.")
    return out


async def finalize_payroll(db: AsyncSession, company: Company, actor: Profile, year: int, month: int) -> Dict[str, Any]:
    first, _ = month_bounds(year, month)
    label = f"{first:%B %Y}"
    if first > today_ist():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{label} has not started yet.")
    if await get_run(db, company.id, year, month):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Payroll for {label} is already closed.")
    register = await payroll_register(db, company, year, month)
    blocking = next((c["text"] for c in register["checks"] if c["blocking"]), None)
    slips = [s for s in register["payslips"] if s["wage"]]
    if blocking or not slips:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, blocking or f"Nobody has a salary for {label}.")

    run = PayrollRun(company_id=company.id, year=year, month=month, finalized_by=actor_name(actor))
    db.add(run)
    try:
        await db.flush()
    except IntegrityError:  # someone else closed the same month a moment earlier
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Payroll for {label} is already closed.")
    users = dict((await db.execute(select(Employee.id, Employee.user_id).where(Employee.company_id == company.id))).all())
    for s in slips:
        data = PayslipOut.model_validate({**s, "status": "FINAL", "finalized_at": as_utc(run.finalized_at)}).model_dump(mode="json")
        db.add(Payslip(run_id=run.id, company_id=company.id, employee_id=s["employee_uuid"], gross=s["gross_salary"], net=s["net_salary"], tds=next((d["amount"] for d in s["deductions"] if d["key"] == "tds"), ZERO), data=data))
        db.add(Notification(company_id=company.id, user_id=users[s["employee_uuid"]], type="PAYSLIP", title=f"Your {label} payslip is ready", message=f"Net pay {inr(s['net_salary'])}. Open Pay to see how it was worked out."))
    record(db, actor, "payroll", f"closed payroll for {label}, {len(slips)} payslips")
    await db.commit()
    return await payroll_register(db, company, year, month)


async def reopen_payroll(db: AsyncSession, company: Company, actor: Profile, year: int, month: int) -> Dict[str, Any]:
    run = await get_run(db, company.id, year, month)
    label = f"{date(year, month, 1):%B %Y}"
    if not run:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Payroll for {label} is not closed.")
    await db.refresh(run, ["payslips"])
    await db.delete(run)
    record(db, actor, "payroll", f"reopened payroll for {label}")
    await db.commit()
    return await payroll_register(db, company, year, month)


async def set_salary(
    db: AsyncSession, actor: Profile, employee: Employee, wage: Optional[float] = None, tds: Optional[float] = None, effective_from: Optional[date] = None
) -> SalaryStructure:
    """Changes pay from a given month on (this month by default). Without `tds` Rostra works out the income tax. The caller commits."""
    today = today_ist()
    start = max(effective_from or today, employee.joining_date).replace(day=1)
    if start > today and start > employee.joining_date:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A salary change can start this month or earlier, not in the future.")
    current = (await db.execute(select(SalaryStructure).where(SalaryStructure.employee_id == employee.id))).scalar_one_or_none()
    new_wage = money(wage) if wage is not None else (current.wage if current else ZERO)
    new_tds = money(tds) if tds is not None else None
    if current and (current.wage, current.tds) == (new_wage, new_tds) and effective_from is None:
        return current
    if current:  # someone joining after the month was closed still needs a salary for the next one
        await assert_months_open(db, employee.company_id, start, max(start, today))

    later = (
        await db.execute(select(SalaryRevision).where(SalaryRevision.employee_id == employee.id, SalaryRevision.effective_from >= start))
    ).scalars().all()
    for r in later:  # the new figure replaces everything from its month on
        await db.delete(r)
    await db.flush()
    db.add(SalaryRevision(company_id=employee.company_id, employee_id=employee.id, effective_from=start, wage=new_wage, tds=new_tds))

    old = current.wage if current else None
    if current:
        current.wage, current.tds, current.effective_from = new_wage, new_tds, start
    else:
        current = SalaryStructure(company_id=employee.company_id, employee_id=employee.id, effective_from=start, wage=new_wage, tds=new_tds)
        db.add(current)
    if old is None or old != new_wage:
        change = f"set the monthly wage to {inr(new_wage)}" if not old else f"changed the monthly wage from {inr(old)} to {inr(new_wage)}"
        record(db, actor, "salary", f"{change} from {start:%B %Y}", employee)
    else:
        change = "left the income tax to Rostra" if new_tds is None else f"set monthly income tax to {inr(new_tds)}"
        record(db, actor, "salary", f"{change} from {start:%B %Y}", employee)
    await db.flush()
    return current


def start_salary(db: AsyncSession, actor: Profile, employee: Employee, wage: float) -> None:
    """The first salary of someone who was just added. Anyone who may already have one goes through set_salary."""
    start, amount = max(today_ist(), employee.joining_date).replace(day=1), money(wage)
    for model in (SalaryRevision, SalaryStructure):
        db.add(model(company_id=employee.company_id, employee_id=employee.id, effective_from=start, wage=amount))
    record(db, actor, "salary", f"set the monthly wage to {inr(amount)} from {start:%B %Y}", employee)


async def headcount(db: AsyncSession, company_id: str) -> int:
    """People still working here; leavers do not use up the plan."""
    stmt = select(func.count()).select_from(Employee).where(Employee.company_id == company_id, Employee.status != EmployeeStatus.TERMINATED)
    return (await db.execute(stmt)).scalar_one()


async def one_offs_of(db: AsyncSession, company_id: str, year: int, month: int) -> List[Dict[str, Any]]:
    stmt = (
        select(OneOffPayment, Employee)
        .join(Employee, Employee.id == OneOffPayment.employee_id)
        .where(OneOffPayment.company_id == company_id, OneOffPayment.year == year, OneOffPayment.month == month)
        .order_by(OneOffPayment.created_at)
    )
    return [
        {"id": o.id, "label": o.label, "amount": o.amount, "employee_id": e.employee_id, "employee_name": f"{e.first_name} {e.last_name}".strip()}
        for o, e in (await db.execute(stmt)).all()
    ]


async def add_one_off(db: AsyncSession, actor: Profile, employee: Employee, year: int, month: int, label: str, amount: float) -> None:
    first, last = month_bounds(year, month)
    if employee.joining_date > last or (employee.last_working_day and employee.last_working_day < first):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{employee.first_name} did not work here in {first:%B %Y}.")
    await assert_months_open(db, employee.company_id, first, last)
    value = money(amount)
    db.add(OneOffPayment(company_id=employee.company_id, employee_id=employee.id, year=year, month=month, label=label, amount=value))
    record(db, actor, "salary", f"added a one-off {'payment' if value > 0 else 'deduction'} of {inr(abs(value))} for {first:%B %Y}: {label}", employee)
    await db.commit()


async def remove_one_off(db: AsyncSession, actor: Profile, one_off: OneOffPayment) -> None:
    first, last = month_bounds(one_off.year, one_off.month)
    await assert_months_open(db, one_off.company_id, first, last)
    kind = "payment" if one_off.amount > 0 else "deduction"
    record(db, actor, "salary", f"removed the one-off {kind} of {inr(abs(one_off.amount))} for {first:%B %Y}: {one_off.label}", one_off.employee)
    await db.delete(one_off)
    await db.commit()


async def bank_file(db: AsyncSession, actor: Profile, year: int, month: int) -> Dict[str, Any]:
    """Who gets how much on which account, for a closed month only, so the figures can no longer move."""
    run = await get_run(db, actor.company_id, year, month)
    label = f"{date(year, month, 1):%B %Y}"
    if not run:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Close {label} first. Until then the amounts can still change.")
    stmt = select(Payslip.net, Employee).join(Employee, Employee.id == Payslip.employee_id).where(Payslip.run_id == run.id, Payslip.net > 0)
    payments, missing = [], []
    for net, emp in (await db.execute(stmt.order_by(Employee.employee_id))).all():
        name, details = f"{emp.first_name} {emp.last_name}".strip(), read_details(emp)
        if "bank_account" in details:
            payments.append({"employee_id": emp.employee_id, "name": name, "bank_account": details["bank_account"], "bank_ifsc": details["bank_ifsc"], "amount": net})
        else:
            missing.append(name)
    record(db, actor, "payroll", f"downloaded the bank payments for {label}, with {len(payments)} account numbers")
    await db.commit()
    return {"payments": payments, "missing": missing}
