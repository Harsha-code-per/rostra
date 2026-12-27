from datetime import date, datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel, ConfigDict, Field
from app.models.employee import EmployeeStatus


class EmployeeUpdate(BaseModel):
    first_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=50)
    department: Optional[str] = Field(default=None, min_length=1, max_length=100)
    designation: Optional[str] = Field(default=None, min_length=1, max_length=100)
    status: Optional[EmployeeStatus] = None
    avatar_url: Optional[str] = None
    address: Optional[str] = None
    emergency_contact: Optional[Dict[str, Any]] = None
    wage: Optional[float] = Field(default=None, gt=0, le=100_000_000)
    tds: Optional[float] = Field(default=None, ge=0, le=100_000_000)
    joining_date: Optional[date] = None
    last_working_day: Optional[date] = None
    pf_member: Optional[bool] = None
    pt_exempt: Optional[bool] = None


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    employee_id: str
    first_name: str
    last_name: str
    email: str
    phone: Optional[str] = None
    department: str
    designation: str
    manager_id: Optional[str] = None
    joining_date: date
    status: str
    avatar_url: Optional[str] = None
    address: Optional[str] = None
    emergency_contact: Optional[Dict[str, Any]] = None
    wage: Optional[float] = 0.0
    tds: Optional[float] = 0.0
    last_working_day: Optional[date] = None
    pf_member: Optional[bool] = None
    pt_exempt: Optional[bool] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
