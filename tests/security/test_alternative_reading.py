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


def _reread(monkeypatch, world, second):  # noqa: F811
    """Read a GST certificate, then let the supervisor's second reading see `second` instead."""
    aid = new_case(world)
    upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    w = make_worker(world)
    assert w.run_once() == "succeeded"
    db = world.svc.db
    first = db.run("SELECT result_json FROM document_extractions")[0]["result_json"]
    db.run("UPDATE document_extractions SET superseded_at='2026-01-01T00:00:00+00:00'")
    db.run(
        "UPDATE processing_jobs SET status='queued', attempts=0, completed_at=NULL, checkpoint_json=?",
        (json.dumps({"alt_extraction": True}),),
    )
    real = worker_mod.read_document
    monkeypatch.setattr(
        worker_mod,
        "read_document",
        lambda name, data, **kw: real(name, synth.digital_pdf([second]), **kw),
    )
    assert w.run_once() == "succeeded"
    rows = db.run("SELECT result_json, superseded_at FROM document_extractions")
    assert len(rows) == 1 and rows[0]["superseded_at"] is None
    names = lambda blob: {f["name"] for f in json.loads(blob)["fields"]}  # noqa: E731
    return names(first), names(rows[0]["result_json"])


def test_a_worse_second_reading_never_replaces_the_first(monkeypatch, world):  # noqa: F811
    first, kept = _reread(monkeypatch, world, ["Es Registration Number: 27", "Oe: x", "Pe: y"])
    assert "gstin" in first and kept == first


def test_a_better_second_reading_is_used(monkeypatch, world):  # noqa: F811
    better = [*synth.GST_LINES, "Invoice No: AB-17", "Invoice Date: 03/04/2026"]
    first, kept = _reread(monkeypatch, world, better)
    assert kept > first
