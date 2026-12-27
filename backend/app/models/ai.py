import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, Text

from app.database import Base


class AiConnection(Base):
    """A company's own AI provider and key. No row means no AI features."""

    __tablename__ = "ai_connections"

    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    provider = Column(String(20), nullable=False)
    base_url = Column(Text, nullable=True)  # only for the CUSTOM provider
    model = Column(String(200), nullable=False)
    sealed_key = Column(Text, nullable=False)  # encrypted, see core/secrets
    key_hint = Column(String(4), nullable=False)  # last characters, so an admin can tell keys apart
    audience = Column(String(10), nullable=False)  # EVERYONE or STAFF
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)


class ConnectedApp(Base):
    """An AI assistant or coding agent that registered itself, such as Claude. It can do nothing until a person approves it."""

    __tablename__ = "connected_apps"

    id = Column(String(36), primary_key=True)
    name = Column(String(80), nullable=False)
    sealed_info = Column(Text, nullable=False)  # its registration, with its secret
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class AppGrant(Base):
    """One person's permission for one app. Codes and tokens are stored only as hashes; deleting the row ends access at once."""

    __tablename__ = "app_grants"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    app_id = Column(String(36), ForeignKey("connected_apps.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    may_change = Column(Boolean, nullable=False)
    code_hash = Column(String(64), unique=True, nullable=True)
    code_details = Column(Text, nullable=True)  # what the code must be exchanged with
    access_hash = Column(String(64), unique=True, nullable=True)
    access_expires = Column(DateTime(timezone=True), nullable=True)
    refresh_hash = Column(String(64), unique=True, nullable=True)
    refresh_expires = Column(DateTime(timezone=True), nullable=True)
    previous_refresh_hash = Column(String(64), index=True, nullable=True)  # used again: somebody copied it
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
