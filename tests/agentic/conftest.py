"""Fixtures for the agentic backend: a real app with the supervisor switched on, real SQLite, the
real worker and the real text-layer reader. Model behaviour is faked ONLY where a test says so
(`FakeModel`, marked `mocked_model`)."""

import pytest
from fastapi.testclient import TestClient
from tests.ai import synth
from tests.ai.conftest import FakeOcr, make_worker, new_case, upload
from tests.api.apihelp import PW, make_settings, signup

from finai.api.app import create_app


def pytest_configure(config):
    config.addinivalue_line("markers", "mocked_model: the model call is a scripted fake")


class FakeModel:
    """A scripted decision client. `script(task, facts)` returns a dict or raises."""

    name = "fake-model"

    def __init__(self, script=None):
        self.script, self.calls = script or (lambda task, facts: {}), []

    def complete(self, task, facts):
        self.calls.append((task, facts))
        return self.script(task, facts)


class SimulatedCrash(BaseException):
    """The process dies mid-step (not an Exception: nothing may catch it)."""


@pytest.fixture()
def world(tmp_path):
    cfg = make_settings(
        tmp_path,
        ai_pipeline=True,
        demo_mode=True,
        seed_demo=True,
        seed_demo_cases=False,
        seed_password=PW,
        agentic_supervisor=True,
    )
    cfg.db_path = str(tmp_path / "t.db")
    app = create_app(settings=cfg, workspace=tmp_path)
    c = TestClient(app)
    c.owner = signup(c, "client", "owner@example.com", "Asha Owner")
    c.owner2 = signup(c, "client", "owner2@example.com", "Ravi Other")
    c.officer = signup(c, "officer", "off@example.com", "Meera Officer")
    c.officer2 = signup(c, "officer", "off2@example.com", "Dev Officer")
    r = c.post("/api/auth/login", json={"email": "manager@kycbot.test", "password": PW})
    c.manager = {"Authorization": f"Bearer {r.json()['token']}"}
    c.svc = app.state.svc
    # the seeded demo officer would join every allocation: keep the pool to the two test officers
    c.svc.db.run("UPDATE users SET is_active=0 WHERE email='officer@kycbot.test'")
    c.sup = app.state.supervisor
    c.asg = app.state.assignments
    c.queue = c.svc.ai_queue
    c.app = app
    return c


def uid(c, email):
    return c.svc.db.run("SELECT id FROM users WHERE email=?", (email,))[0]["id"]


def uploaded_case(c, headers=None):
    aid = new_case(c, headers)
    g = upload(c, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]), headers=headers)
    p = upload(c, aid, "pan.pdf", synth.digital_pdf([synth.PAN_LINES]), headers=headers)
    return aid, g, p


def actions(c, aid, status="succeeded"):
    rows = c.svc.db.run(
        "SELECT * FROM agent_actions WHERE application_id=? AND status=? ORDER BY seq",
        (aid, status),
    )
    return [dict(r) for r in rows]


__all__ = ["FakeModel", "FakeOcr", "SimulatedCrash", "make_worker", "synth"]
