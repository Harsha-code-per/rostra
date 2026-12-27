"""PAN, UAN and bank account of one person. Stored encrypted, shown masked; the full values leave only in HR's own downloads."""
import json
import re
from typing import Dict, Optional

from pydantic import BaseModel, field_validator, model_validator

from app.core.secrets import seal, unseal
from app.models.employee import Employee

RULES = {
    "pan": (r"[A-Z]{3}P[A-Z]\d{4}[A-Z]", "A personal PAN looks like ABCPD1234E"),
    "uan": (r"\d{12}", "A UAN has 12 digits"),
    "bank_account": (r"\d{9,18}", "A bank account number has 9 to 18 digits"),
    "bank_ifsc": (r"[A-Z]{4}0[A-Z0-9]{6}", "An IFSC looks like HDFC0001234"),
}
NAMES = {"pan": "PAN", "uan": "UAN", "bank_account": "bank account", "bank_ifsc": "IFSC"}


class PayDetails(BaseModel):
    """A field left out stays as it is; an empty one is removed."""

    pan: Optional[str] = None
    uan: Optional[str] = None
    bank_account: Optional[str] = None
    bank_ifsc: Optional[str] = None

    @field_validator(*RULES)
    @classmethod
    def _check(cls, value: Optional[str], info) -> Optional[str]:
        value = re.sub(r"[\s-]", "", value or "").upper()
        pattern, message = RULES[info.field_name]
        if value and not re.fullmatch(pattern, value, re.ASCII):
            raise ValueError(message)
        return value or None

    @model_validator(mode="after")
    def _account_goes_with_its_bank(self) -> "PayDetails":
        if bool(self.bank_account) != bool(self.bank_ifsc):
            raise ValueError("Enter the account number and its IFSC together")
        return self


def read_details(employee: Employee) -> Dict[str, str]:
    if not employee.pay_details:
        return {}
    try:
        return json.loads(unseal(employee.pay_details))
    except ValueError:  # the server's key changed; the details have to be entered again
        return {}


def write_details(employee: Employee, new: PayDetails) -> Dict[str, str]:
    """Merges in the fields that were sent and returns the ones that changed."""
    old = read_details(employee)
    changed = {k: v for k, v in new.model_dump(exclude_unset=True).items() if v != old.get(k)}
    if changed:
        kept = {k: v for k, v in {**old, **changed}.items() if v}
        employee.pay_details = seal(json.dumps(kept)) if kept else None
    return changed


def masked(details: Dict[str, str]) -> Dict[str, Optional[str]]:
    return {k: v if k == "bank_ifsc" else f"••••{v[-4:]}" for k, v in details.items()}
