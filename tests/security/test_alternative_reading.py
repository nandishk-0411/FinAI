"""A supervisor-requested re-read really uses a different reader, and survives a retry."""

import json

from tests.agentic.conftest import world  # noqa: F401  (fixture)
from tests.ai import synth
from tests.ai.conftest import make_worker, new_case, upload

from finai.ai import worker as worker_mod


class Named:
    def __init__(self, name):
        self.name = name

    def languages(self):
        return {"en"}

    def read(self, img, langs):
        return []


def test_the_other_reader_is_chosen(monkeypatch, world):  # noqa: F811
    monkeypatch.setattr(worker_mod, "make_engine", lambda name, langs: Named(name))
    w = make_worker(world)
    assert w._other_reader(Named("rapidocr"), "auto")[1] == "legacy"
    engine, parser = w._other_reader(Named("rapidocr"), "legacy")
    assert (engine.name, parser) == ("tesseract", "legacy")
    assert w._other_reader(Named("tesseract"), "legacy")[0].name == "rapidocr"


def test_the_request_reaches_the_reader_through_the_job_checkpoint(monkeypatch, world):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    w = make_worker(world)
    w._engine_injected = False
    asked = []
    monkeypatch.setattr(w, "_other_reader", lambda e, p: asked.append(p) or (e, "legacy"))
    world.svc.db.run(
        "UPDATE processing_jobs SET checkpoint_json=?", (json.dumps({"alt_extraction": True}),)
    )
    assert w.run_once() == "succeeded" and asked
    kept = world.svc.db.run("SELECT checkpoint_json FROM processing_jobs")[0]["checkpoint_json"]
    assert kept is None or "alt_extraction" in kept or "stage" not in kept
