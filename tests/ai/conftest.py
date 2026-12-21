import pytest
from fastapi.testclient import TestClient
from tests.api.apihelp import PW, make_settings, signup

from finai.ai.jobs import JobQueue
from finai.ai.worker import PipelineWorker
from finai.api.app import create_app


class FakeOcr:
    """Not used for OCR tests (those use the real engine); lets worker tests avoid model loading."""

    name = "fake"

    def languages(self):
        return {"en"}

    def read(self, img, langs):
        return []


@pytest.fixture()
def world(tmp_path):
    cfg = make_settings(
        tmp_path,
        ai_pipeline=True,
        demo_mode=True,
        seed_demo=True,
        seed_demo_cases=False,
        seed_password=PW,
    )
    cfg.db_path = str(tmp_path / "t.db")
    app = create_app(settings=cfg, workspace=tmp_path)
    c = TestClient(app)
    c.owner = signup(c, "client", "owner@example.com", "Asha Owner")
    c.owner2 = signup(c, "client", "owner2@example.com", "Ravi Other")
    c.officer = signup(c, "officer", "off@example.com", "Meera Officer")
    r = c.post("/api/auth/login", json={"email": "manager@kycbot.test", "password": PW})
    c.manager = {"Authorization": f"Bearer {r.json()['token']}"}
    c.svc = app.state.svc
    c.queue = app.state.svc.ai_queue
    return c


def new_case(c, headers=None, name="Test Traders"):
    r = c.post(
        "/api/applications",
        headers=headers or c.owner,
        json={"business_name": name, "journey_type": "full_onboarding"},
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def upload(c, app_id, name, data, ct="application/pdf", headers=None):
    r = c.post(
        f"/api/applications/{app_id}/documents",
        headers=headers or c.owner,
        files={"file": (name, data, ct)},
    )
    assert r.status_code == 200, r.text
    return r.json()


def make_worker(c, **kw):
    kw.setdefault("sample_mode", True)
    return PipelineWorker(c.svc, c.queue, engine=kw.pop("engine", FakeOcr()), **kw)


__all__ = ["JobQueue", "make_worker", "new_case", "upload"]
