"""User persistence behind a protocol. SQLite today; a Supabase Postgres repo can replace it."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from finai.db import Database

Role = Literal["client", "officer"]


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

    def public(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
            "organization": self.organization,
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
    ) -> User: ...
    def by_id(self, user_id: str) -> User | None: ...
    def by_email(self, email: str) -> User | None: ...
    def update_profile(self, user_id: str, full_name: str, org: str, phone: str | None) -> None: ...
    def set_password_hash(self, user_id: str, password_hash: str) -> None: ...
    def set_totp(self, user_id: str, secret: str | None, enabled: bool) -> None: ...
    def mark_email_verified(self, user_id: str) -> None: ...
    def put_otp(self, user_id: str, code_hash: str, expires_at: str) -> None: ...
    def get_otp(self, user_id: str) -> tuple[str, str, int] | None: ...
    def bump_otp_attempts(self, user_id: str) -> None: ...
    def drop_otp(self, user_id: str) -> None: ...


def _user(r) -> User | None:
    if r is None:
        return None
    d = dict(r)
    d["email_verified"], d["totp_enabled"] = bool(d["email_verified"]), bool(d["totp_enabled"])
    return User(**d)


class SqliteUserRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(self, email, full_name, password_hash, role, org, phone):
        uid, now = uuid.uuid4().hex, datetime.now(UTC).isoformat()
        try:
            self.db.run(
                "INSERT INTO users(id,email,full_name,password_hash,role,organization,phone,"
                "created_at) VALUES(?,?,?,?,?,?,?,?)",
                (uid, email, full_name, password_hash, role, org, phone, now),
            )
        except Exception as e:
            if "UNIQUE" in str(e):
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
            (secret, int(enabled), user_id),
        )

    def mark_email_verified(self, user_id):
        self.db.run("UPDATE users SET email_verified=1 WHERE id=?", (user_id,))

    def put_otp(self, user_id, code_hash, expires_at):
        self.db.run(
            "INSERT OR REPLACE INTO otp_codes(user_id,code_hash,expires_at,attempts) "
            "VALUES(?,?,?,0)",
            (user_id, code_hash, expires_at),
        )

    def get_otp(self, user_id):
        r = self.db.run("SELECT * FROM otp_codes WHERE user_id=?", (user_id,))
        return (r[0]["code_hash"], r[0]["expires_at"], r[0]["attempts"]) if r else None

    def bump_otp_attempts(self, user_id):
        self.db.run("UPDATE otp_codes SET attempts=attempts+1 WHERE user_id=?", (user_id,))

    def drop_otp(self, user_id):
        self.db.run("DELETE FROM otp_codes WHERE user_id=?", (user_id,))
