"""Secrets the API must be able to read back (AI keys, two-step codes) are stored encrypted, never as plain text."""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


def _box() -> Fernet:
    source = settings.DATA_ENCRYPTION_KEY or f"rostra-data:{settings.JWT_SECRET_KEY}"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(source.encode()).digest()))


def seal(text: str) -> str:
    return _box().encrypt(text.encode()).decode()


def unseal(sealed: str) -> str:
    """Raises ValueError when the server's key has changed since the value was stored."""
    try:
        return _box().decrypt(sealed.encode()).decode()
    except InvalidToken as e:
        raise ValueError("Stored secret cannot be read: the server's encryption key has changed") from e
