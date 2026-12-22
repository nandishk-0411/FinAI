"""A slow model must never stop the website writing: the worker is a second process on the database."""

import json

from tests.agentic.conftest import world  # noqa: F401  (fixture)
from tests.ai import synth
from tests.ai.agentic import assign
from tests.ai.conftest import make_worker, new_case, upload

from finai.db import Database


class SlowModel:
    """While the model is 'thinking', another connection to the same database must be able to write."""

    name, model, mode, external = "slow", "m", "local", False

    def __init__(self, path):
        self.path, self.wrote = path, 0

    def complete(self, system, user, max_tokens):
        other = Database(self.path)
        other._c.execute("PRAGMA busy_timeout=500")
        other.run(
            "INSERT INTO worker_heartbeats(worker_id,last_seen,jobs_done) VALUES(?,?,0)",
            (f"other-{self.wrote}", "2026-01-01"),
        )
        self.wrote += 1
        return json.dumps(
            {
                "summary": "Read.",
                "findings": [],
                "recommended_next_action": "officer_review",
                "uncertainty": "low",
            }
        )


def test_the_database_stays_writable_while_the_model_is_thinking(world):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    assign(world, aid, world.officer)
    model = SlowModel(world.svc.cfg.db_path)
    make_worker(world, sample_mode=False, transport=model).drain()
    assert model.wrote >= 1


def test_the_owner_refresh_does_not_reread_files_when_the_worker_does(world):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    r = world.post(f"/api/applications/{aid}/analyze", headers=world.owner)
    assert r.status_code == 200, r.text
    assert world.svc.run_row(aid) is None or not world.svc.run_row(aid).get("reader")


def test_a_late_step_in_a_replacement_cannot_put_a_read_file_back_to_waiting(world):  # noqa: F811
    from finai.ai import hooks

    aid = new_case(world)
    doc = upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    make_worker(world).drain()

    def stage():
        return world.svc.db.run("SELECT stage FROM documents WHERE id=?", (doc["id"],))[0]["stage"]

    read = stage()
    assert read != "queued"
    hooks.on_document_replaced(aid, doc["id"], svc=world.svc)  # arrives after the worker finished
    assert stage() == read


def test_an_owner_note_that_invents_loans_or_completeness_is_not_shown():
    from tests.ai.agentic import Scripted

    from finai.ai import report

    for invented in (
        "A loan officer has been assigned to your file.",
        "We have received all the necessary documents for your review.",
        "Your documents are complete.",
    ):
        text, meta = report._ask(
            Scripted({"text": invented}),
            False,
            report.OWNER_SYSTEM,
            {"stage": "Officer Review"},
            owner=True,
        )
        assert text is None and "rejected" in meta["note"], invented
    ok = "Thank you. A KYC officer is reviewing your files and may ask for a clearer copy."
    assert report._ask(Scripted({"text": ok}), False, report.OWNER_SYSTEM, {}, owner=True)[0] == ok


def test_the_investigator_is_told_that_masks_are_not_missing_values():
    from finai.ai.investigator import SYSTEM

    assert "privacy masks" in SYSTEM and "never" in SYSTEM
