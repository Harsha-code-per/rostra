import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Boolean, Date, ForeignKey, Integer, Text, UniqueConstraint, false
from sqlalchemy.orm import relationship
from app.database import Base


class Company(Base):
    __tablename__ = "companies"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    domain = Column(String(255), nullable=True)
    plan = Column(String(50), default="Growth", nullable=False)
    status = Column(String(50), default="ACTIVE", nullable=False)
    max_employees = Column(Integer, nullable=True)  # None = unlimited
    currency = Column(String(10), default="INR", nullable=False)
    state = Column(String(2), nullable=True)  # decides professional tax
    work_week = Column(String(20), default="MON_FRI", nullable=False)  # see calendar_service
    registered_address = Column(Text, nullable=True)  # printed on payslips
    pf_enabled = Column(Boolean, default=True, nullable=False)
    pf_capped = Column(Boolean, default=True, nullable=False)  # contribute on wages up to the statutory ceiling only
    esi_enabled = Column(Boolean, default=False, nullable=False)
    app_access = Column(String(10), default="OFF", server_default="OFF", nullable=False)  # who may connect their own AI assistant: OFF, STAFF or EVERYONE
    require_two_step = Column(Boolean, default=False, server_default=false(), nullable=False)
    owner_id = Column(String(36), ForeignKey("profiles.id", ondelete="SET NULL", name="fk_company_owner", use_alter=True), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    owner = relationship("Profile", foreign_keys=[owner_id], post_update=True)
    profiles = relationship("Profile", foreign_keys="[Profile.company_id]", back_populates="company", cascade="all, delete-orphan")
    employees = relationship("Employee", foreign_keys="[Employee.company_id]", back_populates="company", cascade="all, delete-orphan")
    leave_types = relationship("LeaveType", foreign_keys="[LeaveType.company_id]", back_populates="company", cascade="all, delete-orphan")


class Holiday(Base):
    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("company_id", "day", name="uq_holiday_company_day"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    day = Column(Date, nullable=False)
    name = Column(String(100), nullable=False)
