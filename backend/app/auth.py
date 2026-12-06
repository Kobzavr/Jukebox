import hashlib
import hmac
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request, Response, status

from .config import SESSION_COOKIE_NAME, SESSION_TTL_SECONDS
from .db import get_setting, set_setting


_ph = PasswordHasher()
ADMIN_HASH_KEY = "admin_password_hash"
SESSION_SECRET_KEY = "session_secret"


async def _get_or_create_session_secret() -> str:
    secret = await get_setting(SESSION_SECRET_KEY)
    if not secret:
        secret = secrets.token_hex(32)
        await set_setting(SESSION_SECRET_KEY, secret)
    return secret


async def needs_setup() -> bool:
    return (await get_setting(ADMIN_HASH_KEY)) is None


async def setup_admin_password(password: str) -> None:
    if len(password) < 4:
        raise ValueError("Пароль должен содержать минимум 4 символа")
    if not await needs_setup():
        raise RuntimeError("Пароль администратора уже настроен")
    password_hash = _ph.hash(password)
    await set_setting(ADMIN_HASH_KEY, password_hash)
    await _get_or_create_session_secret()


async def verify_admin_password(password: str) -> bool:
    stored_hash = await get_setting(ADMIN_HASH_KEY)
    if not stored_hash:
        return False
    try:
        return _ph.verify(stored_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def _sign_payload(payload: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


async def create_session_token() -> str:
    secret = await _get_or_create_session_secret()
    issued_at = int(time.time())
    payload = f"admin:{issued_at}"
    signature = _sign_payload(payload, secret)
    return f"{payload}:{signature}"


async def verify_session_token(token: str | None) -> bool:
    if not token:
        return False
    parts = token.split(":")
    if len(parts) != 3 or parts[0] != "admin":
        return False
    try:
        issued_at = int(parts[1])
    except ValueError:
        return False
    if time.time() - issued_at > SESSION_TTL_SECONDS:
        return False
    secret = await get_setting(SESSION_SECRET_KEY)
    if not secret:
        return False
    expected = _sign_payload(f"{parts[0]}:{parts[1]}", secret)
    return hmac.compare_digest(parts[2], expected)


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


async def is_admin_request(request: Request) -> bool:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return await verify_session_token(token)


async def require_admin(request: Request) -> None:
    if await needs_setup():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Сначала задайте пароль администратора",
        )
    if not await is_admin_request(request):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется авторизация администратора",
        )
