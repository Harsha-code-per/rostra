"""Six-digit codes from authenticator apps (RFC 6238: SHA-1, 30 seconds), and one-use recovery codes."""
import base64
import hashlib
import hmac
import secrets
import time
from typing import Optional

STEP = 30


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1).digest()
    start = digest[-1] & 15
    return f"{(int.from_bytes(digest[start:start + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret: str, code: str, after: int = 0) -> Optional[int]:
    """The time step the code belongs to, allowing for a clock half a minute off. Steps up to `after` were used already."""
    now = int(time.time()) // STEP
    for step in (now, now - 1, now + 1):
        if step > after and hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            return step
    return None


def new_recovery_codes() -> list[str]:
    return [f"{secrets.token_hex(4)}-{secrets.token_hex(4)}" for _ in range(8)]


def recovery_hash(code: str) -> str:
    # 64 random bits each, so a plain hash cannot be guessed back.
    return hashlib.sha256(code.strip().lower().encode()).hexdigest()
