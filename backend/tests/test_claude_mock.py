"""Runs the sidekick and the structured-output calls against a local fake of the Messages API.

This checks the exact request GeneJar sends (model, fallbacks, adaptive thinking, eager tool streaming) and that
the streaming / tool loop works end to end, without a real API key.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

REQUESTS: list[dict] = []
SCRIPT: list[list[dict]] = []


def _sse(events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def _message(blocks, stop):
    ev = [{"type": "message_start", "message": {"id": "msg_x", "type": "message", "role": "assistant",
                                                 "model": "claude-opus-5-5", "content": [], "stop_reason": None,
                                                 "stop_sequence": None, "usage": {"input_tokens": 5, "output_tokens": 1}}}]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            ev += [{"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}},
                   {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}}]
        else:
            ev += [{"type": "content_block_start", "index": i,
                    "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}},
                   {"type": "content_block_delta", "index": i,
                    "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}}]
        ev.append({"type": "content_block_stop", "index": i})
    ev += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 9}},
           {"type": "message_stop"}]
    return ev


class H(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        REQUESTS.append({"path": self.path, "body": body, "beta": self.headers.get("anthropic-beta", "")})
        events = SCRIPT.pop(0)
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        self.wfile.write(_sse(events))

    def log_message(self, *a):
        pass


@pytest.fixture()
def fake_api(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    from genejar import llm
    llm._client = None
    REQUESTS.clear()
    SCRIPT.clear()
    yield
    srv.shutdown()
    llm._client = None


def test_structured_call(fake_api):
    from genejar import llm
    SCRIPT.append(_message([{"type": "text", "text": json.dumps({"ok": True})}], "end_turn"))
    out = llm.structured("sys", "hi", {"type": "object", "properties": {"ok": {"type": "boolean"}},
                                       "required": ["ok"], "additionalProperties": False})
    assert out == {"ok": True}
    body = REQUESTS[0]["body"]
    assert body["model"] == "claude-opus-5-5"
    assert body["thinking"] == {"type": "adaptive"}
    assert body["fallbacks"] == "default"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "server-side-fallback" in REQUESTS[0]["beta"]


def test_sidekick_runs_tools_and_ui_actions(fake_api, demo_project):
    from genejar import agent
    SCRIPT.append(_message([{"type": "text", "text": "Let me look."},
                            {"type": "tool_use", "id": "toolu_1", "name": "get_qc_overview", "input": {}},
                            {"type": "tool_use", "id": "toolu_2", "name": "ui_highlight",
                             "input": {"kind": "sample", "ids": ["C08_VEH"], "note": "degraded"}}], "tool_use"))
    SCRIPT.append(_message([{"type": "text", "text": "C08_VEH is degraded; I highlighted it."}], "end_turn"))
    out = "".join(agent.chat(demo_project, "Which samples are bad?", {"step": "qc"}))
    events = [(blk.split("\n")[0][7:], json.loads(blk.split("\n")[1][6:])) for blk in out.strip().split("\n\n")]
    kinds = [k for k, _ in events]
    assert "tool_start" in kinds and "ui" in kinds and kinds[-1] == "done"
    ui = [d for k, d in events if k == "ui"][0]
    assert ui["type"] == "highlight" and ui["ids"] == ["C08_VEH"]
    first = REQUESTS[0]["body"]
    assert all(t.get("eager_input_streaming") for t in first["tools"] if "input_schema" in t)
    second = REQUESTS[1]["body"]["messages"]
    results = second[-1]["content"]
    assert {r["tool_use_id"] for r in results} == {"toolu_1", "toolu_2"}
    assert "C08_VEH" in json.dumps(results[0]["content"])


def test_code_runs_need_approval(fake_api, demo_project):
    from genejar import agent
    agent.reset(demo_project)
    SCRIPT.append(_message([{"type": "tool_use", "id": "toolu_9", "name": "run_python",
                             "input": {"code": "print(counts.shape)", "purpose": "size"}}], "tool_use"))
    out = "".join(agent.chat(demo_project, "How big is the matrix?", {"step": "qc"}))
    assert "event: approval" in out and len(REQUESTS) == 1
    SCRIPT.append(_message([{"type": "text", "text": "It has 40 samples."}], "end_turn"))
    out2 = "".join(agent.approve(demo_project, True))
    assert "event: done" in out2
    res = REQUESTS[1]["body"]["messages"][-1]["content"][0]
    assert res["tool_use_id"] == "toolu_9" and "40" in json.dumps(res["content"])
