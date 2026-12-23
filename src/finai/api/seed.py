"""Optional dev preload: run the six synthetic fixture packets through the pipeline at startup."""

from datetime import date
from pathlib import Path

from finai.api.store import PacketRecord, PacketStore
from finai.pipeline import run_pipeline

FIXTURES = Path(__file__).parents[3] / "data" / "synthetic_packets"
SEED_EVAL_DATE = date(2026, 12, 15)  # matches data/mock_registry.json as_of
NAMES = {
    "packet_01_clean": "01 Clean packet",
    "packet_02_minor_typo": "02 Minor typo",
    "packet_03_expired_license": "03 Expired licence",
    "packet_04_bad_gstin_checksum": "04 Bad GSTIN checksum",
    "packet_05_name_conflict_missing_doc": "05 Name conflict, missing document",
    "packet_06_pii_and_unreadable": "06 PII and unreadable page",
}


def seed_synthetic(
    packets: PacketStore, out_root: Path, *, ocr=None, fixtures: Path = FIXTURES, **kw
) -> int:
    n = 0
    for folder in sorted(p for p in fixtures.iterdir() if p.is_dir()):
        result = run_pipeline(folder, SEED_EVAL_DATE, out_root / "out" / folder.name, ocr=ocr, **kw)
        packets.put(
            PacketRecord(
                folder.name,
                "SEED-FIXTURE",
                SEED_EVAL_DATE.isoformat(),
                result,
                folder,
                NAMES.get(folder.name, folder.name),
                "Preloaded fixture",
            )
        )
        n += 1
    return n


APPS = Path(__file__).parents[3] / "data" / "synthetic_apps"
VISIT_MEMORY = {
    "packet_07_messy_invoice": [
        (
            "Visit 1",
            "Topic: invoice difference | Explanation: the extra 1000 is a carriage "
            "charge added by the supplier",
        ),
        (
            "Visit 2",
            "Topic: invoice difference | Explanation: the supplier rounded the total up "
            "after a discount was withdrawn",
        ),
    ]
}


def seed_extra_demo_manager(cfg, users) -> None:
    """Provision only a configured demo manager; never elevate or reset an existing user."""
    import os

    from email_validator import EmailNotValidError, validate_email

    from finai.auth.repo import DuplicateEmail

    if not cfg.demo_mode or not cfg.seed_demo:
        return
    email = os.environ.get("FINAI_DEMO_MANAGER_EMAIL", "").strip()
    password_hash = os.environ.get("FINAI_DEMO_MANAGER_PASSWORD_HASH", "")
    if not email and not password_hash:
        return
    if not email or not password_hash.startswith("$argon2id$v=19$"):
        raise ValueError("Configure both demo manager email and Argon2id password hash.")
    try:
        email = validate_email(email, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise ValueError("Invalid configured demo manager email.") from None
    existing = users.by_email(email)
    if existing is None:
        try:
            users.create(
                email,
                "Demo Manager",
                password_hash,
                "manager",
                "Lakeshore Branch",
                None,
                None,
                "Lakeshore Branch",
            )
            return
        except DuplicateEmail:
            existing = users.by_email(email)
    if existing is None or existing.role != "manager":
        raise ValueError("Configured demo manager email conflicts with an existing account.")


def seed_demo(cfg, auth, svc) -> dict:
    """Create demo accounts and, only if enabled, seven synthetic business files.
    The password comes from FINAI_SEED_PASSWORD, else a random one is printed to the server console
    once. It is never written into any frontend file."""
    import secrets
    import sys

    from finai.auth import security as sec
    from finai.auth.repo import DuplicateEmail

    pw = cfg.seed_password or (secrets.token_urlsafe(12) + "aA1!")
    users = auth.users
    made = {}
    for email, name, role, level in (
        ("manager@kycbot.test", "Demo Manager", "manager", None),
        ("officer@kycbot.test", "Demo Credit Officer", "officer", "credit_officer"),
        ("owner@kycbot.test", "Demo Owner", "owner", None),
    ):
        u = users.by_email(email)
        if u is None:
            try:
                u = users.create(
                    email,
                    name,
                    sec.hash_password(pw),
                    role,
                    "Lakeshore Branch",
                    None,
                    level,
                    "Lakeshore Branch" if role != "owner" else None,
                )
            except DuplicateEmail:  # another process starting now created it first
                u = users.by_email(email)
        made[role] = u
    seed_extra_demo_manager(cfg, users)
    if not cfg.seed_password:
        print(
            f"[finai seed] demo accounts created; shared password: {pw}",
            file=sys.stderr,
            flush=True,
        )
    if not cfg.seed_demo_cases:
        return {"password_set": bool(cfg.seed_password)}
    owner = made["owner"]
    folders = [
        *sorted(p for p in FIXTURES.iterdir() if p.is_dir()),
        *sorted(p for p in APPS.iterdir() if p.is_dir()),
    ]
    from finai import uploads

    for i, folder in enumerate(folders, 1):
        aid = f"APP-SEED{i:02d}"
        try:
            svc.row(aid)
            continue
        except Exception:
            pass
        label = NAMES.get(folder.name, "07 Messy invoice, deed clause, injection note")
        svc.create(owner, label, "full_onboarding", business_key=folder.name, app_id=aid)
        for f in sorted(folder.iterdir()):
            data = f.read_bytes()
            name, mime = uploads.validate(f.name, None, data, svc.cfg.signed_upload_max)
            svc._store(
                owner.id, aid, f"d{i:02d}{abs(hash(f.name)) % 10**6:06d}"[:12], name, mime, data
            )
        for visit, text in VISIT_MEMORY.get(folder.name, []):
            svc.memory.add(folder.name, aid, visit, "visit_note", text)
        svc.analyze(owner, aid)
    return {"password_set": bool(cfg.seed_password)}
