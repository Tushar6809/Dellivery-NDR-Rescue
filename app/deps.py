import base64
import hashlib
import hmac
from pathlib import Path

from fastapi import Depends, Request
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from app.config import settings
from app.db import get_session

SESSION_COOKIE_NAME = "ndr_console_session"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


class ConsoleAuthRedirect(Exception):
    """Raised when an unauthenticated request hits a protected console route."""


def _sign(payload_b64: str) -> str:
    sig = hmac.new(
        settings.session_secret.encode("utf-8"),
        payload_b64.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")


def create_session_token(username: str) -> str:
    payload_b64 = base64.urlsafe_b64encode(username.encode("utf-8")).decode("ascii").rstrip("=")
    return f"{payload_b64}.{_sign(payload_b64)}"


def verify_session_token(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    payload_b64, sig = token.split(".", 1)
    expected = _sign(payload_b64)
    if not hmac.compare_digest(sig, expected):
        return None
    padding = "=" * (-len(payload_b64) % 4)
    try:
        return base64.urlsafe_b64decode(payload_b64 + padding).decode("utf-8")
    except Exception:
        return None


def get_console_user(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    user = verify_session_token(token)
    if not user:
        raise ConsoleAuthRedirect()
    return user


def get_db() -> Session:
    yield from get_session()


DbSession = Depends(get_db)
