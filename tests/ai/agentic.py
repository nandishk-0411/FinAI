"""Helpers for the case-view, copilot and report tests (real worker in sample mode, no network)."""

import json

from tests.ai import synth
from tests.ai.conftest import make_worker, new_case, upload


def uid(c, headers):
    return c.get("/api/auth/profile", headers=headers).json()["id"]


def assign(c, aid, officer_headers):
    c.svc.db.run(
        "UPDATE applications SET assigned_officer_id=? WHERE id=?", (uid(c, officer_headers), aid)
    )


def decided_case(c, aid, decision="APPROVE"):
    r = c.post(
        f"/api/officer/applications/{aid}/decision",
        headers=c.officer,
        json={"decision": decision, "reason": "Reviewed the documents carefully."},
    )
    assert r.status_code == 200, r.text


def ready_case(c, *, pan_lines=None, name="Test Traders", process=True):
    """A case with a GST certificate and a PAN card, read by the real worker, assigned to c.officer."""
    aid = new_case(c, name=name)
    g = upload(c, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    p = upload(c, aid, "pan.pdf", synth.digital_pdf([pan_lines or synth.PAN_LINES]))
    if process:
        make_worker(c).drain()
    assign(c, aid, c.officer)
    return aid, g, p


class Scripted:
    """Mocked model transport: returns scripted JSON replies and records every prompt it saw."""

    name, model, mode, external = "scripted", "mock-1", "local", False

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, system, user, max_tokens):
        self.seen.append(user)
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r)
