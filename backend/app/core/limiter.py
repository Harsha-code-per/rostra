from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.config import settings


def client_address(request: Request) -> str:
    """X-Forwarded-For can be forged by the visitor, so the provider's own header wins where there is one."""
    reported = request.headers.get(settings.CLIENT_IP_HEADER) if settings.CLIENT_IP_HEADER else None
    return reported or get_remote_address(request)


# shortcut: in-memory counters are per-process, upgrade to a Redis storage_uri when running >1 instance
limiter = Limiter(key_func=client_address, enabled=settings.RATE_LIMIT_ENABLED)
