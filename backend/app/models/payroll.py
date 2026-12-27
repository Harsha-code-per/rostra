import uuid
from datetime import datetime, timezone
from sqlalchemy import JSON, Column, String, Date, DateTime, ForeignKey, Index, Integer, Numeric, UniqueConstraint
from sqlalchemy.orm import relationship
from app.core.clock import today_ist
from app.database import Base

Money = Numeric(12, 2)


class SalaryStructure(Base):
    """The current salary. Components and deductions are always calculated, never stored here."""

    __tablename__ = "salary_structures"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(String(36), ForeignKey("employees.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    effective_from = Column(Date, default=today_ist, nullable=False)
    wage = Column(Money, nullable=False)  # full monthly gross
    tds = Column(Money, nullable=True)  # monthly income tax HR has set; empty when Rostra works it out
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    employee = relationship("Employee", back_populates="salary_structure")


class SalaryRevision(Base):
    """What someone earned from which month, so past months keep their own wage."""

    __tablename__ = "salary_revisions"
    __table_args__ = (UniqueConstraint("employee_id", "effective_from", name="uq_salary_revision_month"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(String(36), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False)
    effective_from = Column(Date, nullable=False)  # always the first of a month
    wage = Column(Money, nullable=False)
    tds = Column(Money, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class PayrollRun(Base):
    """A closed month. While it exists, attendance, leave and pay for that month cannot change."""

    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("company_id", "year", "month", name="uq_payroll_run_month"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    finalized_by = Column(String(255), nullable=False)
    finalized_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    payslips = relationship("Payslip", back_populates="run", cascade="all, delete-orphan")


class Payslip(Base):
    __tablename__ = "payslips"
    __table_args__ = (UniqueConstraint("run_id", "employee_id", name="uq_payslip_run_employee"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False)
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(String(36), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    gross = Column(Money, nullable=False)
    net = Column(Money, nullable=False)
    tds = Column(Money, default=0, server_default="0", nullable=False)
    data = Column(JSON, nullable=False)  # the payslip exactly as it was issued
    run = relationship("PayrollRun", back_populates="payslips")


class OneOffPayment(Base):
    """A bonus or a recovery in one month. Paid out when the amount is above zero, taken off when below."""

    __tablename__ = "one_off_payments"
    __table_args__ = (Index("ix_one_off_company_month", "company_id", "year", "month"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    employee_id = Column(String(36), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    label = Column(String(100), nullable=False)
    amount = Column(Money, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    employee = relationship("Employee")
