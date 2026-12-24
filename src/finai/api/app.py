"""FastAPI bridge over the real pipeline: JWT auth, role-checked routes, persisted packets."""

import hashlib
import os
import tempfile
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from finai.agent1.cli import NoSupportedFiles
from finai.agent1.ocr_reader import DoclingOcrBackend, OcrBackend
from finai.agent1.redact import AADHAAR, GSTIN, PAN
from finai.api.citation import citation_snippet
from finai.api.seed import seed_synthetic
from finai.api.store import (
    DecisionStore,
    DocumentIndex,
    PacketRecord,
    PacketStore,
    SqliteDecisionStore,
    SqlitePacketStore,
)
from finai.api.views import client_view, officer_summary, officer_view
from finai.auth import AuthError, AuthService, Mailer, SqliteUserRepository, User, make_mailer
from finai.config import DEMO_BANNER, Settings, mixed_projects
from finai.db import Database, make_database
from finai.gates import GateError, business_pans_of, output_gate
from finai.pipeline import run_pipeline
from finai.ratelimit import LIMITS, SharedLimiter
from finai.storage import DocumentStorage, StorageError, make_storage, safe_filename

ALLOWED = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".json"}
MAX_FILES, MAX_BYTES = 20, 10 * 1024 * 1024


class RegisterIn(BaseModel):
    full_name: str
    email: str
    password: str
    account_type: Literal["owner", "client", "officer"] = "owner"
    organization: str
    phone: str | None = None
    invite_code: str | None = None


class LoginIn(BaseModel):
    email: str
    password: str


class VerifyIn(BaseModel):
    challenge: str
    code: str


class ChallengeIn(BaseModel):
    challenge: str


class ProfileIn(BaseModel):
    full_name: str
    organization: str
    phone: str | None = None


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


class TotpEnableIn(BaseModel):
    code: str


class ToggleIn(BaseModel):
    enable: bool
    code: str
    password: str = ""


class TotpDisableIn(BaseModel):
    password: str
    code: str


REASON_MIN = 10  # maker-checker rule; the UI enforces the same minimum


class DecisionIn(BaseModel):
    decision: Literal["APPROVE", "REQUEST_RESCAN", "ESCALATE_HARD_FAIL"]
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def _reason_long_enough(cls, v: str) -> str:
        v = v.strip()
        if len(v) < REASON_MIN:
            raise ValueError(f"Give a reason of at least {REASON_MIN} characters.")
        return v


def _looks_real(name: str, data: bytes) -> bool:
    """Text uploads only: a PAN/GSTIN that is not a SYNT* demo id, or an Aadhaar-shaped number."""
    if Path(name).suffix.lower() not in (".txt", ".json"):
        return False
    text = data.decode("utf-8", "ignore")
    pans = [m.group() for m in PAN.finditer(text)] + GSTIN.findall(text)
    return any(not p.startswith("SYNT") for p in pans) or bool(AADHAAR.search(text))


class BuiltFiles(StaticFiles):
    """The built page's scripts, styles, fonts and pictures. Vite puts a fingerprint of the content
    in each name, so a file never changes and may be kept for good, by the browser and by Vercel's
    network. Without this every visit fetched all of them through the Python server, and a first
    visitor had to wait for several sleeping copies of it to start."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):  # never an error page
            response.headers["Cache-Control"] = (
                "public, max-age=31536000, s-maxage=31536000, immutable"
            )
        return response


def create_app(
    *,
    settings: Settings | None = None,
    db: Database | None = None,
    mailer: Mailer | None = None,
    storage: DocumentStorage | None = None,
    packets: PacketStore | None = None,
    decisions: DecisionStore | None = None,
    ocr: OcrBackend | None = None,
    workspace: Path | None = None,
    seed: bool = False,
    frontend_dir: Path | None = None,
    forecaster=None,  # deprecated and ignored: forecasting was removed (docs/loan-deprecation.md)
    **pipeline_kw,
) -> FastAPI:
    root = workspace or Path(tempfile.mkdtemp(prefix="finai-"))
    cfg = settings or Settings(uploads_dir=root / "uploads")
    if cfg.require_persistence and not (
        cfg.use_supabase and cfg.database_url and cfg.storage_backend == "supabase"
    ):
        raise RuntimeError("Persistent mode requires Supabase database and private storage.")
    if mixed := mixed_projects(cfg):
        raise RuntimeError(f"These settings point at different Supabase projects: {mixed}.")
    db = db or (make_database(cfg))
    auth = AuthService(cfg, SqliteUserRepository(db), mailer or make_mailer(cfg))
    storage = storage or make_storage(cfg)
    if cfg.require_persistence and (not db.is_pg or storage.backend != "supabase"):
        raise RuntimeError("Persistent mode cannot use local database or storage.")
    packets, decisions = packets or SqlitePacketStore(db), decisions or SqliteDecisionStore(db)
    docs = DocumentIndex(db)
    if seed:
        seed_synthetic(packets, root, ocr=ocr, **pipeline_kw)
    app = FastAPI(title="KYCBOT bridge")
    app.add_middleware(  # the Vite dev/preview UI only; it normally uses its same-origin proxy
        CORSMiddleware,
        allow_origin_regex=r"^http://(127\.0\.0\.1|localhost):(5173|4173)$",
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(AuthError)
    def _auth_error(_, e: AuthError):
        from fastapi.responses import JSONResponse

        headers = {"Retry-After": str(e.retry_after)} if e.retry_after else None
        return JSONResponse({"detail": e.message}, status_code=e.status, headers=headers)

    COOKIE = "kycbot_rt"

    def finish(result: dict, request: Request, response: Response) -> dict:
        """Move the refresh token into an HttpOnly cookie; the browser JS never sees it."""
        result = dict(result)
        raw = result.pop("_refresh", None)
        if raw:
            https = (
                request.url.scheme == "https"
                or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
            )
            response.set_cookie(
                COOKIE,
                raw,
                max_age=cfg.refresh_days * 86400,
                httponly=True,
                secure=https,
                samesite="strict",
                path="/api/auth",
            )
        response.headers["Cache-Control"] = "no-store"
        return result

    def csrf(request: Request) -> None:
        """Cookie-authenticated calls need a custom header (forces a CORS preflight) and a
        same-origin Origin, on top of SameSite=Strict."""
        if request.headers.get("x-kycbot-csrf") != "1":
            raise HTTPException(403, "Missing CSRF header.")
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1] != request.headers.get("host", ""):
            raise HTTPException(403, "Cross-site request blocked.")

    def bearer(authorization: str | None) -> str:
        scheme, _, token = (authorization or "").partition(" ")
        return token if scheme.lower() == "bearer" else ""

    def who(authorization: Annotated[str | None, Header()] = None) -> User:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Sign in required.")
        return auth.user_from_token(token)

    def role(r: str):
        def dep(user: User = Depends(who)) -> User:
            if user.role != r:
                raise HTTPException(403, f"{r} role required.")
            return user

        return dep

    limiter = SharedLimiter(db, cfg.jwt_secret)  # counters shared by every instance (ratelimit.py)

    def client_ip(request: Request) -> str:
        """Real client address. Behind Vercel the socket peer is a proxy, so every visitor would
        share one bucket; Vercel sets x-vercel-forwarded-for itself and overwrites any client value.
        Nowhere else is a forwarding header trusted, because anyone could send it."""
        if os.environ.get("VERCEL"):
            fwd = request.headers.get("x-vercel-forwarded-for", "").split(",")[0].strip()
            if fwd:
                return fwd
        return request.client.host if request.client else "unknown"

    def enforce(bucket: str, ident: str) -> None:
        v = limiter.hit(bucket, ident, *LIMITS[bucket])
        if not v.allowed:
            raise AuthError(
                429,
                "Too many requests. Slow down and try again shortly.",
                retry_after=v.retry_after,
            )

    def per_ip(request: Request) -> None:  # sign-up, sign-in, OTP, Google: per client address
        ip = client_ip(request)
        enforce("ceiling", ip)
        enforce("signin", ip)

    def refresh_limit(request: Request) -> None:
        """Own budgets: page loads and refreshes never starve sign-in. The address budget is the
        real cap; the per-cookie budget only keeps one session fair, so inventing cookies buys
        nothing."""
        ip = client_ip(request)
        enforce("ceiling", ip)
        enforce("refresh_ip", ip)
        raw = request.cookies.get(COOKIE)
        if raw:
            enforce("refresh_session", raw)

    def user_limit(bucket: str):
        """For signed-in users: a budget per account, whatever address they come from."""

        def dep(user: User = Depends(who)) -> None:
            enforce(bucket, user.id)

        return dep

    def legacy_only() -> None:
        """The first-release packet routes are not scoped by assignment, so they are off whenever
        the Google-only application flow is in use. Nothing in the web app calls them."""
        if cfg.google_only:
            raise HTTPException(404, "Not found.")

    def rec_of(packet_id: str) -> PacketRecord:
        rec = packets.get(packet_id)
        if rec is None:
            raise HTTPException(404, "Unknown packet.")
        return rec

    def own(packet_id: str, user: User) -> PacketRecord:
        rec = rec_of(packet_id)
        if rec.owner != user.id:
            raise HTTPException(404, "Unknown packet.")  # never reveal another user's packet id
        return rec

    def out(payload, *scopes):
        """Outbound gate for every client and officer payload (ADR-0012); fails closed."""
        data = payload.model_dump() if hasattr(payload, "model_dump") else payload
        try:
            return output_gate(data, business_pans_of(*scopes))
        except GateError:
            raise HTTPException(500, "Response withheld by the output gate.") from None

    def source_dir(rec: PacketRecord) -> Path | None:
        if rec.folder is not None:
            return rec.folder
        names = docs.names(rec.packet_id)
        if not names:
            return None
        try:
            return storage.materialize(rec.owner, rec.packet_id, names, root / "cache")
        except StorageError:
            return None

    # -- KYCBOT (applications, agents, chat, manager console) ---------------------------
    from finai import egress
    from finai.agents.decision import make_decider

    egress.bind_policy(lambda: cfg.ai_external)
    from finai.api import pd
    from finai.applications import ApplicationService
    from finai.audit import AuditLog
    from finai.mcp_client import McpGateway
    from finai.mcp_server import KycbotTools, TraceStore
    from finai.memory import CaseMemory

    audit = AuditLog(db)
    if ocr is None and cfg.ocr_enabled:
        from finai.agent1.ocr_reader import DoclingOcrBackend

        ocr = DoclingOcrBackend()
    svc = ApplicationService(
        cfg, db, storage, audit, CaseMemory(db, cfg.presidio), make_decider(cfg), ocr=ocr
    )
    from finai.ai.jobs import JobQueue

    svc.ai_queue = JobQueue(db)
    traces = TraceStore(db)
    tools = KycbotTools(packets, apps=svc, traces=traces)
    svc.gateway = McpGateway(tools)
    pd.register(
        app,
        who=who,
        role=role,
        svc=svc,
        auth=auth,
        audit=audit,
        traces=traces,
        tools=tools,
        user_limit=user_limit,
    )
    from finai.api.case_routes import register_cases

    register_cases(
        app, who=who, role=role, svc=svc, audit=audit, queue=svc.ai_queue, user_limit=user_limit
    )
    app.state.svc, app.state.audit, app.state.auth = svc, audit, auth
    from finai.api.ops_routes import register_agentic

    register_agentic(app, who=who, role=role, svc=svc, auth=auth, audit=audit)
    if cfg.seed_demo and not cfg.google_only:
        from finai.api.seed import seed_demo

        seed_demo(cfg, auth, svc)

    # The Vercel build compiles the existing Vite portal; API-only dev is unchanged.
    if frontend_dir is not None and (frontend_dir / "assets").is_dir():
        app.mount("/assets", BuiltFiles(directory=frontend_dir / "assets"), name="assets")

    # -- public ---------------------------------------------------------------------------
    @app.get("/")
    def home():
        if frontend_dir is not None and (frontend_dir / "index.html").is_file():
            # Read the file instead of FileResponse: its ETag is mtime+size, and on Vercel the
            # mtime is fixed, so a new build with same-length asset names kept the old page cached.
            html = (frontend_dir / "index.html").read_bytes()
            return Response(html, media_type="text/html", headers={"Cache-Control": "no-store"})
        return {"service": "KYCBOT API", "docs": "/docs", "ui": "Run the Vite app in web/."}

    @app.get("/api/health")
    def health():
        try:
            db.run("SELECT 1 AS ok")
            db_ok = True
        except Exception:
            db_ok = False
        return {
            "ok": db_ok,
            "database": {"kind": "supabase" if db.is_pg else "local", "connected": db_ok},
            "storage": {
                "kind": storage.backend,
                "bucket": cfg.supabase_bucket if storage.backend == "supabase" else None,
            },
            "ai_mode": svc.flags()["ai_mode"],
            # False means a restart signs everyone out: set FINAI_JWT_SECRET (or run locally).
            "sessions": {"survive_restart": cfg.secret_source != "random"},
        }

    @app.get("/api/ready")
    def ready(response: Response):
        """For uptime checks: 503 when people cannot work. A missing reader is reported, because
        files are still accepted and wait for it. No names, counts or addresses."""
        reader = "not_used"
        try:
            db.run("SELECT 1 AS ok")
            db_ok = True
            if cfg.ai_pipeline:
                cut = (datetime.now(UTC) - timedelta(seconds=90)).isoformat()
                seen = db.run("SELECT 1 AS x FROM worker_heartbeats WHERE last_seen>=?", (cut,))
                reader = "running" if seen else "not_running"
        except Exception:
            db_ok = False
        response.status_code = 200 if db_ok else 503
        response.headers["Cache-Control"] = "no-store"
        return {"ready": db_ok, "database": db_ok, "document_reader": reader}

    @app.get("/api/auth/config")
    def auth_config():
        return {**auth.config(), "banner": DEMO_BANNER}

    from finai.auth.google import register_google

    register_google(app, cfg, db, auth, finish, per_ip, csrf)

    @app.post("/api/auth/register", dependencies=[Depends(per_ip)])
    def register(b: RegisterIn, request: Request, response: Response):
        return finish(
            auth.register(
                full_name=b.full_name,
                email=b.email,
                password=b.password,
                account_type=b.account_type,
                organization=b.organization,
                phone=b.phone,
                invite=b.invite_code,
            ),
            request,
            response,
        )

    @app.post("/api/auth/login", dependencies=[Depends(per_ip)])
    def login(b: LoginIn, request: Request, response: Response):
        return finish(auth.login(b.email, b.password), request, response)

    @app.post("/api/auth/verify", dependencies=[Depends(per_ip)])
    def verify(b: VerifyIn, request: Request, response: Response):
        return finish(auth.verify(b.challenge, b.code), request, response)

    @app.post("/api/auth/verify-otp", dependencies=[Depends(per_ip)])
    def verify_otp(b: VerifyIn, request: Request, response: Response):
        return finish(auth.verify(b.challenge, b.code), request, response)

    @app.post("/api/auth/refresh", dependencies=[Depends(refresh_limit), Depends(csrf)])
    def refresh(request: Request, response: Response):
        try:
            return finish(auth.refresh(request.cookies.get(COOKIE)), request, response)
        except AuthError as e:
            if e.status == 401:
                response.delete_cookie(COOKIE, path="/api/auth")
            raise

    @app.post("/api/auth/logout", dependencies=[Depends(csrf)])
    def logout(
        request: Request,
        response: Response,
        authorization: Annotated[str | None, Header()] = None,
    ):
        auth.logout(request.cookies.get(COOKIE), bearer(authorization) or None)
        response.delete_cookie(COOKIE, path="/api/auth")
        response.headers["Cache-Control"] = "no-store"
        return {"signed_out": True}

    @app.post("/api/auth/change-password")
    def change_pw(
        b: PasswordIn,
        u: User = Depends(who),
        authorization: Annotated[str | None, Header()] = None,
    ):
        auth.change_password(
            u, b.current_password, b.new_password, auth.sid_of(bearer(authorization))
        )
        return {"changed": True}

    @app.post("/api/auth/2fa/setup")
    def setup_2fa(u: User = Depends(who)):
        return auth.totp_setup(u)

    @app.post("/api/auth/2fa/toggle")
    def toggle_2fa(b: ToggleIn, u: User = Depends(who)):
        return auth.totp_toggle(u, b.enable, b.code, b.password)

    @app.post("/api/auth/resend-otp", dependencies=[Depends(per_ip)])
    def resend(b: ChallengeIn):
        return auth.resend(b.challenge)

    # -- profile (any signed-in user) -------------------------------------------------------
    def svc_files_saved(u: User) -> int:
        rows = db.run("SELECT COUNT(*) AS n FROM documents WHERE owner_user_id=?", (u.id,))
        return int(rows[0]["n"])

    def profile_of(u: User) -> dict:
        n = svc_files_saved(u)
        return {**u.public(), "packets_uploaded": len(packets.for_owner(u.id)), "files_saved": n}

    @app.get("/api/profile")
    def profile(u: User = Depends(who)):
        return profile_of(u)

    @app.get("/api/auth/profile")
    def profile_alias(u: User = Depends(who)):
        return profile_of(u)

    @app.put("/api/auth/profile")
    def profile_put(b: ProfileIn, u: User = Depends(who)):
        return profile_of(auth.update_profile(u, b.full_name, b.organization, b.phone))

    @app.patch("/api/profile")
    def profile_update(b: ProfileIn, u: User = Depends(who)):
        return profile_of(auth.update_profile(u, b.full_name, b.organization, b.phone))

    @app.post("/api/profile/password")
    def password(
        b: PasswordIn,
        u: User = Depends(who),
        authorization: Annotated[str | None, Header()] = None,
    ):
        auth.change_password(
            u, b.current_password, b.new_password, auth.sid_of(bearer(authorization))
        )
        return {"changed": True}

    @app.post("/api/profile/2fa/setup")
    def totp_setup(u: User = Depends(who)):
        return auth.totp_setup(u)

    @app.post("/api/profile/2fa/enable")
    def totp_enable(b: TotpEnableIn, u: User = Depends(who)):
        auth.totp_enable(u, b.code)
        return {"totp_enabled": True}

    @app.post("/api/profile/2fa/disable")
    def totp_disable(b: TotpDisableIn, u: User = Depends(who)):
        auth.totp_disable(u, b.password, b.code)
        return {"totp_enabled": False}

    # -- client ---------------------------------------------------------------------------
    @app.post("/api/client/packets", dependencies=[Depends(legacy_only)])
    def upload(
        files: Annotated[list[UploadFile], File()],
        demo_ack: Annotated[bool, Form()],
        eval_date: Annotated[date | None, Form()] = None,
        user: User = Depends(role("owner")),
    ):
        if not demo_ack:
            raise HTTPException(400, f"Confirm the files are synthetic. {DEMO_BANNER}")
        if not 1 <= len(files) <= MAX_FILES:
            raise HTTPException(400, f"Upload 1 to {MAX_FILES} files.")
        pid = f"PKT-{uuid.uuid4().hex[:8]}"
        folder = root / "in" / pid
        folder.mkdir(parents=True)
        blobs: dict[str, bytes] = {}
        for f in files:
            raw = f.filename or ""
            if Path(raw).suffix.lower() not in ALLOWED:
                raise HTTPException(
                    400,
                    f"{safe_filename(raw)[:50]}: type not accepted (use PDF, PNG, JPG, TXT, JSON)",
                )
            data = f.file.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise HTTPException(413, f"{safe_filename(raw)[:50]} is over 10 MB.")
            name = safe_filename(raw)
            n = 1
            while name in blobs:  # two uploads that sanitise to one name must not overwrite
                n += 1
                stem, dot, ext = safe_filename(raw).rpartition(".")
                name = f"{stem}_{n}.{ext}" if dot else f"{name}_{n}"
            if _looks_real(name, data):
                raise HTTPException(422, f"Looks like real personal data. {DEMO_BANNER}")
            blobs[name] = data
            (folder / name).write_bytes(data)
        ev = eval_date or date.today()
        try:
            result = run_pipeline(folder, ev, root / "out" / pid, ocr=ocr, **pipeline_kw)
        except NoSupportedFiles:
            raise HTTPException(
                422,
                "None of these files could be read. Scanned PDFs and images need the OCR engine "
                "(pip install 'finai[ocr]'); text, JSON and text-layer PDFs work without it.",
            ) from None
        except Exception as e:
            raise HTTPException(422, f"Could not process the files ({type(e).__name__}).") from None
        try:
            for name, data in blobs.items():
                key = storage.put(user.id, pid, name, data)
                docs.add(
                    pid,
                    user.id,
                    name,
                    len(data),
                    hashlib.sha256(data).hexdigest(),
                    storage.backend,
                    key,
                )
        except StorageError as e:
            raise HTTPException(503, str(e)) from None
        rec = PacketRecord(pid, user.id, ev.isoformat(), result, None, "", user.full_name)
        packets.put(rec)
        return out(client_view(rec, [], docs.names(pid)))

    @app.get("/api/client/packets", dependencies=[Depends(legacy_only)])
    def client_list(user: User = Depends(role("owner"))):
        return out(
            [
                client_view(r, decisions.list(r.packet_id), docs.names(r.packet_id))
                for r in packets.for_owner(user.id)
            ]
        )

    @app.get("/api/client/packets/{packet_id}", dependencies=[Depends(legacy_only)])
    def client_packet(packet_id: str, user: User = Depends(role("owner"))):
        rec = own(packet_id, user)
        return out(client_view(rec, decisions.list(packet_id), docs.names(packet_id)))

    @app.get(
        "/api/client/packets/{packet_id}/files/{filename}", dependencies=[Depends(legacy_only)]
    )
    def client_file(packet_id: str, filename: str, user: User = Depends(role("owner"))):
        """Server-proxied download: the bucket (if any) is never exposed to the browser."""
        own(packet_id, user)
        if filename not in docs.names(packet_id):
            raise HTTPException(404, "Unknown document.")
        try:
            data = storage.get(user.id, packet_id, filename)
        except StorageError:
            raise HTTPException(404, "Document not available.") from None
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    # -- officer --------------------------------------------------------------------------
    @app.get("/api/officer/packets", dependencies=[Depends(legacy_only)])
    def officer_list(_: User = Depends(role("officer"))):
        return out([officer_summary(r, decisions.list(r.packet_id)) for r in packets.all()])

    @app.get("/api/officer/packets/{packet_id}", dependencies=[Depends(legacy_only)])
    def officer_packet(packet_id: str, _: User = Depends(role("officer"))):
        rec = rec_of(packet_id)
        view = officer_view(rec, decisions.list(packet_id))
        return out(view, view["documents"])

    @app.get("/api/officer/packets/{packet_id}/citation", dependencies=[Depends(legacy_only)])
    def citation(
        packet_id: str,
        source_file: str,
        page: int = 1,
        line: int | None = None,
        json_pointer: str | None = None,
        _: User = Depends(role("officer")),
    ):
        rec = rec_of(packet_id)
        folder = source_dir(rec)
        if folder is None:
            raise HTTPException(404, "No source files for this packet.")
        try:
            snip = citation_snippet(folder, source_file, page, line, json_pointer)
        except GateError as e:
            raise HTTPException(422, str(e)) from None
        return out(snip, [d.model_dump() for d in rec.result.packet.documents])

    @app.get("/api/officer/packets/{packet_id}/forecast")
    @app.get("/api/officer/forecasts")
    def forecast_gone(packet_id: str = ""):
        """Deprecated: loan/credit forecasting is not part of the KYC product (410 Gone)."""
        raise HTTPException(410, "Forecasting was removed from KYCBOT.")

    @app.post("/api/officer/packets/{packet_id}/decision", dependencies=[Depends(legacy_only)])
    def decide(packet_id: str, body: DecisionIn, user: User = Depends(role("officer"))):
        rec = rec_of(packet_id)
        if not body.reason.strip():
            raise HTTPException(422, "A reason is required.")
        if body.decision == "APPROVE" and rec.result.brief.overall == "HARD_FAIL":
            raise HTTPException(409, "A HARD_FAIL cannot be approved; escalate or request rescan.")
        d = decisions.append(packet_id, body.decision, body.reason.strip(), user.full_name)
        return out(d.__dict__)

    return app


def default_app(*, frontend_dir: Path | None = None) -> FastAPI:
    """uvicorn finai.api.app:default_app --factory"""
    cfg = Settings.from_env()
    seed = os.environ.get("FINAI_SEED_SYNTHETIC", "1") == "1"  # on by default in dev only
    return create_app(settings=cfg, ocr=DoclingOcrBackend(), seed=seed, frontend_dir=frontend_dir)
