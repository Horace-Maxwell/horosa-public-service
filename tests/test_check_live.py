"""scripts/check_live.py: healthy service passes; each kind of breakage the 2026-11-14 outage showed makes it fail."""
from __future__ import annotations

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_live", ROOT / "scripts" / "check_live.py")
check_live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_live)

GOOD_TOOL = {"name": "horosa_cn_huangli", "annotations": {"readOnlyHint": True}, "securitySchemes": [{"type": "noauth"}]}


def _serve(state: dict):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status: int, payload: dict | str) -> None:
            body = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/healthz":
                self._send(200, {"ok": state["health_ok"], "version": "0.1.7"})
            elif self.path == "/.well-known/openai-apps-challenge":
                self._send(state["challenge_status"], "token")
            else:
                self._send(404, {})

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if request["method"] == "tools/list":
                result = {"tools": state["tools"]}
            else:
                failed = state["call_error"] or request["params"]["name"] in state["failing"]
                result = {"isError": failed, "structuredContent": {"ok": not failed}}
            self._send(200, {"jsonrpc": "2.0", "id": request["id"], "result": result})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def service():
    state = {"health_ok": True, "tools": [GOOD_TOOL], "call_error": False, "failing": set(), "challenge_status": 200}
    server = _serve(state)
    yield state, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _run(base: str) -> int:
    return check_live.main([base, "--attempts", "1", "--wait", "0", "--timeout", "5"])


def test_healthy_service_passes(service, capsys):
    _, base = service
    assert _run(base) == 0
    out = capsys.readouterr().out
    assert "huangli calculation ok" in out and "bazi calculation ok" in out
    assert "timings: tools/list " in out and "huangli " in out.splitlines()[-1] and "bazi " in out.splitlines()[-1]


@pytest.mark.parametrize(
    ("breakage", "message"),
    [
        (lambda s: s.update(call_error=True), "isError"),  # engines down while /healthz still says ok (the 11-14 outage)
        (lambda s: s["failing"].add("horosa_cn_bazi_birth"), "horosa_cn_bazi_birth"),  # only the Node JS engine down (11-14: js_engine.node_unavailable)
        (lambda s: s.update(health_ok=False), "healthz"),
        (lambda s: s.update(tools=[{**GOOD_TOOL, "securitySchemes": None}]), "noauth"),
        (lambda s: s.update(tools=[]), "no tools"),
        (lambda s: s.update(challenge_status=404), "domain verification"),
    ],
)
def test_each_breakage_fails_the_check(service, capsys, breakage, message):
    state, base = service
    breakage(state)
    assert _run(base) == 1
    assert message in capsys.readouterr().err


def test_unreachable_service_fails(capsys):
    assert _run("http://127.0.0.1:9") == 1
    assert "DOWN" in capsys.readouterr().err
