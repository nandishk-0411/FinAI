"""The model path over REAL HTTP to a local OpenAI-compatible server.

The server here is a scripted stand-in (not a language model): it proves the transport, JSON
contract, labelling and failure handling over a socket. It does not prove model quality. A genuine
model needs a running Ollama (or other provider); see docs/ai-pipeline.md.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from tests.ai.conftest import make_worker
from tests.ai.test_investigator import case, good
from tests.ai.test_worker import two_docs

from finai.ai.investigator import investigate
from finai.ai.llm import OpenAiCompatTransport


class Handler(BaseHTTPRequestHandler):
    mode = "good"
    seen: list[dict] = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.seen.append(body)
        if Handler.mode == "500":
            self.send_response(500)
            self.end_headers()
            return
        if Handler.mode == "slow":
            import time

            time.sleep(2)
        content = (
            json.dumps(good()) if Handler.mode in ("good", "slow") else "I think this is fine!"
        )
        out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture()
def server():
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Handler.seen, Handler.mode = [], "good"
    yield f"http://127.0.0.1:{srv.server_port}/v1"
    srv.shutdown()


def run(url, **kw):
    gate, ev, al, checks = case()
    import httpx

    t = OpenAiCompatTransport(
        url, "scripted-model", client=httpx.Client(timeout=kw.pop("timeout", 5))
    )
    return investigate(gate, ev, al, checks, ["pan_card"], t), t


def test_local_http_provider_completes_and_is_labelled_local(server):
    o, t = run(server)
    assert o.status == "completed_local" and o.mode == "local" and o.provider == "openai_compat"
    req = Handler.seen[0]
    assert req["model"] == "scripted-model" and req["temperature"] == 0
    assert "ABCDE1234F" not in json.dumps(req)  # what went over the socket carries no identifiers


def test_http_500_timeout_and_non_json_never_become_a_report(server):
    Handler.mode = "500"
    assert run(server)[0].error_code == "http_error"
    Handler.mode = "slow"
    assert run(server, timeout=0.3)[0].error_code == "timeout"
    Handler.mode = "text"
    o, _ = run(server)
    assert o.status == "invalid_output" and o.report is None and o.needs_manual_review


def test_connection_refused_is_reported_not_faked():
    o, _ = run("http://127.0.0.1:9/v1")
    assert o.status == "model_unavailable" and o.report is None and o.mode == "unavailable"


def test_pipeline_end_to_end_over_http(world, server):
    two_docs(world)
    t = OpenAiCompatTransport(server, "scripted-model")
    make_worker(world, sample_mode=False, transport=t).drain()
    # the scripted answer cites E1, which exists; the stored briefing resolves it to a real evidence id
    row = world.svc.db.run("SELECT status, mode, provider FROM ai_case_results")[0]
    assert (row["status"], row["mode"]) == ("completed_local", "local")
