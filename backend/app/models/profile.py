import uuid
from datetime import datetime, timezone
import enum
from sqlalchemy import JSON, Column, String, DateTime, Boolean, ForeignKey, Integer, Text, Enum as SAEnum
from sqlalchemy.orm import relationship
from app.database import Base
from app.models.employee import EmployeeStatus


class UserRole(str, enum.Enum):
    SUPER_ADMIN = "SUPER_ADMIN"
    ADMIN = "ADMIN"
    HR = "HR"
    EMPLOYEE = "EMPLOYEE"


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(SAEnum(UserRole, native_enum=False), nullable=False, default=UserRole.EMPLOYEE)
    is_active = Column(Boolean, default=True, nullable=False)
    must_reset_password = Column(Boolean, default=False, nullable=False)
    password_changed_at = Column(DateTime(timezone=True), nullable=True)
    totp_enabled = Column(Boolean, default=False, nullable=False)
    totp_secret = Column(Text, nullable=True)  # encrypted, see core/secrets; set but not enabled while setup is unfinished
    totp_last_step = Column(Integer, nullable=True)  # the last code used, so none works twice
    recovery_codes = Column(JSON, nullable=True)  # hashes of the unused ones
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    company = relationship("Company", foreign_keys=[company_id], back_populates="profiles")
    employee = relationship("Employee", back_populates="profile", uselist=False, cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="user", cascade="all, delete-orphan")

    @property
    def owes_two_step(self) -> bool:
        """The company requires two-step sign-in and this person has not set it up. Needs `company` loaded."""
        return bool(self.company and self.company.require_two_step and not self.totp_enabled)

    @property
    def may_sign_in(self) -> bool:
        """False once disabled or once HR marks the person as terminated. Needs `employee` loaded."""
        return self.is_active and not (self.employee and self.employee.status == EmployeeStatus.TERMINATED)

