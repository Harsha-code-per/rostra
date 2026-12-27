"""Half-day leave, unused days carried into the next year, and corrections to a balance

Revision ID: 0012_leave_carry_forward
Revises: 0011_require_two_step
Create Date: 2026-12-27 21:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012_leave_carry_forward"
down_revision: Union[str, None] = "0011_require_two_step"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("leave_requests") as batch:
        batch.add_column(sa.Column("half_day", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.alter_column("total_days", existing_type=sa.Integer(), type_=sa.Numeric(5, 1), existing_nullable=False)
    op.add_column("leave_types", sa.Column("carry_forward", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "leave_adjustments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("leave_type_id", sa.String(36), sa.ForeignKey("leave_types.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("days", sa.Numeric(5, 1), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("leave_adjustments")
    op.drop_column("leave_types", "carry_forward")
    # A half day becomes a whole one: the old column holds whole numbers only.
    op.execute("UPDATE leave_requests SET total_days = 1 WHERE total_days = 0.5")
    with op.batch_alter_table("leave_requests") as batch:
        batch.alter_column("total_days", existing_type=sa.Numeric(5, 1), type_=sa.Integer(), existing_nullable=False)
        batch.drop_column("half_day")
