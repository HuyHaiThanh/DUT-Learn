import hashlib
from math import ceil
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import get_settings
from app.errors import APIError

password_hasher = PasswordHasher()
# A valid dummy hash ensures unknown emails still perform an Argon2 verification.
_dummy_hash = password_hasher.hash("dutlearn-dummy-password")
_password_slots = BoundedSemaphore(get_settings().password_hash_concurrency)


def acquire_slot() -> BoundedSemaphore:
    slots = _password_slots
    wait = get_settings().password_hash_wait_s
    if not slots.acquire(timeout=wait):
        error = APIError(429, "auth_busy", "Hệ thống đang bận, vui lòng thử lại sau ít phút.")
        error.headers = {"Retry-After": str(max(1, ceil(wait)))}
        raise error
    return slots


def hash_password(password: str) -> str:
    slots = acquire_slot()
    try:
        return password_hasher.hash(password)
    finally:
        slots.release()


def verify_password(password: str, encoded: str | None) -> bool:
    slots = acquire_slot()
    try:
        valid = password_hasher.verify(encoded or _dummy_hash, password)
        return bool(valid) and encoded is not None
    except (VerificationError, InvalidHashError):
        return False
    finally:
        slots.release()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
