"""Sign up, sign in, optional email OTP and TOTP, profile and 2FA management.

Sign-in is a short state machine: the password check yields either a session token or an MFA
challenge token listing the steps still owed (`email_otp`, then `totp`). Each `verify` call
clears one step. Failed sign-ins are throttled per email (5 per 15 minutes) and every auth call
per client IP (see the API layer). TODO(security-pass): add CSRF and HTTPS-only cookie transport
if tokens move out of the Authorization header.
"""

import hmac
from datetime import UTC, datetime, timedelta

from email_validator import EmailNotValidError, validate_email

from finai.auth import security as sec
from finai.auth.mail import Mailer
from finai.auth.repo import DuplicateEmail, User, UserRepository
from finai.auth.security import AuthError
from finai.config import Settings

OTP_MINUTES, OTP_MAX_ATTEMPTS = 10, 5
BAD_LOGIN = "Invalid email or password."
LOGIN_FAILS, LOGIN_WINDOW_S = 5, 15 * 60


def _clean(v: str | None, label: str, maxlen: int, required: bool = True) -> str | None:
    v = (v or "").strip()
    if required and not v:
        raise AuthError(422, f"{label} is required.")
    if len(v) > maxlen:
        raise AuthError(422, f"{label} is too long.")
    return v or None


class AuthService:
    def __init__(self, cfg: Settings, users: UserRepository, mailer: Mailer):
        self.cfg, self.users, self.mailer = cfg, users, mailer
        self.fails = sec.Throttle(LOGIN_FAILS, LOGIN_WINDOW_S)

    def config(self) -> dict:
        return {
            "demo_mode": self.cfg.demo_mode,
            "email_otp": self.cfg.email_otp,
            "officer_registration": bool(self.cfg.officer_invite),
            "otp_dev_note": self.mailer.dev_note if self.cfg.email_otp else None,
        }

    # -- sessions ---------------------------------------------------------------------------
    def _session(self, u: User) -> dict:
        tok = sec.make_token(self.cfg.jwt_secret, u.id, "access", self.cfg.jwt_minutes, role=u.role)
        return {
            "step": "ok",
            "token": tok,
            "expires_in": self.cfg.jwt_minutes * 60,
            "user": u.public(),
        }

    def user_from_token(self, token: str) -> User:
        body = sec.read_token(self.cfg.jwt_secret, token, "access")
        u = self.users.by_id(body["sub"])
        if u is None or u.role != body.get("role"):
            raise AuthError(401, "Session expired or invalid. Sign in again.")
        return u

    def _next(self, u: User, need: list[str]) -> dict:
        if not need:
            return self._session(u)
        if need[0] == "email_otp":
            self._send_otp(u)
        challenge = sec.make_token(self.cfg.jwt_secret, u.id, "mfa", OTP_MINUTES, need=need)
        out = {"step": need[0], "challenge": challenge}
        if need[0] == "email_otp":
            out["dev_note"] = self.mailer.dev_note
        return out

    # -- email OTP --------------------------------------------------------------------------
    def _send_otp(self, u: User) -> None:
        code = sec.new_otp()
        exp = (datetime.now(UTC) + timedelta(minutes=OTP_MINUTES)).isoformat()
        self.users.put_otp(u.id, sec.otp_hash(self.cfg.jwt_secret, u.id, code), exp)
        self.mailer.send(
            u.email, "Your KYCBOT verification code", f"Code: {code} (valid {OTP_MINUTES} minutes)"
        )

    def _check_otp(self, u: User, code: str) -> None:
        row = self.users.get_otp(u.id)
        bad = AuthError(400, "Incorrect or expired code.")
        if row is None:
            raise bad
        digest, expires, attempts = row
        if attempts >= OTP_MAX_ATTEMPTS or datetime.fromisoformat(expires) < datetime.now(UTC):
            self.users.drop_otp(u.id)
            raise AuthError(400, "Code expired. Request a new one.")
        if not hmac.compare_digest(digest, sec.otp_hash(self.cfg.jwt_secret, u.id, code)):
            self.users.bump_otp_attempts(u.id)
            raise bad
        self.users.drop_otp(u.id)  # single use
        self.users.mark_email_verified(u.id)

    # -- public flows -----------------------------------------------------------------------
    def register(self, *, full_name, email, password, account_type, organization, phone, invite):
        name = _clean(full_name, "Full name", 100)
        org = _clean(organization, "Organization or branch", 120)
        phone = _clean(phone, "Phone", 20, required=False)
        try:
            email = validate_email(email, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            raise AuthError(422, "Enter a valid email address.") from None
        if (problem := sec.password_problem(password, email)) is not None:
            raise AuthError(422, problem)
        role = "officer" if account_type == "officer" else "client"
        if role == "officer":
            want = self.cfg.officer_invite
            if not want or not hmac.compare_digest((invite or "").encode(), want.encode()):
                raise AuthError(403, "A valid invite code is required for Bank Officer accounts.")
        try:
            u = self.users.create(email, name, sec.hash_password(password), role, org, phone)  # type: ignore[arg-type]
        except DuplicateEmail:
            raise AuthError(409, "An account with this email already exists.") from None
        return self._next(u, ["email_otp"] if self.cfg.email_otp else [])

    def login(self, email: str, password: str) -> dict:
        key = (email or "").strip().lower()
        if self.fails.blocked(key):
            raise AuthError(429, "Too many failed sign-ins. Try again in 15 minutes.")
        u = self.users.by_email(key)
        if not sec.verify_password(password or "", u.password_hash if u else None) or u is None:
            self.fails.hit(key)
            raise AuthError(401, BAD_LOGIN)
        self.fails.clear(key)
        need = (["email_otp"] if self.cfg.email_otp else []) + (["totp"] if u.totp_enabled else [])
        return self._next(u, need)

    def verify(self, challenge: str, code: str) -> dict:
        body = sec.read_token(self.cfg.jwt_secret, challenge, "mfa")
        u, need = self.users.by_id(body["sub"]), list(body["need"])
        if u is None or not need:
            raise AuthError(401, "Sign in again.")
        code = (code or "").strip()
        if need[0] == "email_otp":
            self._check_otp(u, code)
        elif not sec.totp_ok(u.totp_secret, code):
            raise AuthError(400, "Incorrect authenticator code.")
        u = self.users.by_id(u.id)  # type: ignore[assignment]
        return self._next(u, need[1:])  # type: ignore[arg-type]

    def resend(self, challenge: str) -> dict:
        body = sec.read_token(self.cfg.jwt_secret, challenge, "mfa")
        u = self.users.by_id(body["sub"])
        if u is None or not body["need"] or body["need"][0] != "email_otp":
            raise AuthError(400, "No email code is pending.")
        self._send_otp(u)
        return {"sent": True, "dev_note": self.mailer.dev_note}

    # -- signed-in profile ------------------------------------------------------------------
    def update_profile(self, u: User, full_name, organization, phone) -> User:
        self.users.update_profile(
            u.id,
            _clean(full_name, "Full name", 100),  # type: ignore[arg-type]
            _clean(organization, "Organization or branch", 120),  # type: ignore[arg-type]
            _clean(phone, "Phone", 20, required=False),
        )
        return self.users.by_id(u.id)  # type: ignore[return-value]

    def change_password(self, u: User, current: str, new: str) -> None:
        if not sec.verify_password(current, u.password_hash):
            raise AuthError(400, "Current password is incorrect.")
        if (problem := sec.password_problem(new, u.email)) is not None:
            raise AuthError(422, problem)
        if new == current:
            raise AuthError(422, "Choose a password different from the current one.")
        # TODO(security-pass): revoke existing tokens (token version) after a password change.
        self.users.set_password_hash(u.id, sec.hash_password(new))

    def totp_setup(self, u: User) -> dict:
        if u.totp_enabled:
            raise AuthError(409, "Authenticator 2FA is already enabled.")
        secret = sec.new_totp_secret()
        # TODO(security-pass): encrypt TOTP secrets at rest.
        self.users.set_totp(u.id, secret, False)
        return sec.totp_enrolment(secret, u.email)

    def totp_enable(self, u: User, code: str) -> None:
        if u.totp_enabled or not u.totp_secret:
            raise AuthError(409, "Start setup first.")
        if not sec.totp_ok(u.totp_secret, (code or "").strip()):
            raise AuthError(400, "Incorrect authenticator code.")
        self.users.set_totp(u.id, u.totp_secret, True)

    def totp_disable(self, u: User, password: str, code: str) -> None:
        if not u.totp_enabled:
            raise AuthError(409, "Authenticator 2FA is not enabled.")
        if not sec.verify_password(password, u.password_hash):
            raise AuthError(400, "Password is incorrect.")
        if not sec.totp_ok(u.totp_secret, (code or "").strip()):
            raise AuthError(400, "Incorrect authenticator code.")
        self.users.set_totp(u.id, None, False)
