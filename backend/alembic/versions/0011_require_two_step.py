"""A company can require two-step sign-in from everyone

Revision ID: 0011_require_two_step
Revises: 0010_connected_apps
Create Date: 2026-12-27 20:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_require_two_step"
down_revision: Union[str, None] = "0010_connected_apps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("require_two_step", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("companies", "require_two_step")
