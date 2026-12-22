"""Password hashing (Argon2id), signed tokens, email OTP and TOTP helpers."""

import hashlib
import hmac
import re
import secrets
import time

import jwt
import pyotp
import segno
from pwdlib import PasswordHash

ALGO = "HS256"
_hasher = PasswordHash.recommended()  # Argon2id
_DUMMY = _hasher.hash("not-a-real-password")


class Throttle:
    """Sliding-window counter per key. In-memory, so per process; share a store if scaled out."""

    def __init__(self, limit: int, window_s: int):
        self.limit, self.window, self.hits = limit, window_s, {}

    def _recent(self, key: str) -> list[float]:
        now = time.monotonic()
        recent = [t for t in self.hits.get(key, []) if now - t < self.window]
        self.hits[key] = recent
        return recent

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.limit

    def hit(self, key: str) -> None:
        self._recent(key).append(time.monotonic())

    def clear(self, key: str) -> None:
        self.hits.pop(key, None)


class AuthError(Exception):
    def __init__(self, status: int, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status, self.message, self.retry_after = status, message, retry_after


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def verify_password(pw: str, hashed: str | None) -> bool:
    """Always spends one Argon2 verification, so unknown emails cost the same as wrong passwords."""
    return _hasher.verify(pw, hashed or _DUMMY) and hashed is not None


def password_problem(pw: str, email: str = "") -> str | None:
    if len(pw) < 10 or len(pw) > 128:
        return "Password must be 10 to 128 characters."
    classes = sum(bool(re.search(p, pw)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^\w\s]|_"))
    if classes < 3:
        return "Use at least three of: lower case, upper case, digits, symbols."
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in pw.lower():
        return "Password must not contain your email name."
    return None


def make_token(secret: str, sub: str, typ: str, minutes: float, **claims) -> str:
    now = int(time.time())
    body = {"sub": sub, "typ": typ, "iat": now, "exp": now + int(minutes * 60), **claims}
    return jwt.encode(body, secret, algorithm=ALGO)


def read_token(secret: str, token: str, typ: str) -> dict:
    try:
        body = jwt.decode(token, secret, algorithms=[ALGO], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        raise AuthError(401, "Session expired or invalid. Sign in again.") from None
    if body.get("typ") != typ:
        raise AuthError(401, "Session expired or invalid. Sign in again.")
    return body


def new_otp() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def otp_hash(secret: str, user_id: str, code: str) -> str:
    return hmac.new(secret.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_ok(secret: str | None, code: str) -> bool:
    # TODO(security-pass): remember the last accepted time-step to stop code replay.
    return bool(secret) and code.isdigit() and pyotp.TOTP(secret).verify(code, valid_window=1)


def totp_enrolment(secret: str, email: str) -> dict:
    uri = pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="KYCBOT")
    return {"secret": secret, "otpauth_uri": uri, "qr": segno.make(uri).svg_data_uri(scale=5)}


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def refresh_hash(secret: str, token: str) -> str:
    """Only this keyed hash is stored; a database leak yields no usable refresh token."""
    return hmac.new(secret.encode(), b"refresh:" + token.encode(), hashlib.sha256).hexdigest()
