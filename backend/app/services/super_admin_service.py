import uuid
import re
import secrets
from typing import List, Tuple
from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import as_utc, today_ist
from app.core.security import get_password_hash
from app.database import Base
from app.models.audit import AuditEvent
from app.models.company import Company
from app.models.profile import Profile, UserRole
from app.models.employee import Employee, EmployeeStatus
from app.models.leave import LeaveType, LeaveTypeEnum
from app.models.inquiry import Inquiry
from app.services.audit_service import record
from app.services.sign_in_service import turn_off
from app.services.email_service import email_service
from app.config import settings
from app.schemas.super_admin import (
    CompanyProvisionRequest,
    CompanyTenantOut,
    CompanyUpdateRequest,
    InquiryCreate,
    InquiryOut,
)


# Employee cap per plan, as published on the pricing page. None = unlimited. An explicit maxEmployees overrides it.
PLAN_EMPLOYEE_LIMITS = {"Starter": 25, "Growth": 100, "Enterprise": None}


async def generate_unique_slug(db: AsyncSession, name: str) -> str:
    cleaned = re.sub(r'[^a-z0-9]', '', name.lower()) or "tenant"
    while True:
        slug = f"{cleaned[:20]}-{secrets.token_hex(3)}"
        if not (await db.execute(select(Company.id).where(Company.slug == slug))).scalar_one_or_none():
            return slug


async def provision_new_tenant(
    db: AsyncSession,
    data: CompanyProvisionRequest,
    actor: Profile,
) -> Tuple[CompanyTenantOut, str]:
    # Check if admin email already exists in profiles
    existing_profile = await db.execute(select(Profile).where(Profile.email == data.admin_email.lower().strip()))
    if existing_profile.scalar_one_or_none():
        raise ValueError(f"User profile with email {data.admin_email} already exists")

    slug = await generate_unique_slug(db, data.name)
    temp_password = f"Rx-{secrets.token_urlsafe(9)}"

    # 1. Create Company
    company_id = str(uuid.uuid4())
    company = Company(
        id=company_id,
        name=data.name.strip(),
        slug=slug,
        domain=data.domain,
        plan=data.plan,
        status="ACTIVE",
        max_employees=data.max_employees if data.max_employees is not None else PLAN_EMPLOYEE_LIMITS.get(data.plan),
        currency="INR",
        is_active=True,
    )
    db.add(company)
    await db.flush()

    # 2. Create Default Leave Types
    default_leave_types = [
        LeaveType(id=str(uuid.uuid4()), company_id=company_id, name=LeaveTypeEnum.PAID, default_allocation=15, is_paid=True, description="Paid Annual Leave"),
        LeaveType(id=str(uuid.uuid4()), company_id=company_id, name=LeaveTypeEnum.SICK, default_allocation=10, is_paid=True, description="Medical/Sick Leave"),
        LeaveType(id=str(uuid.uuid4()), company_id=company_id, name=LeaveTypeEnum.CASUAL, default_allocation=7, is_paid=True, description="Casual Leave"),
        LeaveType(id=str(uuid.uuid4()), company_id=company_id, name=LeaveTypeEnum.UNPAID, default_allocation=0, is_paid=False, description="Unpaid Leave / Loss of Pay"),
    ]
    for lt in default_leave_types:
        db.add(lt)
    await db.flush()

    # 3. Parse Admin Name
    parts = data.admin_name.strip().split(" ", 1)
    first_name = parts[0]
    last_name = parts[1] if len(parts) > 1 else ""

    # 4. Create Admin Profile
    admin_profile_id = str(uuid.uuid4())
    admin_profile = Profile(
        id=admin_profile_id,
        company_id=company_id,
        email=data.admin_email.lower().strip(),
        password_hash=get_password_hash(temp_password),
        role=UserRole.ADMIN,
        is_active=True,
        must_reset_password=True,
    )
    db.add(admin_profile)
    await db.flush()

    # 5. Create Admin Employee
    admin_emp_id = str(uuid.uuid4())
    admin_emp = Employee(
        id=admin_emp_id,
        user_id=admin_profile_id,
        company_id=company_id,
        employee_id="EMP-001",
        first_name=first_name,
        last_name=last_name,
        email=data.admin_email.lower().strip(),
        department="Management",
        designation="Company Administrator",
        joining_date=today_ist(),
        status=EmployeeStatus.ACTIVE,
    )
    db.add(admin_emp)
    await db.flush()

    # 6. Set Company Owner
    company.owner_id = admin_profile_id
    record(db, actor, "workspace", "created this workspace", company_id=company_id)
    await db.commit()

    # 7. Dispatch invitation email
    activation_link = f"{settings.APP_BASE_URL}/force-password-reset"
    email_service.send_in_background(
        email_service.send_invitation_email,
        to_email=data.admin_email.lower().strip(),
        recipient_name=data.admin_name,
        company_name=data.name,
        role="ADMIN",
        activation_link=activation_link,
    )

    company_out = CompanyTenantOut(
        id=company.id,
        name=company.name,
        slug=company.slug,
        domain=company.domain,
        plan=company.plan,
        adminName=f"{first_name} {last_name}".strip(),
        adminEmail=admin_profile.email,
        employeeCount=1,
        status=company.status,
        maxEmployees=company.max_employees,
        createdAt=company.created_at,
    )

    return company_out, temp_password


def _tenant_query():
    """Each workspace with its owner's name and headcount, counted by the database instead of loading everyone."""
    people = (
        select(func.count())
        .where(Employee.company_id == Company.id, Employee.status != EmployeeStatus.TERMINATED)
        .correlate(Company)
        .scalar_subquery()
    )
    return (
        select(Company, Profile.email, Employee.first_name, Employee.last_name, people)
        .outerjoin(Profile, Profile.id == Company.owner_id)
        .outerjoin(Employee, Employee.user_id == Profile.id)
    )


def _tenant_out(row) -> CompanyTenantOut:
    c, email, first, last, people = row
    return CompanyTenantOut(
        id=c.id,
        name=c.name,
        slug=c.slug,
        domain=c.domain,
        plan=c.plan,
        adminName=f"{first} {last}".strip() if first else "",
        adminEmail=email or "",
        employeeCount=people,
        status=c.status,
        maxEmployees=c.max_employees,
        createdAt=c.created_at,
    )


async def list_all_tenants(db: AsyncSession) -> List[CompanyTenantOut]:
    return [_tenant_out(r) for r in (await db.execute(_tenant_query().order_by(Company.created_at.desc()))).all()]


async def _tenant(db: AsyncSession, company_id: str) -> Company:
    company = await db.get(Company, company_id)
    if not company:
        raise ValueError(f"Company {company_id} not found")
    return company


async def _saved(db: AsyncSession, company_id: str) -> CompanyTenantOut:
    await db.commit()
    return _tenant_out((await db.execute(_tenant_query().where(Company.id == company_id))).one())


async def update_tenant_status(db: AsyncSession, company_id: str, new_status: str, actor: Profile) -> CompanyTenantOut:
    company = await _tenant(db, company_id)
    if company.status != new_status:
        company.status = new_status
        company.is_active = new_status == "ACTIVE"
        record(db, actor, "workspace", "reactivated this workspace" if company.is_active else "suspended this workspace", company_id=company_id)
    return await _saved(db, company_id)


async def update_tenant(db: AsyncSession, company_id: str, data: CompanyUpdateRequest, actor: Profile) -> CompanyTenantOut:
    company = await _tenant(db, company_id)
    limit = data.max_employees if data.max_employees is not None else PLAN_EMPLOYEE_LIMITS[data.plan]
    changes = [
        f"{label} from {old} to {new}"
        for label, old, new in (
            ("the company name", company.name, data.name.strip()),
            ("the plan", company.plan, data.plan),
            ("the employee limit", company.max_employees or "unlimited", limit or "unlimited"),
        )
        if old != new
    ]
    if changes:
        company.name, company.plan, company.max_employees = data.name.strip(), data.plan, limit
        record(db, actor, "workspace", f"changed {', '.join(changes)}", company_id=company_id)
    return await _saved(db, company_id)


async def delete_tenant(db: AsyncSession, company_id: str, typed_name: str, actor: Profile) -> None:
    """Removes a company and everything it stored, for good. Only once it is suspended and its name was typed."""
    company = await _tenant(db, company_id)
    if company.status != "SUSPENDED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Suspend the workspace before you delete it")
    if typed_name.strip() != company.name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That is not the name of this workspace")
    name = company.name
    # Children first: leave requests hold on to their leave type, so the database would refuse to cascade.
    for table in reversed(Base.metadata.sorted_tables):
        if "company_id" in table.c:
            await db.execute(delete(table).where(table.c.company_id == company_id))
    await db.execute(delete(Company).where(Company.id == company_id))
    record(db, actor, "workspace", f"deleted the workspace {name} and all its data")
    await db.commit()


async def reset_admin_two_step(db: AsyncSession, company_id: str, actor: Profile) -> None:
    """Nobody inside the company can do this for its owner. The owner's password is still needed, and staff never see it."""
    company = await _tenant(db, company_id)
    owner = await db.get(Profile, company.owner_id) if company.owner_id else None
    if owner and owner.totp_enabled:
        turn_off(owner)
        record(db, actor, "workspace", "turned off two-step sign-in for the company admin", company_id=company_id)
        await db.commit()


async def list_platform_activity(db: AsyncSession, limit: int, offset: int) -> list[dict]:
    """Only what Rostra staff did to workspaces. What happens inside a workspace stays with that company."""
    stmt = (
        select(AuditEvent, Company.name)
        .outerjoin(Company, Company.id == AuditEvent.company_id)
        .where(AuditEvent.action == "workspace")
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        {"id": e.id, "at": as_utc(e.created_at), "actor": e.actor_name, "action": e.action, "summary": e.summary, "about": name}
        for e, name in (await db.execute(stmt)).all()
    ]


async def create_inquiry(db: AsyncSession, data: InquiryCreate) -> InquiryOut:
    inquiry = Inquiry(
        id=str(uuid.uuid4()),
        company_name=data.company_name,
        contact_name=data.contact_name,
        work_email=data.work_email.lower().strip(),
        phone=data.phone,
        team_size=data.team_size or "25-50",
        plan_interest=data.plan_interest or "Growth",
        message=data.message,
        status="NEW",
    )
    db.add(inquiry)
    await db.commit()
    await db.refresh(inquiry)

    if settings.INQUIRY_NOTIFY_TO:
        email_service.send_in_background(
            email_service.send_inquiry_notification,
            to_email=settings.INQUIRY_NOTIFY_TO,
            company=inquiry.company_name,
            contact=inquiry.contact_name,
            email=inquiry.work_email,
            phone=inquiry.phone,
            team_size=inquiry.team_size,
            plan=inquiry.plan_interest,
            message=inquiry.message,
        )

    return InquiryOut(
        id=inquiry.id,
        companyName=inquiry.company_name,
        contactName=inquiry.contact_name,
        workEmail=inquiry.work_email,
        phone=inquiry.phone,
        teamSize=inquiry.team_size,
        planInterest=inquiry.plan_interest,
        message=inquiry.message,
        status=inquiry.status,
        createdAt=inquiry.created_at,
    )


async def list_inquiries(db: AsyncSession) -> List[InquiryOut]:
    stmt = select(Inquiry).order_by(Inquiry.created_at.desc())
    res = await db.execute(stmt)
    inquiries = res.scalars().all()

    return [
        InquiryOut(
            id=i.id,
            companyName=i.company_name,
            contactName=i.contact_name,
            workEmail=i.work_email,
            phone=i.phone,
            teamSize=i.team_size,
            planInterest=i.plan_interest,
            message=i.message,
            status=i.status,
            createdAt=i.created_at,
        )
        for i in inquiries
    ]


async def update_inquiry_status(db: AsyncSession, inquiry_id: str, status: str) -> InquiryOut:
    stmt = select(Inquiry).where(Inquiry.id == inquiry_id)
    res = await db.execute(stmt)
    inquiry = res.scalar_one_or_none()
    if not inquiry:
        raise ValueError(f"Inquiry {inquiry_id} not found")

    inquiry.status = status
    await db.commit()
    await db.refresh(inquiry)

    return InquiryOut(
        id=inquiry.id,
        companyName=inquiry.company_name,
        contactName=inquiry.contact_name,
        workEmail=inquiry.work_email,
        phone=inquiry.phone,
        teamSize=inquiry.team_size,
        planInterest=inquiry.plan_interest,
        message=inquiry.message,
        status=inquiry.status,
        createdAt=inquiry.created_at,
    )
