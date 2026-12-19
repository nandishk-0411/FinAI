"""Environment settings. A `.env` at the repo root is read once and never overrides real env."""

import os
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


@dataclass
class Settings:
    db_path: str = ":memory:"
    demo_mode: bool = False
    email_otp: bool = False
    officer_invite: str | None = None  # None: officer self-registration is closed
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(48))
    jwt_minutes: int = 30
    storage_backend: str = "local"
    uploads_dir: Path = ROOT / "data" / "uploads"
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_bucket: str = "documents"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@kycbot.invalid"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        e = os.environ.get
        demo = _flag("FINAI_DEMO_MODE")
        # Deployed functions have a read-only bundle; /tmp is writable but instance-local.
        data_dir = Path(tempfile.gettempdir()) / "finai" if _flag("VERCEL") else ROOT / "data"
        # A random per-process secret signs everyone out on restart and breaks multi-worker runs.
        extra = {"jwt_secret": e("FINAI_JWT_SECRET")} if e("FINAI_JWT_SECRET") else {}
        if not extra and not demo:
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
            jwt_minutes=int(e("FINAI_JWT_MINUTES", "30")),
            storage_backend=e("STORAGE_BACKEND", "local"),
            uploads_dir=Path(e("FINAI_UPLOADS_DIR", str(data_dir / "uploads"))),
            supabase_url=e("SUPABASE_URL", ""),
            supabase_key=e("SUPABASE_SERVICE_ROLE_KEY", ""),
            supabase_bucket=e("SUPABASE_STORAGE_BUCKET", "documents"),
            smtp_host=e("SMTP_HOST", ""),
            smtp_port=int(e("SMTP_PORT", "587")),
            smtp_user=e("SMTP_USER", ""),
            smtp_password=e("SMTP_PASSWORD", ""),
            smtp_from=e("SMTP_FROM", "no-reply@kycbot.invalid"),
            **extra,
        )


DEMO_BANNER = (
    "DEMO ONLY: upload synthetic documents only. Real personal or business KYC data must not be "
    "used here."
)
