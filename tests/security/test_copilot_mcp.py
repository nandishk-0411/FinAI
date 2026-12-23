"""The officer copilot reaches case data only through the MCP gateway, and distrusts the model."""

from tests.agentic.conftest import uid, world  # noqa: F401  (fixture)
from tests.ai.agentic import Scripted, ready_case

from finai.ai import copilot as cp


def ask(c, aid, headers, message="What is missing?"):
    return c.post(f"/api/officer/cases/{aid}/copilot", headers=headers, json={"message": message})


def traced(c, aid):
    return [
        r["tool_name"]
        for r in c.svc.db.run("SELECT tool_name FROM mcp_traces WHERE application_id=?", (aid,))
    ]


def test_every_copilot_tool_use_is_a_traced_gateway_call(world):  # noqa: F811
    aid, *_ = ready_case(world)
    r = ask(world, aid, world.officer)
    assert r.status_code == 200, r.text
    assert "copilot_case_tool" in traced(world, aid)


def test_the_gateway_refuses_another_officer_an_outsider_and_a_missing_session(world):  # noqa: F811
    aid, *_ = ready_case(world)
    assert ask(world, aid, world.officer2).status_code in (403, 404)
    assert ask(world, aid, world.owner).status_code in (403, 404)
    args = {"application_id": aid, "tool": "list_discrepancies", "args": {}}
    try:
        world.svc.gateway.call("copilot_case_tool", args, "outsider")
    except Exception as e:  # noqa: BLE001
        assert "Unknown application" in str(e)
    else:
        raise AssertionError("a caller with no principal and no session was served")


def _turn(world, aid, *replies):  # noqa: F811
    who = world.svc.db.run("SELECT id FROM users WHERE email='off@example.com'")[0]["id"]
    me = type("O", (), {})()
    me.id, me.role, me.branch, me.is_active, me.full_name = who, "officer", None, True, "Meera"
    return cp.ask(world.svc, world.svc.ai_queue, aid, me, "Summarise", Scripted(*replies))


def test_one_invented_citation_discards_the_whole_model_answer(world):  # noqa: F811
    aid, *_ = ready_case(world)
    out = _turn(world, aid, {"action": "final", "answer": "All good.", "citations": ["made-up:1"]})
    assert out["mode"] == "unavailable" and "All good" not in str(out)
    assert "fabricated_citation_dropped" in out["flags"]


def test_a_verdict_is_removed_however_it_is_phrased(world):  # noqa: F811
    aid, *_ = ready_case(world)
    for verdict in (
        "This application is approved.",
        "You will be rejected.",
        "We recommend cleared.",
    ):
        out = _turn(world, aid, {"action": "final", "answer": verdict, "citations": []})
        assert verdict not in str(out) and "decision_language_removed" in out["flags"], verdict


def test_with_automatic_assignment_an_officer_sees_only_assigned_cases(world):  # noqa: F811
    aid, *_ = ready_case(world)
    world.svc.db.run("UPDATE applications SET assigned_officer_id=NULL WHERE id=?", (aid,))
    for h in (world.officer, world.officer2):
        assert world.get(f"/api/applications/{aid}", headers=h).status_code == 404
        assert all(a["id"] != aid for a in world.get("/api/applications", headers=h).json())
    assert world.get(f"/api/applications/{aid}", headers=world.manager).status_code == 200
