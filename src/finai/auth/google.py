"""Supabase Google OAuth (server-side PKCE) and allocation of KYCBOT roles.

Google proves identity, never authorization. The app issues its existing short-lived
access token and rotating HttpOnly refresh cookie; Supabase tokens stay server-side.
"""

import base64
import hashlib
import secrets
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from finai.auth import security as sec
from finai.auth.repo import DuplicateEmail
from finai.auth.security import AuthError

FLOW = "kycbot_google_flow"
CALLBACK = "/api/auth/google/callback"


class GoogleStart(BaseModel):
    role: Literal["owner", "officer", "manager"]
    organization: str = Field(default="", max_length=120)
    invite_code: str = Field(default="", max_length=100)


def manager_emails(cfg):
    return {e.strip().lower() for e in cfg.google_manager_emails.split(",") if e.strip()}


def origin_of(value):
    """scheme://host[:port] for a bare https origin, else None (no path, query or userinfo)."""
    try:
        u = urlsplit((value or "").strip())
        bare = not (u.path.strip("/") or u.query or u.fragment or u.username or u.password)
        if u.scheme == "https" and u.hostname and bare:
            return f"https://{u.netloc.lower()}"
    except ValueError:
        pass
    return None


def allowed_origins(cfg):
    """The only origins that may begin or finish a Google sign-in: the site URL plus the
    explicit FINAI_GOOGLE_ALLOWED_ORIGINS list. Request Host headers never add to it."""
    raw = [cfg.google_site_url, *cfg.google_allowed_origins.split(",")]
    return {o for o in (origin_of(v) for v in raw) if o}


def validated_google(user):
    """Only Google identity claims supplied by the verified Supabase Auth API qualify."""
    email = str(user.get("email") or "").strip().lower()
    subject = str(user.get("id") or "")
    if not email or not subject or not user.get("email_confirmed_at"):
        raise AuthError(403, "Google did not confirm your email.")
    if user.get("app_metadata", {}).get("provider") != "google":
        raise AuthError(403, "This sign-in is not from Google.")
    identity = next(
        (
            i.get("identity_data", {})
            for i in (user.get("identities") or [])
            if i.get("provider") == "google"
            and i.get("identity_data", {}).get("email_verified") is True
            and str(i.get("identity_data", {}).get("email", "")).lower() == email
        ),
        None,
    )
    if identity is None:
        raise AuthError(403, "Google did not confirm your email.")
    name = str(identity.get("full_name") or identity.get("name") or email.split("@")[0])
    return subject, email, name.strip()[:100] or "Google user"


def provision(cfg, db, auth, identity, intent):
    subject, email, name = identity
    role = intent["role"]
    allowed_managers = manager_emails(cfg)
    # One transaction serializes first-account creation and invite consumption across instances.
    with db.tx("google-onboarding"):
        rows = db.run("SELECT user_id FROM google_identities WHERE subject=?", (subject,))
        if rows:
            u = auth.users.by_id(rows[0]["user_id"])
            if not u or not u.is_active or u.email != email or u.role != role:
                raise AuthError(403, "This Google account cannot access the selected portal.")
            if u.role == "manager" and email not in allowed_managers:
                raise AuthError(403, "Manager access is not authorized.")
            return u
        if auth.users.by_email(email):
            raise AuthError(409, "This email belongs to an existing account. Contact your manager.")
        level = branch = invite = None
        org = intent["organization"].strip()
        if email in allowed_managers and role != "manager":
            raise AuthError(403, "Use the Manager sign-in for this Google account.")
        if role == "manager":
            if email not in allowed_managers:
                raise AuthError(403, "Manager access is not authorized.")
            org = "KYCBOT"
        elif role == "officer":
            invite = intent["invite_code"].strip()
            row = auth.users.get_invite(invite) if invite else None
            now = datetime.now(UTC).isoformat()
            if (
                not row
                or row["used_by"]
                or row["revoked_at"]
                or (row["expires_at"] and row["expires_at"] <= now)
            ):
                raise AuthError(403, "A valid manager invitation is required.")
            level, branch = row["staff_level"], row["branch"]
            org = branch or "Bank"
        elif not org:
            raise AuthError(422, "Enter your business name before your first sign-in.")
        try:
            u = auth.users.create(
                email,
                name,
                sec.hash_password(secrets.token_urlsafe(48)),
                role,
                org,
                None,
                level,
                branch,
            )
        except DuplicateEmail:
            raise AuthError(409, "An account with this email already exists.") from None
        if invite and not auth.users.use_invite(invite, u.id):
            raise AuthError(403, "This invitation is no longer available.")
        auth.users.mark_email_verified(u.id)
        db.run("INSERT INTO google_identities(subject,user_id) VALUES(?,?)", (subject, u.id))
        return auth.users.by_id(u.id)


def register_google(app, cfg, db, auth, finish, per_ip, csrf):
    def ready():
        site = urlsplit(cfg.google_site_url)
        project = urlsplit(cfg.supabase_url)
        if not (
            cfg.google_only
            and db.is_pg
            and cfg.google_publishable_key
            and cfg.secret_source == "env"
            and site.scheme == "https"
            and site.netloc
            and site.path in ("", "/")
            and not site.query
            and not site.fragment
            and project.scheme == "https"
            and project.hostname
            and project.hostname.endswith(".supabase.co")
        ):
            raise AuthError(503, "Google sign-in is being configured. Please try again later.")

    @app.post("/api/auth/google/start", dependencies=[Depends(per_ip), Depends(csrf)])
    def start(body: GoogleStart, request: Request, response: Response):
        ready()
        allowed = allowed_origins(cfg)
        sent = request.headers.get("origin")
        origin = origin_of(sent) if sent else origin_of(cfg.google_site_url)
        if origin is None or origin not in allowed:
            raise AuthError(403, "Google sign-in is not enabled for this address.")
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        challenge = challenge.decode().rstrip("=")
        state = sec.make_token(
            cfg.jwt_secret, verifier, "google_pkce", 10, origin=origin, **body.model_dump()
        )
        response.set_cookie(
            FLOW,
            state,
            max_age=600,
            httponly=True,
            secure=True,
            samesite="lax",
            path=CALLBACK,
        )
        response.headers["Cache-Control"] = "no-store"
        params = urlencode(
            {
                "provider": "google",
                "redirect_to": origin + CALLBACK,
                "code_challenge": challenge,
                "code_challenge_method": "s256",
                "prompt": "select_account",
            }
        )
        return {"url": cfg.supabase_url.rstrip("/") + "/auth/v1/authorize?" + params}

    @app.get(CALLBACK, dependencies=[Depends(per_ip)])
    def callback(request: Request, code: str = ""):
        role = "owner"
        result = None
        problem = ""
        try:
            ready()
            state = sec.read_token(cfg.jwt_secret, request.cookies.get(FLOW, ""), "google_pkce")
            role = state["role"]
            if state.get("origin") not in allowed_origins(cfg):
                raise AuthError(403, "Google sign-in is not enabled for this address.")
            if role not in ("owner", "officer", "manager") or not code:
                raise AuthError(400, "Google sign-in was cancelled. Please try again.")
            base = cfg.supabase_url.rstrip("/") + "/auth/v1"
            headers = {"apikey": cfg.google_publishable_key}
            with httpx.Client(timeout=12, follow_redirects=False) as client:
                token = client.post(
                    base + "/token",
                    params={"grant_type": "pkce"},
                    headers=headers,
                    json={"auth_code": code, "code_verifier": state["sub"]},
                )
                token.raise_for_status()
                access = token.json()["access_token"]
                identity = client.get(
                    base + "/user", headers={**headers, "Authorization": f"Bearer {access}"}
                )
                identity.raise_for_status()
                verified = validated_google(identity.json())
            u = provision(cfg, db, auth, verified, state)
            result = auth._session(u)
        except AuthError as exc:
            problem = exc.message
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            problem = "Google sign-in could not be confirmed. Please try again."
        # No tokens or identity details in redirects; the browser boots via existing refresh flow.
        location = (
            "/" if result else ("/?" + urlencode({"auth_error": problem}) + f"#/signin/{role}")
        )
        response = RedirectResponse(location, status_code=303)
        response.delete_cookie(FLOW, path=CALLBACK, secure=True, httponly=True, samesite="lax")
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        if result:
            finish(result, request, response)
        return response
