"""Overlapping tool calls. One shared FastMCP server froze for good when two calls met inside it."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from tests.agentic.conftest import new_case, world  # noqa: F401

from finai.mcp_client import McpBlocked


def test_forty_overlapping_calls_all_come_back_with_their_own_case(world):  # noqa: F811
    gateway = world.svc.gateway
    cases = [new_case(world) for _ in range(4)]
    line_up = threading.Barrier(8)

    def call(i):
        if i < 8:
            line_up.wait()
        aid = cases[i % 4]
        args = {"application_id": aid, "audience": "officer"}
        return aid, gateway.call("get_application_context", args, "test")

    pool = ThreadPoolExecutor(8)
    try:
        jobs = [pool.submit(call, i) for i in range(40)]
        for job in jobs:
            aid, got = job.result(timeout=60)  # a freeze shows up here
            assert [c for c in cases if c in str(got)] == [aid]
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    assert gateway._free.qsize() <= gateway.IDLE


def test_a_refused_call_does_not_use_up_a_server(world):  # noqa: F811
    gateway = world.svc.gateway
    for _ in range(20):
        with pytest.raises(McpBlocked):
            gateway.call("get_application_context", {"application_id": "nothing here"}, "test")
    assert gateway._free.qsize() == 1
