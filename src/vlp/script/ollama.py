"""Ollama JSON generation over a single configured origin, without redirects."""

import json
import sys
from pathlib import Path
from threading import Event
from typing import Any
from urllib.parse import urlsplit

from vlp.script.contract import FailureCode, ProviderFailure
from vlp.script.transport import LIMIT, decode, prompt, run

_ERRORS: dict[int, FailureCode] = {
    11: "AUTH_REQUIRED", 12: "MODEL_MISSING", 13: "QUOTA", 14: "TRANSIENT",
    15: "INVALID_OUTPUT", 16: "TIMEOUT", 17: "UNREACHABLE",
}


class Ollama:
    def __init__(self, model: str, timeout: float, external: bool, endpoint: str):
        try:
            url = urlsplit(endpoint)
            local = url.hostname in {"127.0.0.1", "localhost", "::1"}
            if (not url.hostname or url.username is not None or url.query or url.fragment or url.port == 0
                    or url.path not in ("", "/") or url.scheme not in {"http", "https"}
                    or (not local and url.scheme != "https") or any(c.isspace() for c in endpoint)):
                raise ValueError
        except ValueError:
            raise ProviderFailure("POLICY_DENIED") from None
        self.local = local
        self.endpoint = endpoint
        self.model = model
        self.timeout = timeout
        self.external = external

    def _request(self, body: dict[str, Any] | None, cancel: Event | None = None) -> dict[str, Any]:
        if not self.external and (not self.local or self.model.lower().endswith((":cloud", "-cloud"))):
            raise ProviderFailure("POLICY_DENIED")
        if not self.model:
            raise ProviderFailure("NOT_CONFIGURED")
        timeout = self.timeout if body else min(self.timeout, 10)
        data = json.dumps([self.endpoint, body, timeout, LIMIT]).encode()
        code, raw, _ = run([sys.executable, "-I", str(Path(__file__).with_name("_ollama_http.py"))],
                           data, timeout, cancel)
        if code:
            raise ProviderFailure(_ERRORS.get(code, "TRANSIENT"))
        return decode(raw)

    def health(self) -> None:
        models = self._request(None).get("models")
        if not isinstance(models, list):
            raise ProviderFailure("INVALID_OUTPUT")
        names = {m.get("name") for m in models if isinstance(m, dict) and isinstance(m.get("name"), str)}
        if self.model not in names and self.model + ":latest" not in names:
            raise ProviderFailure("MODEL_MISSING")

    def generate(self, payload: dict[str, object], cancel: Event | None = None) -> object:
        reply = self._request({"model": self.model, "prompt": prompt(payload), "stream": False,
                               "format": "json", "options": {"temperature": 0}}, cancel)
        if (reply.get("done") is not True or reply.get("done_reason") == "length"
                or not isinstance(reply.get("response"), str)):
            raise ProviderFailure("INVALID_OUTPUT")
        return decode(reply["response"])
