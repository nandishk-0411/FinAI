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
from finai.auth.repo import STAFF_LEVELS, DuplicateEmail, User, UserRepository
from finai.auth.security import AuthError
from finai.config import Settings
from finai.ids import invite_code, letters_only_id

OTP_MINUTES, OTP_MAX_ATTEMPTS = 10, 5
BAD_LOGIN = "Invalid email or password."
LOGIN_FAILS, LOGIN_WINDOW_S = 5, 15 * 60
ROTATION_GRACE_S = 10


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
            "google_only": self.cfg.google_only,
            "email_otp": self.cfg.email_otp,
            "officer_registration": True,  # needs a manager-issued code (or the dev env code)
            "otp_dev_note": self.mailer.dev_note if self.cfg.email_otp else None,
        }

    def require_legacy(self) -> None:
        if self.cfg.google_only:
            raise AuthError(403, "Sign in with Google. Password authentication is disabled.")

    def google_allowed(self, u: User) -> bool:
        if not self.cfg.google_only:
            return True
        managers = {e.strip().lower() for e in self.cfg.google_manager_emails.split(",")}
        return self.users.google_linked(u.id) and (u.role != "manager" or u.email in managers)

    # -- sessions ---------------------------------------------------------------------------
    def _issue(self, u: User, family: str | None = None) -> tuple[dict, str, str]:
        """New refresh session (hash stored) plus a short-lived access token bound to it."""
        raw = sec.new_refresh_token()
        exp = (datetime.now(UTC) + timedelta(days=self.cfg.refresh_days)).isoformat()
        fam = family or letters_only_id()
        sid = self.users.session_create(u.id, fam, sec.refresh_hash(self.cfg.jwt_secret, raw), exp)
        tok = sec.make_token(
            self.cfg.jwt_secret, u.id, "access", self.cfg.jwt_minutes, role=u.role, sid=sid
        )
        out = {
            "step": "ok",
            "token": tok,
            "expires_in": self.cfg.jwt_minutes * 60,
            "user": u.public(),
        }
        return out, raw, sid

    def _session(self, u: User) -> dict:
        out, raw, _ = self._issue(u)
        return {**out, "_refresh": raw}  # the API layer moves this into an HttpOnly cookie

    def sid_of(self, token: str) -> str | None:
        return sec.read_token(self.cfg.jwt_secret, token, "access").get("sid")

    def user_from_token(self, token: str) -> User:
        body = sec.read_token(self.cfg.jwt_secret, token, "access")
        u = self.users.by_id(body["sub"])
        if u is None or u.role != body.get("role") or not u.is_active or not self.google_allowed(u):
            raise AuthError(401, "Session expired or invalid. Sign in again.")
        if body.get("sid"):  # logout, password change and suspension revoke the session
            row = self.users.session_by_id(body["sid"])
            if row is None or row["revoked_at"] or row["user_id"] != u.id:
                raise AuthError(401, "Session expired or invalid. Sign in again.")
        return u

    def refresh(self, raw: str | None) -> dict:
        """Rotate the refresh token. A token used twice means it was copied: kill the family."""
        gone = AuthError(401, "Session expired. Sign in again.")
        if not raw:
            raise gone
        row = self.users.session_by_hash(sec.refresh_hash(self.cfg.jwt_secret, raw))
        if row is None:
            raise gone
        failure: AuthError | None = None
        with self.users.tx(f"refresh:{row['family_id']}"):
            row = self.users.session_by_id(row["id"])
            now = datetime.now(UTC)
            u = self.users.by_id(row["user_id"])
            if row["revoked_at"]:
                rotated = row["replaced_by"] and datetime.fromisoformat(row["revoked_at"])
                if rotated and (now - rotated).total_seconds() < ROTATION_GRACE_S:
                    # two tabs refreshed at once: the other tab won; this one just retries
                    failure = AuthError(409, "Session is refreshing. Try again.")
                else:
                    self.users.session_revoke_family(row["family_id"])  # reuse: kill the family
                    failure = gone
            elif datetime.fromisoformat(row["expires_at"]) <= now:
                failure = gone
            elif u is None or not u.is_active or not self.google_allowed(u):
                self.users.session_revoke_family(row["family_id"])
                failure = gone
            else:
                out, new_raw, new_sid = self._issue(u, row["family_id"])
                self.users.session_rotate(row["id"], new_sid)
        if failure:  # raised after the block, so the revocation above is committed, not rolled back
            raise failure
        return {**out, "_refresh": new_raw}

    def logout(self, raw: str | None, access: str | None = None) -> None:
        if raw:
            row = self.users.session_by_hash(sec.refresh_hash(self.cfg.jwt_secret, raw))
            if row:
                self.users.session_revoke_family(row["family_id"])
        if access:
            try:
                sid = self.sid_of(access)
            except AuthError:
                sid = None
            row = self.users.session_by_id(sid) if sid else None
            if row:
                self.users.session_revoke_family(row["family_id"])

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
        self.require_legacy()
        name = _clean(full_name, "Full name", 100)
        org = _clean(organization, "Organization or branch", 120)
        phone = _clean(phone, "Phone", 20, required=False)
        try:
            email = validate_email(email, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            raise AuthError(422, "Enter a valid email address.") from None
        if (problem := sec.password_problem(password, email)) is not None:
            raise AuthError(422, problem)
        role = "officer" if account_type == "officer" else "owner"  # "client" is the legacy name
        level = branch = table_code = None
        if role == "officer":
            invite = (invite or "").strip()
            want = self.cfg.officer_invite
            if want and hmac.compare_digest(invite.encode(), want.encode()):
                level = "credit_officer"  # the static env code: dev and bootstrap only
            else:
                row = self.users.get_invite(invite) if invite else None
                now = datetime.now(UTC).isoformat()
                if (
                    not row
                    or row["used_by"]
                    or row["revoked_at"]
                    or (row["expires_at"] and row["expires_at"] <= now)
                ):
                    raise AuthError(
                        403, "A valid invite code is required for Bank Officer accounts."
                    )
                table_code, level, branch = invite, row["staff_level"], row["branch"]
        # Account creation and single-use invite consumption commit together or not at all, and
        # the advisory lock makes that hold across serverless instances.
        with self.users.tx(f"invite:{table_code or email}"):
            try:
                u = self.users.create(
                    email,
                    name,
                    sec.hash_password(password),
                    role,
                    org,
                    phone,
                    level,
                    branch,  # type: ignore[arg-type]
                )
            except DuplicateEmail:
                raise AuthError(409, "An account with this email already exists.") from None
            if table_code and not self.users.use_invite(table_code, u.id):
                raise AuthError(403, "A valid invite code is required for Bank Officer accounts.")
        return self._next(u, ["email_otp"] if self.cfg.email_otp else [])

    def login(self, email: str, password: str) -> dict:
        self.require_legacy()
        key = (email or "").strip().lower()
        if self.fails.blocked(key):
            raise AuthError(429, "Too many failed sign-ins. Try again in 15 minutes.")
        u = self.users.by_email(key)
        if not sec.verify_password(password or "", u.password_hash if u else None) or u is None:
            self.fails.hit(key)
            raise AuthError(401, BAD_LOGIN)
        self.fails.clear(key)
        if not u.is_active:
            raise AuthError(403, "This account is suspended. Contact your branch manager.")
        need = (["email_otp"] if self.cfg.email_otp else []) + (["totp"] if u.totp_enabled else [])
        return self._next(u, need)

    def verify(self, challenge: str, code: str) -> dict:
        self.require_legacy()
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
        self.require_legacy()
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

    def change_password(self, u: User, current: str, new: str, keep_sid: str | None = None) -> None:
        self.require_legacy()
        if not sec.verify_password(current, u.password_hash):
            raise AuthError(400, "Current password is incorrect.")
        if (problem := sec.password_problem(new, u.email)) is not None:
            raise AuthError(422, problem)
        if new == current:
            raise AuthError(422, "Choose a password different from the current one.")
        self.users.set_password_hash(u.id, sec.hash_password(new))
        self.users.session_revoke_user(u.id, keep_sid)

    def totp_setup(self, u: User) -> dict:
        self.require_legacy()
        if u.totp_enabled:
            raise AuthError(409, "Authenticator 2FA is already enabled.")
        secret = sec.new_totp_secret()
        # TODO(security-pass): encrypt TOTP secrets at rest.
        self.users.set_totp(u.id, secret, False)
        return sec.totp_enrolment(secret, u.email)

    def totp_enable(self, u: User, code: str) -> None:
        self.require_legacy()
        if u.totp_enabled or not u.totp_secret:
            raise AuthError(409, "Start setup first.")
        if not sec.totp_ok(u.totp_secret, (code or "").strip()):
            raise AuthError(400, "Incorrect authenticator code.")
        self.users.set_totp(u.id, u.totp_secret, True)

    def totp_toggle(self, u: User, enable: bool, code: str, password: str = "") -> dict:
        if enable:
            self.totp_enable(u, code)
        else:
            self.totp_disable(u, password, code)
        return {"totp_enabled": enable}

    # -- manager console: invite codes and staff ---------------------------------------------
    def create_invite_code(self, manager: User, branch: str, staff_level: str, days: int) -> dict:
        if staff_level not in STAFF_LEVELS:
            raise AuthError(422, f"staff_level must be one of {', '.join(STAFF_LEVELS)}.")
        if not 1 <= days <= 30:
            raise AuthError(422, "Expiry must be 1 to 30 days.")
        code = invite_code()
        exp = (datetime.now(UTC) + timedelta(days=days)).isoformat()
        self.users.create_invite(code, (branch or "").strip() or None, staff_level, manager.id, exp)
        return {"code": code, "branch": branch, "staff_level": staff_level, "expires_at": exp}

    def list_invite_codes(self) -> list[dict]:
        now = datetime.now(UTC).isoformat()
        out = []
        for r in self.users.list_invites():
            state = (
                "used"
                if r["used_by"]
                else "revoked"
                if r["revoked_at"]
                else "expired"
                if r["expires_at"] and r["expires_at"] <= now
                else "active"
            )
            out.append({**r, "state": state})
        return out

    def revoke_invite_code(self, code: str) -> None:
        if not self.users.revoke_invite(code):
            raise AuthError(404, "No active code with that value.")

    def update_staff(self, manager: User, user_id: str, staff_level, is_active) -> User:
        target = self.users.by_id(user_id)
        if target is None or target.role != "officer":
            raise AuthError(404, "Unknown staff account.")
        if target.id == manager.id:
            raise AuthError(409, "Managers cannot change their own account here.")
        if staff_level is not None and staff_level not in STAFF_LEVELS:
            raise AuthError(422, f"staff_level must be one of {', '.join(STAFF_LEVELS)}.")
        self.users.update_staff(user_id, staff_level, is_active)
        if is_active is False:
            self.users.session_revoke_user(user_id)
        return self.users.by_id(user_id)  # type: ignore[return-value]

    def totp_disable(self, u: User, password: str, code: str) -> None:
        self.require_legacy()
        if not u.totp_enabled:
            raise AuthError(409, "Authenticator 2FA is not enabled.")
        if not sec.verify_password(password, u.password_hash):
            raise AuthError(400, "Password is incorrect.")
        if not sec.totp_ok(u.totp_secret, (code or "").strip()):
            raise AuthError(400, "Incorrect authenticator code.")
        self.users.set_totp(u.id, None, False)
