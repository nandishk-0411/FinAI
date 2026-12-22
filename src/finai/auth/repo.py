"""User persistence behind a protocol. SQLite today; a Supabase Postgres repo can replace it."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from finai.db import Database
from finai.ids import letters_only_id

Role = Literal["owner", "officer", "manager"]
StaffLevel = Literal["junior_reviewer", "credit_officer", "auditor"]
STAFF_LEVELS = ("junior_reviewer", "credit_officer", "auditor")


@dataclass(frozen=True)
class User:
    id: str
    email: str
    full_name: str
    password_hash: str
    role: Role
    organization: str
    phone: str | None
    email_verified: bool
    totp_secret: str | None
    totp_enabled: bool
    created_at: str
    staff_level: str | None = None
    branch: str | None = None
    is_active: bool = True

    def public(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
            "organization": self.organization,
            "staff_level": self.staff_level,
            "branch": self.branch,
            "is_active": self.is_active,
            "phone": self.phone,
            "email_verified": self.email_verified,
            "totp_enabled": self.totp_enabled,
            "member_since": self.created_at,
        }


class DuplicateEmail(Exception):
    pass


class UserRepository(Protocol):
    def create(
        self,
        email: str,
        full_name: str,
        password_hash: str,
        role: Role,
        org: str,
        phone: str | None,
        staff_level: str | None = None,
        branch: str | None = None,
    ) -> User: ...
    def list_staff(self) -> list[User]: ...
    def update_staff(
        self, user_id: str, staff_level: str | None, is_active: bool | None
    ) -> None: ...
    def create_invite(
        self, code: str, branch: str | None, staff_level: str, created_by: str, expires_at: str
    ) -> None: ...
    def get_invite(self, code: str) -> dict | None: ...
    def list_invites(self) -> list[dict]: ...
    def use_invite(self, code: str, user_id: str) -> bool: ...
    def revoke_invite(self, code: str) -> bool: ...
    def by_id(self, user_id: str) -> User | None: ...
    def google_linked(self, user_id: str) -> bool: ...
    def by_email(self, email: str) -> User | None: ...
    def update_profile(self, user_id: str, full_name: str, org: str, phone: str | None) -> None: ...
    def set_password_hash(self, user_id: str, password_hash: str) -> None: ...
    def set_totp(self, user_id: str, secret: str | None, enabled: bool) -> None: ...
    def mark_email_verified(self, user_id: str) -> None: ...
    def put_otp(self, user_id: str, code_hash: str, expires_at: str) -> None: ...
    def get_otp(self, user_id: str) -> tuple[str, str, int] | None: ...
    def bump_otp_attempts(self, user_id: str) -> None: ...
    def drop_otp(self, user_id: str) -> None: ...
    def tx(self, name: str): ...
    def session_create(
        self, user_id: str, family_id: str, token_hash: str, expires_at: str
    ) -> str: ...
    def session_by_hash(self, token_hash: str) -> dict | None: ...
    def session_by_id(self, sid: str) -> dict | None: ...
    def session_rotate(self, old_id: str, new_id: str) -> None: ...
    def session_revoke(self, sid: str) -> None: ...
    def session_revoke_family(self, family_id: str) -> None: ...
    def session_revoke_user(self, user_id: str, keep_sid: str | None = None) -> None: ...


def _user(r) -> User | None:
    if r is None:
        return None
    d = dict(r)
    for k in ("email_verified", "totp_enabled", "is_active"):
        d[k] = bool(d[k])
    return User(**d)


class SqliteUserRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(
        self, email, full_name, password_hash, role, org, phone, staff_level=None, branch=None
    ):
        uid, now = letters_only_id(), datetime.now(UTC).isoformat()
        try:
            self.db.run(
                "INSERT INTO users(id,email,full_name,password_hash,role,organization,phone,"
                "staff_level,branch,is_active,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    uid,
                    email,
                    full_name,
                    password_hash,
                    role,
                    org,
                    phone,
                    staff_level,
                    branch,
                    True,
                    now,
                ),
            )
        except Exception as e:
            if "UNIQUE" in str(e) or "unique" in str(e):
                raise DuplicateEmail from None
            raise
        return self.by_id(uid)  # type: ignore[return-value]

    def _one(self, col: str, val: str) -> User | None:
        rows = self.db.run(f"SELECT * FROM users WHERE {col}=?", (val,))  # col is internal
        return _user(rows[0]) if rows else None

    def by_id(self, user_id):
        return self._one("id", user_id)

    def by_email(self, email):
        return self._one("email", email)

    def google_linked(self, user_id):
        return bool(
            self.db.run("SELECT subject FROM google_identities WHERE user_id=?", (user_id,))
        )

    def update_profile(self, user_id, full_name, org, phone):
        self.db.run(
            "UPDATE users SET full_name=?, organization=?, phone=? WHERE id=?",
            (full_name, org, phone, user_id),
        )

    def set_password_hash(self, user_id, password_hash):
        self.db.run("UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id))

    def set_totp(self, user_id, secret, enabled):
        self.db.run(
            "UPDATE users SET totp_secret=?, totp_enabled=? WHERE id=?",
            (secret, bool(enabled), user_id),
        )

    def mark_email_verified(self, user_id):
        self.db.run("UPDATE users SET email_verified=? WHERE id=?", (True, user_id))

    def list_staff(self):
        rows = self.db.run("SELECT * FROM users WHERE role='officer' ORDER BY created_at")
        return [_user(r) for r in rows]

    def update_staff(self, user_id, staff_level, is_active):
        if staff_level is not None:
            self.db.run("UPDATE users SET staff_level=? WHERE id=?", (staff_level, user_id))
        if is_active is not None:
            self.db.run("UPDATE users SET is_active=? WHERE id=?", (bool(is_active), user_id))

    # -- officer invite codes ------------------------------------------------------------
    def create_invite(self, code, branch, staff_level, created_by, expires_at):
        self.db.run(
            "INSERT INTO officer_invite_codes(code,branch,staff_level,created_by,expires_at,"
            "created_at) VALUES(?,?,?,?,?,?)",
            (code, branch, staff_level, created_by, expires_at, datetime.now(UTC).isoformat()),
        )

    def get_invite(self, code):
        rows = self.db.run("SELECT * FROM officer_invite_codes WHERE code=?", (code,))
        return dict(rows[0]) if rows else None

    def list_invites(self):
        rows = self.db.run("SELECT * FROM officer_invite_codes ORDER BY created_at DESC")
        return [dict(r) for r in rows]

    def use_invite(self, code, user_id):
        """Single use: the UPDATE only matches a code that is still unused, unrevoked, unexpired."""
        now = datetime.now(UTC).isoformat()
        self.db.run(
            "UPDATE officer_invite_codes SET used_by=? WHERE code=? AND used_by IS NULL "
            "AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > ?)",
            (user_id, code, now),
        )
        row = self.get_invite(code)
        return bool(row and row["used_by"] == user_id)

    def revoke_invite(self, code):
        row = self.get_invite(code)
        if not row or row["used_by"] or row["revoked_at"]:
            return False
        self.db.run(
            "UPDATE officer_invite_codes SET revoked_at=? WHERE code=?",
            (datetime.now(UTC).isoformat(), code),
        )
        return True

    # -- email OTP -----------------------------------------------------------------------
    def put_otp(self, user_id, code_hash, expires_at):
        self.db.run("DELETE FROM email_otp_codes WHERE user_id=?", (user_id,))
        self.db.run(
            "INSERT INTO email_otp_codes(id,user_id,code_hash,expires_at,attempts) "
            "VALUES(?,?,?,?,0)",
            (letters_only_id(), user_id, code_hash, expires_at),
        )

    def get_otp(self, user_id):
        r = self.db.run(
            "SELECT * FROM email_otp_codes WHERE user_id=? AND used_at IS NULL "
            "ORDER BY expires_at DESC",
            (user_id,),
        )
        return (r[0]["code_hash"], r[0]["expires_at"], r[0]["attempts"]) if r else None

    def bump_otp_attempts(self, user_id):
        self.db.run(
            "UPDATE email_otp_codes SET attempts=attempts+1 WHERE user_id=? AND used_at IS NULL",
            (user_id,),
        )

    def drop_otp(self, user_id):
        self.db.run(
            "UPDATE email_otp_codes SET used_at=? WHERE user_id=? AND used_at IS NULL",
            (datetime.now(UTC).isoformat(), user_id),
        )

    def tx(self, name):
        return self.db.tx(name)

    # -- refresh sessions (only the hash of the refresh token is stored) -------------------
    def session_create(self, user_id, family_id, token_hash, expires_at):
        sid = letters_only_id()
        self.db.run(
            "INSERT INTO auth_sessions(id,user_id,family_id,token_hash,created_at,expires_at) "
            "VALUES(?,?,?,?,?,?)",
            (sid, user_id, family_id, token_hash, datetime.now(UTC).isoformat(), expires_at),
        )
        return sid

    def _session(self, col, val):
        rows = self.db.run(f"SELECT * FROM auth_sessions WHERE {col}=?", (val,))  # col is internal
        return dict(rows[0]) if rows else None

    def session_by_hash(self, token_hash):
        return self._session("token_hash", token_hash)

    def session_by_id(self, sid):
        return self._session("id", sid)

    def session_rotate(self, old_id, new_id):
        self.db.run(
            "UPDATE auth_sessions SET revoked_at=?, replaced_by=? WHERE id=?",
            (datetime.now(UTC).isoformat(), new_id, old_id),
        )

    def session_revoke(self, sid):
        self.db.run(
            "UPDATE auth_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
            (datetime.now(UTC).isoformat(), sid),
        )

    def session_revoke_family(self, family_id):
        self.db.run(
            "UPDATE auth_sessions SET revoked_at=? WHERE family_id=? AND revoked_at IS NULL",
            (datetime.now(UTC).isoformat(), family_id),
        )

    def session_revoke_user(self, user_id, keep_sid=None):
        self.db.run(
            "UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL "
            "AND id<>?",
            (datetime.now(UTC).isoformat(), user_id, keep_sid or ""),
        )
