"""Local FastAPI bridge over the real pipeline. Demo-grade security: see ADR-0008."""

import os
import re
import tempfile
import uuid
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from finai.agent1.ocr_reader import DoclingOcrBackend, OcrBackend
from finai.agent1.redact import AADHAAR, GSTIN, PAN
from finai.api.auth import DEMO_BANNER, AuthProvider, DemoAuthProvider, Identity
from finai.api.citation import citation_snippet
from finai.api.seed import seed_synthetic
from finai.api.store import (
    DecisionStore,
    MemoryDecisionStore,
    MemoryPacketStore,
    PacketRecord,
    PacketStore,
)
from finai.api.views import client_view, officer_summary, officer_view
from finai.forecast import TurnoverForecaster, forecast_packet, get_forecaster, series_name
from finai.gates import GateError, business_pans_of, output_gate
from finai.pipeline import run_pipeline

ALLOWED = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".json"}
MAX_FILES, MAX_BYTES = 20, 10 * 1024 * 1024
_NAME = re.compile(r"^[\w][\w .-]{0,99}$")


class LoginIn(BaseModel):
    demo_id: str


class DecisionIn(BaseModel):
    decision: Literal["APPROVE", "REQUEST_RESCAN", "ESCALATE_HARD_FAIL"]
    reason: str = Field(min_length=1, max_length=1000)


def _looks_real(name: str, data: bytes) -> bool:
    """Text uploads only: a PAN/GSTIN that is not a SYNT* demo id, or an Aadhaar-shaped number."""
    if Path(name).suffix.lower() not in (".txt", ".json"):
        return False
    text = data.decode("utf-8", "ignore")
    pans = [m.group() for m in PAN.finditer(text)] + GSTIN.findall(text)
    return any(not p.startswith("SYNT") for p in pans) or bool(AADHAAR.search(text))


def create_app(
    *,
    auth: AuthProvider | None = None,
    packets: PacketStore | None = None,
    decisions: DecisionStore | None = None,
    ocr: OcrBackend | None = None,
    workspace: Path | None = None,
    seed: bool = False,
    forecaster: TurnoverForecaster | None = None,
    **pipeline_kw,
) -> FastAPI:
    auth, packets = auth or DemoAuthProvider(), packets or MemoryPacketStore()
    decisions = decisions or MemoryDecisionStore()
    root = workspace or Path(tempfile.mkdtemp(prefix="finai-"))
    forecaster = forecaster or get_forecaster()
    if seed:
        seed_synthetic(packets, root, ocr=ocr, **pipeline_kw)
    app = FastAPI(title="KYCBOT demo bridge")
    app.add_middleware(  # the Vite dev/preview UI only; demo-grade, see ADR-0008
        CORSMiddleware,
        allow_origin_regex=r"^http://(127\.0\.0\.1|localhost):(5173|4173)$",
        allow_methods=["GET", "POST"],
        allow_headers=["X-Demo-Session", "Content-Type"],
    )

    def who(x_demo_session: Annotated[str | None, Header()] = None) -> Identity:
        ident = auth.resolve(x_demo_session)
        if ident is None:
            raise HTTPException(401, "Demo session required.")
        return ident

    def role(r: str):
        def dep(ident: Identity = Depends(who)) -> Identity:
            if ident.role != r:
                raise HTTPException(403, f"{r} role required.")
            return ident

        return dep

    def rec_of(packet_id: str) -> PacketRecord:
        rec = packets.get(packet_id)
        if rec is None:
            raise HTTPException(404, "Unknown packet.")
        return rec

    def out(payload, *scopes):
        """Outbound gate for every client and officer payload (ADR-0012); fails closed."""
        data = payload.model_dump() if hasattr(payload, "model_dump") else payload
        try:
            return output_gate(data, business_pans_of(*scopes))
        except GateError:
            raise HTTPException(500, "Response withheld by the output gate.") from None

    @app.get("/", response_class=HTMLResponse)
    def home():
        return (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")

    @app.post("/api/auth/dev-login")
    def dev_login(body: LoginIn):  # TODO(security-pass): real authentication
        ident = auth.resolve(body.demo_id)
        if ident is None:
            raise HTTPException(401, "Unknown demo id.")
        return {"role": ident.role, "session_label": ident.session_label, "banner": DEMO_BANNER}

    @app.post("/api/packets/upload")
    def upload(
        files: Annotated[list[UploadFile], File()],
        demo_ack: Annotated[bool, Form()],
        eval_date: Annotated[date | None, Form()] = None,
        ident: Identity = Depends(who),
    ):
        if not demo_ack:
            raise HTTPException(400, f"Confirm the files are synthetic. {DEMO_BANNER}")
        if not 1 <= len(files) <= MAX_FILES:
            raise HTTPException(400, f"Upload 1 to {MAX_FILES} files.")
        pid = f"PKT-{uuid.uuid4().hex[:8]}"
        folder = root / "in" / pid
        folder.mkdir(parents=True)
        for f in files:
            name = f.filename or ""
            data = f.file.read(MAX_BYTES + 1)
            if not _NAME.match(name) or Path(name).suffix.lower() not in ALLOWED:
                raise HTTPException(400, f"Unsupported file name or type: {Path(name).name[:50]}")
            if len(data) > MAX_BYTES:
                raise HTTPException(413, "File too large.")
            if _looks_real(name, data):
                raise HTTPException(422, f"Looks like real personal data. {DEMO_BANNER}")
            (folder / name).write_bytes(data)
        ev = eval_date or date.today()
        try:
            result = run_pipeline(folder, ev, root / "out" / pid, ocr=ocr, **pipeline_kw)
        except Exception as e:
            raise HTTPException(422, f"Could not process the files ({type(e).__name__}).") from None
        rec = PacketRecord(pid, ident.session_label, ev.isoformat(), result, folder)
        packets.put(rec)
        return out(client_view(rec, []))

    @app.get("/api/client/packets/{packet_id}")
    def client_packet(packet_id: str, ident: Identity = Depends(role("client"))):
        rec = rec_of(packet_id)
        if rec.owner != ident.session_label:
            raise HTTPException(404, "Unknown packet.")
        return out(client_view(rec, decisions.list(packet_id)))

    @app.get("/api/officer/packets")
    def officer_list(_: Identity = Depends(role("officer"))):
        return out([officer_summary(r, decisions.list(r.packet_id)) for r in packets.all()])

    @app.get("/api/officer/packets/{packet_id}")
    def officer_packet(packet_id: str, _: Identity = Depends(role("officer"))):
        rec = rec_of(packet_id)
        view = officer_view(rec, decisions.list(packet_id))
        return out(view, view["documents"])

    @app.get("/api/officer/packets/{packet_id}/citation")
    def citation(
        packet_id: str,
        source_file: str,
        page: int = 1,
        line: int | None = None,
        json_pointer: str | None = None,
        _: Identity = Depends(role("officer")),
    ):
        rec = rec_of(packet_id)
        if rec.folder is None:
            raise HTTPException(404, "No source files for this packet.")
        try:
            snip = citation_snippet(rec.folder, source_file, page, line, json_pointer)
        except GateError as e:
            raise HTTPException(422, str(e)) from None
        return out(snip, [d.model_dump() for d in rec.result.packet.documents])

    @app.get("/api/officer/packets/{packet_id}/forecast")
    def forecast(packet_id: str, _: Identity = Depends(role("officer"))):
        rec_of(packet_id)
        fc = forecast_packet(packet_id, forecaster)
        if fc is None:
            raise HTTPException(404, "No monthly sales series for this packet yet.")
        return out(fc)

    @app.get("/api/officer/forecasts")
    def forecasts(_: Identity = Depends(role("officer"))):
        rows = []
        for r in packets.all():
            if series_name(r.packet_id):
                fc = forecast_packet(r.packet_id, forecaster)
                rows.append(
                    {
                        "packet_id": r.packet_id,
                        "name": r.name or r.packet_id,
                        "method": fc["method"],
                        "method_label": fc["method_label"],
                        "flagged_months": fc["flagged_months"],
                    }
                )
        return out(rows)

    @app.post("/api/officer/packets/{packet_id}/decision")
    def decide(packet_id: str, body: DecisionIn, ident: Identity = Depends(role("officer"))):
        rec = rec_of(packet_id)
        if not body.reason.strip():
            raise HTTPException(422, "A reason is required.")
        if body.decision == "APPROVE" and rec.result.brief.overall == "HARD_FAIL":
            raise HTTPException(409, "A HARD_FAIL cannot be approved; escalate or request rescan.")
        d = decisions.append(packet_id, body.decision, body.reason.strip(), ident.session_label)
        return out(d.__dict__)

    return app


def default_app() -> FastAPI:
    """uvicorn finai.api.app:default_app --factory"""
    seed = os.environ.get("FINAI_SEED_SYNTHETIC", "1") == "1"  # on by default in dev only
    return create_app(ocr=DoclingOcrBackend(), seed=seed)
