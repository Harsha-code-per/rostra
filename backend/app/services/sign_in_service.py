import asyncio
import re
from urllib.parse import quote

import segno
from fastapi import HTTPException, status
from limits import parse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.limiter import limiter
from app.core.secrets import seal, unseal
from app.core.security import get_password_hash, verify_password
from app.core.totp import matching_step, new_recovery_codes, new_secret, recovery_hash
from app.models.profile import Profile

CODE_REQUIRED = status.HTTP_428_PRECONDITION_REQUIRED
FAILURES = parse("10 per 15 minutes")
_NOBODY = get_password_hash("no account has this password")


def _failure_key(email: str) -> tuple[str, str]:
    return ("sign-in-failure", email.lower())


def assert_not_guessing(email: str) -> None:
    """Counts wrong attempts per address, from anywhere, and the same way whether or not the account exists."""
    if limiter.enabled and not limiter.limiter.test(FAILURES, *_failure_key(email)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong attempts for this email. Try again in 15 minutes.")


def count_failure(email: str) -> None:
    if limiter.enabled:
        limiter.limiter.hit(FAILURES, *_failure_key(email))


async def password_ok(profile: Profile | None, password: str) -> bool:
    """Takes equally long for an unknown address, so timing does not reveal who has an account."""
    return await asyncio.to_thread(verify_password, password, profile.password_hash if profile else _NOBODY) and profile is not None


def use_code(profile: Profile, code: str) -> bool:
    """Accepts a current app code or an unused recovery code, once. The caller commits."""
    code = re.sub(r"\s", "", code)
    if re.fullmatch(r"[0-9]{6}", code):
        step = matching_step(unseal(profile.totp_secret), code, profile.totp_last_step or 0)
        if step:
            profile.totp_last_step = step
        return step is not None
    hashed = recovery_hash(code)
    if hashed not in (profile.recovery_codes or []):
        return False
    profile.recovery_codes = [c for c in profile.recovery_codes if c != hashed]
    return True


async def check_second_step(db: AsyncSession, profile: Profile, code: str | None) -> None:
    if not profile.totp_enabled:
        return
    if not code:
        raise HTTPException(CODE_REQUIRED, "Enter the 6-digit code from your authenticator app.")
    # Lock the row, so the same code cannot be used by two requests at once.
    await db.refresh(profile, ["totp_last_step", "recovery_codes"], with_for_update={"of": Profile})
    if not use_code(profile, code):
        count_failure(profile.email)
        raise HTTPException(CODE_REQUIRED, "That code is not right or was already used. Try the newest one.")
    await db.commit()


def begin_setup(profile: Profile) -> dict:
    secret = new_secret()
    profile.totp_secret, profile.totp_last_step = seal(secret), None
    uri = f"otpauth://totp/Rostra:{quote(profile.email)}?secret={secret}&issuer=Rostra"
    return {"secret": secret, "uri": uri, "qr": segno.make(uri, error="m").svg_data_uri(scale=5, border=2)}


def finish_setup(profile: Profile) -> list[str]:
    codes = new_recovery_codes()
    profile.totp_enabled, profile.recovery_codes = True, [recovery_hash(c) for c in codes]
    return codes


def turn_off(profile: Profile) -> None:
    profile.totp_enabled, profile.totp_secret, profile.totp_last_step, profile.recovery_codes = False, None, None, None
