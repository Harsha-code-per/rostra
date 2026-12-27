"""two-step sign-in, and column sizes that match what the API accepts

Revision ID: 0008_two_step_sign_in
Revises: 0007_payroll_calendar_audit
Create Date: 2026-12-27 17:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_two_step_sign_in"
down_revision: Union[str, None] = "0007_payroll_calendar_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("profiles") as b:
        b.add_column(sa.Column("totp_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
        b.add_column(sa.Column("totp_secret", sa.Text(), nullable=True))
        b.add_column(sa.Column("totp_last_step", sa.Integer(), nullable=True))
        b.add_column(sa.Column("recovery_codes", sa.JSON(), nullable=True))
    # 0001 made these narrower than the models, so long values failed only in production.
    with op.batch_alter_table("employees") as b:
        b.alter_column("phone", existing_type=sa.String(20), type_=sa.String(50), existing_nullable=True)
        b.alter_column("avatar_url", existing_type=sa.String(500), type_=sa.Text(), existing_nullable=True)
    with op.batch_alter_table("leave_requests") as b:
        b.alter_column("attachment_url", existing_type=sa.String(500), type_=sa.Text(), existing_nullable=True)
    with op.batch_alter_table("leave_types") as b:
        b.alter_column("description", existing_type=sa.String(255), type_=sa.Text(), existing_nullable=True)


def downgrade() -> None:  # the wider columns stay: narrowing them could cut data
    with op.batch_alter_table("profiles") as b:
        for name in ("recovery_codes", "totp_last_step", "totp_secret", "totp_enabled"):
            b.drop_column(name)
