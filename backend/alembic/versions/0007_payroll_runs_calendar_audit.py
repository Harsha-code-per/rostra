"""payroll runs and payslips, wage history, exact money, company calendar and settings, change log

Revision ID: 0007_payroll_calendar_audit
Revises: 0006_drop_empty_default_company
Create Date: 2026-12-27 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_payroll_calendar_audit"
down_revision: Union[str, None] = "0006_drop_empty_default_company"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MONEY = sa.Numeric(12, 2)
# Derived from the wage, so they are recalculated instead of stored.
DERIVED = ["basic", "hra", "standard_allowance", "performance_bonus", "lta", "fixed_allowance", "pf", "professional_tax", "gross_salary", "total_deductions", "net_salary"]


def _id():
    return sa.Column("id", sa.String(36), primary_key=True)


def _fk(name: str, target: str, ondelete: str = "CASCADE", nullable: bool = False):
    return sa.Column(name, sa.String(36), sa.ForeignKey(f"{target}.id", ondelete=ondelete), nullable=nullable)


def _at(name: str):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    with op.batch_alter_table("companies") as b:
        b.add_column(sa.Column("state", sa.String(2), nullable=True))
        b.add_column(sa.Column("work_week", sa.String(20), server_default="MON_FRI", nullable=False))
        b.add_column(sa.Column("registered_address", sa.Text(), nullable=True))
        b.add_column(sa.Column("pf_enabled", sa.Boolean(), server_default=sa.true(), nullable=False))
        b.add_column(sa.Column("pf_capped", sa.Boolean(), server_default=sa.true(), nullable=False))
        b.add_column(sa.Column("esi_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
    with op.batch_alter_table("employees") as b:
        b.add_column(sa.Column("last_working_day", sa.Date(), nullable=True))
        b.add_column(sa.Column("pf_member", sa.Boolean(), server_default=sa.true(), nullable=False))
        b.add_column(sa.Column("pt_exempt", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.execute("UPDATE employees SET last_working_day = CAST(updated_at AS DATE) WHERE status = 'TERMINATED'" if op.get_bind().dialect.name != "sqlite"
               else "UPDATE employees SET last_working_day = date(updated_at) WHERE status = 'TERMINATED'")

    if op.get_bind().dialect.name == "postgresql":  # 0001 made a native enum that has no CANCELLED
        op.execute("ALTER TABLE leave_requests ALTER COLUMN status DROP DEFAULT")
        op.execute("ALTER TABLE leave_requests ALTER COLUMN status TYPE VARCHAR(20) USING status::text")
        op.execute("ALTER TABLE leave_requests ALTER COLUMN status SET DEFAULT 'PENDING'")

    op.create_table(
        "holidays", _id(), _fk("company_id", "companies"),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.UniqueConstraint("company_id", "day", name="uq_holiday_company_day"),
    )
    op.create_table(
        "salary_revisions", _id(), _fk("company_id", "companies"), _fk("employee_id", "employees"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("wage", MONEY, nullable=False),
        sa.Column("tds", MONEY, nullable=False),
        _at("created_at"),
        sa.UniqueConstraint("employee_id", "effective_from", name="uq_salary_revision_month"),
    )
    op.create_index("ix_salary_revisions_company_id", "salary_revisions", ["company_id"])
    op.create_table(
        "payroll_runs", _id(), _fk("company_id", "companies"),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("finalized_by", sa.String(255), nullable=False),
        _at("finalized_at"),
        sa.UniqueConstraint("company_id", "year", "month", name="uq_payroll_run_month"),
    )
    op.create_index("ix_payroll_runs_company_id", "payroll_runs", ["company_id"])
    op.create_table(
        "payslips", _id(), _fk("run_id", "payroll_runs"), _fk("company_id", "companies"), _fk("employee_id", "employees"),
        sa.Column("gross", MONEY, nullable=False),
        sa.Column("net", MONEY, nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint("run_id", "employee_id", name="uq_payslip_run_employee"),
    )
    op.create_index("ix_payslips_company_id", "payslips", ["company_id"])
    op.create_index("ix_payslips_employee_id", "payslips", ["employee_id"])
    op.create_table(
        "audit_events", _id(), _fk("company_id", "companies", nullable=True), _fk("actor_id", "profiles", "SET NULL", True),
        sa.Column("actor_name", sa.String(255), nullable=False),
        _fk("subject_id", "employees", "SET NULL", True),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        _at("created_at"),
    )
    op.create_index("ix_audit_events_company_created", "audit_events", ["company_id", "created_at"])
    op.create_index("ix_audit_events_subject_created", "audit_events", ["subject_id", "created_at"])

    # Until now a person had one wage; treat it as theirs since the month they joined.
    first_of_month = "date(e.joining_date, 'start of month')" if op.get_bind().dialect.name == "sqlite" else "CAST(date_trunc('month', e.joining_date) AS DATE)"
    op.execute(
        f"""
        INSERT INTO salary_revisions (id, company_id, employee_id, effective_from, wage, tds, created_at)
        SELECT s.id, s.company_id, s.employee_id, {first_of_month}, ROUND(CAST(s.wage AS NUMERIC), 2), 0, CURRENT_TIMESTAMP
        FROM salary_structures s JOIN employees e ON e.id = s.employee_id
        """
    )
    with op.batch_alter_table("salary_structures") as b:
        b.alter_column("wage", existing_type=sa.Float(), type_=MONEY, server_default=None, existing_nullable=False)
        b.add_column(sa.Column("tds", MONEY, server_default="0", nullable=False))
        for name in DERIVED:
            b.drop_column(name)


def downgrade() -> None:
    with op.batch_alter_table("salary_structures") as b:
        for name in DERIVED:  # the older code recalculates these when a wage is saved
            b.add_column(sa.Column(name, sa.Float(), server_default="0", nullable=False))
        b.drop_column("tds")
        b.alter_column("wage", existing_type=MONEY, type_=sa.Float(), existing_nullable=False)
    for table in ("audit_events", "payslips", "payroll_runs", "salary_revisions", "holidays"):
        op.drop_table(table)
    op.execute("DELETE FROM leave_requests WHERE status = 'CANCELLED'")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE leave_requests ALTER COLUMN status DROP DEFAULT")
        op.execute("ALTER TABLE leave_requests ALTER COLUMN status TYPE leavestatus USING status::leavestatus")
        op.execute("ALTER TABLE leave_requests ALTER COLUMN status SET DEFAULT 'PENDING'")
    with op.batch_alter_table("employees") as b:
        for name in ("last_working_day", "pf_member", "pt_exempt"):
            b.drop_column(name)
    with op.batch_alter_table("companies") as b:
        for name in ("state", "work_week", "registered_address", "pf_enabled", "pf_capped", "esi_enabled"):
            b.drop_column(name)
