"""AI assistants and coding agents that people connect to their account

Revision ID: 0010_connected_apps
Revises: 0009_ai_connections
Create Date: 2026-12-27 19:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_connected_apps"
down_revision: Union[str, None] = "0009_ai_connections"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("app_access", sa.String(10), nullable=False, server_default="OFF"))
    op.create_table(
        "connected_apps",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("sealed_info", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "app_grants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("app_id", sa.String(36), sa.ForeignKey("connected_apps.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("may_change", sa.Boolean(), nullable=False),
        sa.Column("code_hash", sa.String(64), unique=True, nullable=True),
        sa.Column("code_details", sa.Text(), nullable=True),
        sa.Column("access_hash", sa.String(64), unique=True, nullable=True),
        sa.Column("access_expires", sa.DateTime(timezone=True), nullable=True),
        sa.Column("refresh_hash", sa.String(64), unique=True, nullable=True),
        sa.Column("refresh_expires", sa.DateTime(timezone=True), nullable=True),
        sa.Column("previous_refresh_hash", sa.String(64), index=True, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("app_grants")
    op.drop_table("connected_apps")
    op.drop_column("companies", "app_access")
