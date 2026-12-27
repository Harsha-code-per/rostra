from datetime import date, datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class HolidayIn(BaseModel):
    day: date
    name: str = Field(min_length=1, max_length=100)


class HolidayOut(HolidayIn):
    id: str


class StateOption(BaseModel):
    code: str
    name: str
    professional_tax: Literal["calculated", "none", "unsupported"]


class CompanySettings(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    registered_address: Optional[str] = Field(default=None, max_length=1000)
    state: Optional[str] = None
    work_week: Literal["MON_FRI", "MON_SAT", "ALT_SAT"]
    pf_enabled: bool
    pf_capped: bool
    esi_enabled: bool
    require_two_step: bool
    leave_days: Dict[Literal["PAID", "SICK", "CASUAL"], int]
    carry_forward: Dict[Literal["PAID", "SICK", "CASUAL"], int]  # unused days that move into the next year, at most


class CompanySettingsOut(CompanySettings):
    holidays: List[HolidayOut]
    states: List[StateOption]


class AuditEventOut(BaseModel):
    id: str
    at: datetime
    actor: str
    action: str
    summary: str
    about: Optional[str] = None
