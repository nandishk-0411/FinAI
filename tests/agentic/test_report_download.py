"""The report as a file: complete, private, harmless to open, and only for the right people."""

from tests.agentic.test_backend_gaps import INV_BAD, INV_GOOD, case_with_invoice, decide, officer_of

HOSTILE = "<script>alert(1)</script>"


def urls(aid):
    return (
        f"/api/owner/applications/{aid}/report/download",
        f"/api/officer/cases/{aid}/report/download",
    )


def test_owner_and_officer_download_their_own_version(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    own, off = urls(aid)
    mine = world.get(own, headers=world.owner)
    staff = world.get(off, headers=officer_of(world, aid))
    for r in (mine, staff):
        assert r.status_code == 200, r.text
        assert r.headers["content-disposition"].startswith("attachment;")
        assert "default-src 'none'" in r.headers["content-security-policy"]
        assert r.headers["cache-control"] == "no-store"
        assert "<script" not in r.text and "http://" not in r.text and "https://" not in r.text
    assert "Quantity x rate" in staff.text and "Invoice math" in staff.text
    # the owner's file never carries the internal findings
    assert "Quantity x rate" not in mine.text and "discrepancy" not in mine.text.lower()
    assert "not been decided" in mine.text
    log = world.svc.db.run("SELECT 1 FROM audit_log WHERE action='report.download'")
    assert len(log) == 2


def test_the_decision_appears_in_both_files(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    assert decide(world, aid).status_code == 200
    own, off = urls(aid)
    assert "not been decided" not in world.get(own, headers=world.owner).text
    staff = world.get(off, headers=officer_of(world, aid)).text
    assert "Approved" in staff and "Reviewed against the documents." in staff


def test_nobody_else_can_download_it(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    own, off = urls(aid)
    other = world.officer2 if officer_of(world, aid) is world.officer else world.officer
    for url, h in ((own, world.owner2), (own, world.officer), (off, other), (off, world.owner)):
        assert world.get(url, headers=h).status_code in (403, 404)
        assert world.get(url).status_code == 401


def test_text_from_people_is_never_run_as_code(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    world.svc.db.run("UPDATE applications SET business_name=? WHERE id=?", (HOSTILE, aid))
    world.svc.db.run("DELETE FROM kyc_reports")
    text = world.get(urls(aid)[0], headers=world.owner).text
    assert HOSTILE not in text and "&lt;script&gt;" in text
