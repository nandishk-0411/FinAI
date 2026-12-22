"""KYCBOT for UI/UX work on any computer: `python scripts/dev_ui.py`.

Starts the real API and document worker with a mock AI, plus the Vite dev server, and fills an empty
database with synthetic cases. No Supabase, AI key, Docling or OCR engine is needed. Everything is
kept in data/ui-dev/ (gitignored) and listens on 127.0.0.1 only. See docs/ui-dev-setup.md.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "ui-dev"
# Public on purpose: it only opens the made-up accounts of a local, loopback-only demo database.
PASSWORD = "Local-Design-Only-1!"
MANAGER = "manager@kycbot.test"
OFFICER = "officer@kycbot.test"
OFFICER2 = "officer2@example.com"
OWNER = "owner@kycbot.test"
OWNER2 = "owner2@example.com"


def configure() -> None:
    """Force a local, offline setup. Empty values also stop a developer's .env filling them in."""
    blank = (
        "SUPABASE_URL SUPABASE_SERVICE_ROLE_KEY SUPABASE_DB_URL SUPABASE_PUBLISHABLE_KEY "
        "STORAGE_BACKEND ANTHROPIC_API_KEY GEMINI_API_KEY FINAI_LLM_KEY FINAI_LLM_PROVIDER "
        "FINAI_DECISION_URL FINAI_DECISION_KEY FINAI_GOOGLE_ONLY FINAI_EMAIL_OTP SMTP_HOST VERCEL "
        "VERCEL_ENV FINAI_REQUIRE_PERSISTENCE FINAI_REAL_KYC_ALLOWED FINAI_PRESIDIO FINAI_OCR"
    )
    os.environ.update({name: "" for name in blank.split()})
    os.environ.update(
        FINAI_DEMO_MODE="1",
        FINAI_SEED_DEMO="1",
        FINAI_SEED_DEMO_CASES="0",
        FINAI_SEED_SYNTHETIC="0",
        FINAI_SEED_PASSWORD=PASSWORD,
        FINAI_ORIGINAL_VIEW="1",
        FINAI_AI_PIPELINE="1",
        FINAI_AGENTIC="1",
        FINAI_AI_EXTERNAL="0",
        FINAI_DECISION_BACKEND="sample",
        FINAI_PARSER="legacy",  # text-layer reader: no Docling, no OCR models
        FINAI_JWT_MINUTES="60",
        FINAI_DB_PATH=str(DATA / "ui-dev.db"),
        FINAI_UPLOADS_DIR=str(DATA / "uploads"),
    )
    DATA.mkdir(parents=True, exist_ok=True)
    key = DATA / ".jwt_secret"
    if not key.exists():
        key.write_text(os.urandom(32).hex(), encoding="utf-8")
    os.environ["FINAI_JWT_SECRET"] = key.read_text(encoding="utf-8").strip()


# -- synthetic documents ------------------------------------------------------------------


def invoice(no: str, total: int, *, clear: bool) -> tuple[str, bytes]:
    """40 x 1250 = 50000; any other total is a discrepancy. Unclear copies have a smudged GSTIN."""
    gstin = "29SYNTF0001R1ZI\nDate: 2026-01-15" if clear else "29SYNTF0001R1Z[illegible]"
    text = (
        f"Invoice No: {no}\nSupplier: Sample Steel Traders\nItem: Steel rods 12mm\n"
        f"Qty: 40\nRate: 1250\nTotal: {total}\nGSTIN: {gstin}\n"
    )
    return f"invoice_{no.lower()}{'_clear' if clear else ''}.txt", text.encode()


def deed(firm: str) -> tuple[str, bytes]:
    text = (
        f"Firm Name: {firm}\nOwner Name: Rajesh Kumar\nPartner 2: Meena Kumar\nPAN: SYNTF0001R\n"
        "Clause 9: No partner may sign any loan document alone; all loan documents need the "
        "co-signature of both partners.\n"
    )
    return "partnership_deed.txt", text.encode()


# -- seeding through the public API, exactly as the three portals would --------------------


class Api:
    def __init__(self, base: str):
        import httpx

        self.http = httpx.Client(base_url=base, timeout=60)

    def call(self, method: str, path: str, who: str | None = None, **kw):
        headers = {"Authorization": f"Bearer {self.token(who)}"} if who else {}
        for _ in range(5):
            r = self.http.request(method, path, headers=headers, **kw)
            if r.status_code != 429:
                break
            time.sleep(int(r.headers.get("retry-after", "10")) + 1)
        if r.is_error:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:300]}")
        return r.json()

    def token(self, email: str) -> str:
        tokens = self.__dict__.setdefault("tokens", {})
        if email not in tokens:
            body = {"email": email, "password": PASSWORD}
            tokens[email] = self.call("POST", "/api/auth/login", json=body)["token"]
        return tokens[email]

    def register(self, email: str, name: str, organization: str, **extra) -> str:
        body = {"full_name": name, "email": email, "password": PASSWORD, **extra}
        return self.call("POST", "/api/auth/register", json={**body, "organization": organization})[
            "user"
        ]["id"]

    def new_case(self, owner: str, business: str, *files: tuple[str, bytes]) -> str:
        app_id = self.call("POST", "/api/applications", owner, json={"business_name": business})[
            "id"
        ]
        for name, data in files:
            self.call(
                "POST",
                f"/api/applications/{app_id}/documents",
                owner,
                files={"file": (name, data, "text/plain")},
            )
        if files:
            self.call("POST", f"/api/applications/{app_id}/analyze", owner)
        return app_id

    def manage(self, app_id: str, officer_id: str) -> None:
        try:
            self.call(
                "POST",
                f"/api/manager/ops/applications/{app_id}/reassign",
                MANAGER,
                json={"officer_id": officer_id, "reason": "Demo data: balance the workload."},
            )
        except RuntimeError as e:
            if "-> 409" not in str(e):  # 409: already assigned to this officer
                raise

    def read(self, app_id: str, officer: str) -> dict:
        """The officer's workspace, once every document has been through the worker."""
        for _ in range(120):
            w = self.call("GET", f"/api/officer/cases/{app_id}/workspace", officer)
            if w["jobs"] and all(j["status"] not in ("queued", "running") for j in w["jobs"]):
                return w
            time.sleep(0.5)
        raise RuntimeError(f"{app_id}: documents were not read in time")

    def ask_replacement(self, app_id: str, officer: str, filename: str, reason: str) -> str:
        w = self.read(app_id, officer)
        doc = next(d for d in w["documents"] if d["filename"] == filename)["document_id"]
        self.call(
            "POST",
            f"/api/officer/cases/{app_id}/documents/{doc}/request-replacement",
            officer,
            json={"reason": reason},
        )
        return doc

    def decide(self, app_id: str, officer: str, decision: str, reason: str) -> None:
        gate = self.read(app_id, officer)["approval"]
        self.call(
            "POST",
            f"/api/officer/applications/{app_id}/decision",
            officer,
            json={
                "decision": decision,
                "reason": reason,
                "evidence_version": gate["evidence_version"],
                "acknowledged": [b["code"] for b in gate["blockers"] if b["severity"] != "hard"],
            },
        )


def seed(base: str) -> None:
    api = Api(base)
    officer_id = api.call("GET", "/api/auth/profile", OFFICER)["id"]
    api.register(OWNER2, "Nisha Sample", "Orchid Sample Crafts", account_type="owner")

    def case(owner: str, business: str, *files) -> str:
        app_id = api.new_case(owner, business, *files)
        if files:
            api.manage(app_id, officer_id)
            api.read(app_id, OFFICER)
        return app_id

    def clean(owner: str, business: str, no: str) -> str:
        return case(owner, business, invoice(no, 50000, clear=True), deed(business))

    # 1. Just started: no documents yet.
    api.new_case(OWNER, "Sunrise Sample Ceramics")
    # 2. In officer review with a mismatch and an unclear reading.
    problem = invoice("INV-201", 51000, clear=False)
    case(OWNER, "Harbour Sample Foods", problem, deed("Harbour Sample Foods"))
    # 3. Waiting for the owner to replace one file.
    old = invoice("INV-301", 51000, clear=False)
    waiting = case(OWNER, "Lotus Sample Traders", old, deed("Lotus Sample Traders"))
    api.ask_replacement(
        waiting, OFFICER, old[0], "The total on the invoice is unclear. Please upload a clear copy."
    )
    # 4. File replaced and read again: version history.
    old = invoice("INV-401", 51000, clear=False)
    replaced = case(OWNER, "Cedar Sample Textiles", old, deed("Cedar Sample Textiles"))
    doc = api.ask_replacement(
        replaced, OFFICER, old[0], "One digit is smudged. Please upload a clear typed copy."
    )
    name, data = invoice("INV-401", 50000, clear=True)
    api.call(
        "POST",
        f"/api/owner/applications/{replaced}/documents/{doc}/replace",
        OWNER,
        files={"file": (name, data, "text/plain")},
    )
    api.read(replaced, OFFICER)
    # 5 to 7. Decided: approved, sent back for a rescan, escalated.
    api.decide(
        clean(OWNER2, "Marigold Sample Pumps", "INV-501"),
        OFFICER,
        "APPROVE",
        "All documents read clearly and agree with each other.",
    )
    api.decide(
        case(OWNER2, "Peacock Sample Dairy", invoice("INV-601", 50000, clear=False)),
        OFFICER,
        "REQUEST_RESCAN",
        "The GSTIN cannot be read. A clearer copy is needed.",
    )
    api.decide(
        case(
            OWNER2,
            "Tamarind Sample Exports",
            invoice("INV-701", 90000, clear=True),
            deed("Tamarind Sample Exports"),
        ),
        OFFICER,
        "ESCALATE_HARD_FAIL",
        "The invoice total is far from quantity times rate.",
    )
    # 8 and 9. A second officer, so the manager sees a shared workload.
    code = api.call("POST", "/api/manager/invite-codes", MANAGER, json={"branch": "Harbour Branch"})
    second = api.register(
        OFFICER2,
        "Ravi Sample",
        "Harbour Branch",
        account_type="officer",
        invite_code=code["code"],
    )
    api.manage(clean(OWNER2, "Orchid Sample Crafts", "INV-801"), second)
    case(OWNER2, "Banyan Sample Logistics", deed("Banyan Sample Logistics"))


def seed_when_up(api_url: str) -> None:
    import httpx

    done = DATA / "seeded"
    if done.exists():
        return
    for _ in range(180):
        try:
            if httpx.get(f"{api_url}/api/health", timeout=2).is_success:
                break
        except httpx.HTTPError:
            time.sleep(0.5)
    print("[dev_ui] creating synthetic cases...", flush=True)
    try:
        seed(api_url)
    except Exception as e:  # noqa: BLE001 - the site stays usable; say what to do
        print(f"[dev_ui] SEEDING FAILED: {e}\n[dev_ui] Run again with --reset.", flush=True)
        return
    done.write_text("ok", encoding="utf-8")
    print("[dev_ui] synthetic cases are ready.", flush=True)


# -- processes ----------------------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--api-port", type=int, default=8010)
    ap.add_argument("--web-port", type=int, default=5180)
    ap.add_argument("--reset", action="store_true", help="delete data/ui-dev and seed again")
    ap.add_argument("--no-web", action="store_true", help="API and worker only")
    args = ap.parse_args()

    if args.reset and DATA.exists():
        shutil.rmtree(DATA)
    configure()
    sys.path.insert(0, str(ROOT / "src"))  # this checkout, whatever else is installed

    import uvicorn

    from finai.ai.worker import PipelineWorker
    from finai.api.app import default_app

    web = None
    if not args.no_web:
        vite = ROOT / "web" / "node_modules" / "vite" / "bin" / "vite.js"
        node = shutil.which("node")
        if not node or not vite.is_file():
            sys.exit("Install Node.js, then run `npm ci` inside web/.")
        env = {**os.environ, "FINAI_API": f"http://127.0.0.1:{args.api_port}", "VITE_API": ""}
        web = subprocess.Popen(
            [node, str(vite), "--host", "127.0.0.1", "--port", str(args.web_port), "--strictPort"],
            cwd=ROOT / "web",
            env=env,
        )

    app = default_app()
    svc = app.state.svc
    worker = PipelineWorker(svc, svc.ai_queue, sample_mode=True)

    def work() -> None:
        while True:
            try:
                if worker.run_once() == "idle":
                    time.sleep(0.5)
            except Exception as e:  # noqa: BLE001 - keep the dev worker alive
                print(f"[dev_ui] worker: {type(e).__name__}: {e}", flush=True)
                time.sleep(1)

    threading.Thread(target=work, daemon=True).start()
    api_url = f"http://127.0.0.1:{args.api_port}"
    threading.Thread(target=seed_when_up, args=(api_url,), daemon=True).start()

    url = api_url if args.no_web else f"http://127.0.0.1:{args.web_port}"
    print(f"[dev_ui] open {url}   password for every demo account: {PASSWORD}", flush=True)
    try:
        uvicorn.run(app, host="127.0.0.1", port=args.api_port, log_level="warning")
    finally:
        if web:
            web.terminate()


if __name__ == "__main__":
    main()
