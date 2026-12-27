from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, String, Text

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
