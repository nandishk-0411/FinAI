"""Environment settings. A `.env` at the repo root is read once and never overrides real env."""

import base64
import json
import os
import re
import secrets
import tempfile
import warnings
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).parents[2]
DEV_OFFICER_INVITE = "OFFICER-INVITE-DEV"  # honoured only when FINAI_DEMO_MODE=1


def load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def _flag(name: str) -> bool:
    return os.environ.get(name, "0") == "1"


def _local_secret(path: Path) -> str | None:
    """A signing key kept beside the local database so restarts and `--reload` keep sessions.

    Local development only: the file is gitignored, written owner-only, and never used on Vercel
    (its filesystem is per-instance and erased on cold start, so there the env var is required).
    """
    try:
        if path.is_file():
            if secret := path.read_text(encoding="utf-8").strip():
                return secret
        path.parent.mkdir(parents=True, exist_ok=True)
        secret = secrets.token_urlsafe(48)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(secret)
        return secret
    except FileExistsError:  # two workers starting at once: the other one won, read its key
        return path.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


@dataclass
class Settings:
    db_path: str = ":memory:"
    demo_mode: bool = False
    email_otp: bool = False
    officer_invite: str | None = None  # None: officer self-registration is closed
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(48))
    secret_source: str = "random"  # env | file | random; only "random" ends sessions on restart
    jwt_minutes: int = 15
    refresh_days: int = 7
    original_view: bool = False  # ADR-0020: audited human viewer for synthetic originals
    storage_backend: str = "local"
    uploads_dir: Path = ROOT / "data" / "uploads"
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_bucket: str = "pannadesk-documents"
    google_only: bool = False
    google_publishable_key: str = ""
    google_site_url: str = ""
    google_manager_emails: str = ""
    google_allowed_origins: str = ""  # exact https origins that may start Google sign-in
    database_url: str = ""  # Supabase Postgres connection string; empty = local SQLite (offline)
    seed_demo: bool = False
    seed_demo_cases: bool = True
    require_persistence: bool = False
    seed_password: str = ""
    direct_upload_max: int = 4 * 1024 * 1024  # safe direct serverless upload
    signed_upload_max: int = 10 * 1024 * 1024  # via a signed Supabase upload URL
    decision_backend: str = ""  # sample | jev | clef | claude | local ("" = claude if a key is set)
    anthropic_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    live_tasks: str = ""  # comma list of reply,investigate,partner; "" = all three
    decision_url: str = ""
    decision_key: str = ""
    presidio: bool = False
    ocr_enabled: bool = False
    ai_pipeline: bool = False  # FINAI_AI_PIPELINE: enqueue uploads for the AI worker
    real_kyc_allowed: bool = False  # FINAI_REAL_KYC_ALLOWED: required for anything but demo data
    agentic_supervisor: bool = False  # FINAI_AGENTIC: supervisor + auto-assignment (on from env)
    ai_external: bool = False  # FINAI_AI_EXTERNAL: allow sanitised evidence to leave this machine
    ocr_engine: str = "auto"  # auto | rapidocr | tesseract
    ocr_langs: str = "en"  # comma list: en,hi,gu (hi/gu need Tesseract language packs)
    max_pages: int = 30
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@kycbot.invalid"

    @property
    def use_supabase(self) -> bool:
        """Dev/production with a real project; unset means offline SQLite + local vault."""
        return bool(self.supabase_url and self.supabase_key)

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        e = os.environ.get
        demo = _flag("FINAI_DEMO_MODE")
        # Deployed functions have a read-only bundle; /tmp is writable but instance-local.
        data_dir = Path(tempfile.gettempdir()) / "finai" if _flag("VERCEL") else ROOT / "data"
        # A random per-process secret signs everyone out on restart and breaks multi-worker runs.
        extra: dict = {}
        if e("FINAI_JWT_SECRET"):
            extra = {"jwt_secret": e("FINAI_JWT_SECRET"), "secret_source": "env"}
        elif not _flag("VERCEL") and (kept := _local_secret(data_dir / ".jwt_secret")):
            extra = {"jwt_secret": kept, "secret_source": "file"}
        if not extra:
            warnings.warn(
                "FINAI_JWT_SECRET is not set: using a random per-process secret, so sessions end "
                "on every restart and fail across workers. Set it from a secret manager.",
                RuntimeWarning,
                stacklevel=2,
            )
        return cls(
            db_path=e("FINAI_DB_PATH", str(data_dir / "finai.db")),
            demo_mode=demo,
            email_otp=_flag("FINAI_EMAIL_OTP"),
            officer_invite=e("FINAI_OFFICER_INVITE") or (DEV_OFFICER_INVITE if demo else None),
            jwt_minutes=int(e("FINAI_JWT_MINUTES", "15")),
            refresh_days=int(e("FINAI_REFRESH_DAYS", "7")),
            original_view=_flag("FINAI_ORIGINAL_VIEW"),
            storage_backend=e("STORAGE_BACKEND")
            or ("supabase" if e("SUPABASE_URL") and e("SUPABASE_SERVICE_ROLE_KEY") else "local"),
            uploads_dir=Path(e("FINAI_UPLOADS_DIR", str(data_dir / "uploads"))),
            supabase_url=e("SUPABASE_URL", ""),
            supabase_key=e("SUPABASE_SERVICE_ROLE_KEY", ""),
            supabase_bucket=e("SUPABASE_STORAGE_BUCKET", "pannadesk-documents"),
            database_url=e("SUPABASE_DB_URL", "") if e("SUPABASE_URL") else "",
            google_only=_flag("FINAI_GOOGLE_ONLY"),
            google_publishable_key=e("SUPABASE_PUBLISHABLE_KEY", ""),
            google_site_url=e("FINAI_GOOGLE_SITE_URL", ""),
            google_manager_emails=e("FINAI_GOOGLE_MANAGER_EMAILS", ""),
            google_allowed_origins=e("FINAI_GOOGLE_ALLOWED_ORIGINS", ""),
            seed_demo=_flag("FINAI_SEED_DEMO"),
            seed_demo_cases=e("FINAI_SEED_DEMO_CASES", "1") == "1",
            # Production never silently degrades to SQLite or instance-local files.
            require_persistence=_flag("FINAI_REQUIRE_PERSISTENCE")
            or os.environ.get("VERCEL_ENV") == "production",
            seed_password=e("FINAI_SEED_PASSWORD", ""),
            direct_upload_max=int(e("FINAI_DIRECT_UPLOAD_MAX_MB", "4")) * 1024 * 1024,
            decision_backend=e("FINAI_DECISION_BACKEND", ""),
            anthropic_key=e("ANTHROPIC_API_KEY", ""),
            claude_model=e("FINAI_CLAUDE_MODEL", "claude-sonnet-5-5"),
            live_tasks=e("FINAI_LIVE_TASKS", ""),
            decision_url=e("FINAI_DECISION_URL", ""),
            decision_key=e("FINAI_DECISION_KEY", ""),
            presidio=_flag("FINAI_PRESIDIO"),
            ocr_enabled=_flag("FINAI_OCR"),
            ai_pipeline=_flag("FINAI_AI_PIPELINE"),
            real_kyc_allowed=_flag("FINAI_REAL_KYC_ALLOWED"),
            agentic_supervisor=e("FINAI_AGENTIC", "1") == "1",
            ai_external=_flag("FINAI_AI_EXTERNAL"),
            ocr_engine=e("FINAI_OCR_ENGINE", "auto"),
            ocr_langs=e("FINAI_OCR_LANGS", "en"),
            max_pages=int(e("FINAI_MAX_PAGES", "30")),
            smtp_host=e("SMTP_HOST", ""),
            smtp_port=int(e("SMTP_PORT", "587")),
            smtp_user=e("SMTP_USER", ""),
            smtp_password=e("SMTP_PASSWORD", ""),
            smtp_from=e("SMTP_FROM", "no-reply@kycbot.invalid"),
            **extra,
        )


def mixed_projects(cfg: "Settings") -> str | None:
    """The Supabase address, database address and service key must belong to one project. Pasting
    one production value into a preview would otherwise join the two. Names the settings that
    disagree, never a value; a format that does not show its project is not judged."""

    def of_key(key: str) -> str | None:
        try:  # older service keys are tokens that name their project; nothing is trusted from it
            part = key.split(".")[1]
            data = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            return data.get("ref") if isinstance(data, dict) else None
        except (IndexError, ValueError):
            return None

    url = re.match(r"https://([a-z0-9]{20})\.supabase\.co", cfg.supabase_url or "")
    db = re.search(r"(?:postgres\.|@db\.)([a-z0-9]{20})\b", cfg.database_url or "")
    refs = {
        "SUPABASE_URL": url and url[1],
        "SUPABASE_DB_URL": db and db[1],
        "SUPABASE_SERVICE_ROLE_KEY": of_key(cfg.supabase_key or ""),
    }
    known = {k: v for k, v in refs.items() if v}
    return ", ".join(sorted(known)) if len(set(known.values())) > 1 else None


DEMO_BANNER = (
    "DEMO ONLY: upload synthetic documents only. Real personal or business KYC data must not be "
    "used here."
)
