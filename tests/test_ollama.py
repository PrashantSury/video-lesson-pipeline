import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from vlp.script.contract import ProviderFailure
from vlp.script.ollama import Ollama


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        reply = {"done": True, "response": '{"why":"result"}'}
        calls = []

        def do_GET(self):
            assert self.path == "/api/tags"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"models":[{"name":"demo:latest"}]}')

        def do_POST(self):
            assert self.path == "/api/generate"
            self.calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(self.reply).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        thread = threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}", Handler
        finally:
            http.shutdown()
            thread.join()


def test_local(server):
    url, handler = server
    client = Ollama("demo", 10, False, url)
    client.health()
    assert not handler.calls
    assert client.generate({"task": "creative_explanation"}) == {"why": "result"}
    assert handler.calls[0]["stream"] is False and handler.calls[0]["format"] == "json"
    with pytest.raises(ProviderFailure, match="MODEL_MISSING"):
        Ollama("missing", 10, False, url).health()


@pytest.mark.parametrize("reply", [{"done": False}, {"done": True, "response": "{"},
                                  {"done": True, "done_reason": "length", "response": "{}"}])
def test_truncated(server, reply):
    url, handler = server
    handler.reply = reply
    with pytest.raises(ProviderFailure, match="INVALID_OUTPUT"):
        Ollama("demo", 10, False, url).generate({"task": "creative_explanation"})


def test_remote_requires_opt_in(monkeypatch):
    url = "https://models.example.org"
    with pytest.raises(ProviderFailure, match="POLICY_DENIED"):
        Ollama("demo", 10, False, url).health()

    def stub(command, data, *args):
        assert json.loads(data)[0] == url
        return 0, b'{"models":[{"name":"demo"}]}', b""

    monkeypatch.setattr("vlp.script.ollama.run", stub)
    Ollama("demo", 10, True, url).health()


def test_cancelled(server):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(ProviderFailure, match="CANCELLED"):
        Ollama("demo", 10, False, server[0]).generate({"task": "creative_explanation"}, cancel)
