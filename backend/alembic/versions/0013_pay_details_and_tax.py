"""Bank and tax details, a work state per person, one-off payments, and income tax that Rostra works out

Revision ID: 0013_pay_details_and_tax
Revises: 0012_leave_carry_forward
Create Date: 2026-12-27 22:00:00.000000

"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013_pay_details_and_tax"
down_revision: Union[str, None] = "0012_leave_carry_forward"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MONEY = sa.Numeric(12, 2)


def upgrade() -> None:
    op.add_column("employees", sa.Column("work_state", sa.String(2), nullable=True))
    op.add_column("employees", sa.Column("pay_details", sa.Text(), nullable=True))
    op.add_column("payslips", sa.Column("tds", MONEY, nullable=False, server_default="0"))
    db = op.get_bind()
    for slip_id, data in db.execute(sa.text("SELECT id, data FROM payslips")).all():
        lines = (json.loads(data) if isinstance(data, str) else data)["deductions"]
        tds = sum(line["amount"] for line in lines if line["key"] == "tds")
        if tds:
            db.execute(sa.text("UPDATE payslips SET tds = :tds WHERE id = :id"), {"tds": tds, "id": slip_id})
    for table in ("salary_structures", "salary_revisions"):
        with op.batch_alter_table(table) as batch:
            batch.alter_column("tds", existing_type=MONEY, nullable=True, server_default=None)
        # 0 used to mean "nobody entered it". From now on nothing entered means Rostra works it out.
        op.execute(f"UPDATE {table} SET tds = NULL WHERE tds = 0")
    op.create_table(
        "one_off_payments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_one_off_company_month", "one_off_payments", ["company_id", "year", "month"])


def downgrade() -> None:
    op.drop_table("one_off_payments")
    for table in ("salary_structures", "salary_revisions"):
        op.execute(f"UPDATE {table} SET tds = 0 WHERE tds IS NULL")
        with op.batch_alter_table(table) as batch:
            batch.alter_column("tds", existing_type=MONEY, nullable=False)
    op.drop_column("payslips", "tds")
    op.drop_column("employees", "pay_details")
    op.drop_column("employees", "work_state")
