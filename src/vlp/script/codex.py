"""Codex CLI account adapter. No API-key or writable-sandbox fallback."""

import shutil
import tempfile
from pathlib import Path
from threading import Event

from vlp.script.contract import ProviderFailure
from vlp.script.transport import LIMIT, decode, prompt, run

_DISABLED = ("shell_tool", "unified_exec", "plugins", "apps", "hooks", "multi_agent", "multi_agent_v2",
             "browser_use", "in_app_browser", "image_generation", "view_image")
_REQUIRED = (b"--ignore-user-config", b"--ephemeral", b"--disable", b"--output-last-message",
             b"--skip-git-repo-check", b"--sandbox", b"read-only", b"--cd")


def executable() -> list[str]:
    binary = shutil.which("codex")
    if not binary:
        raise ProviderFailure("BINARY_MISSING")
    if Path(binary).suffix.lower() in {".cmd", ".bat"}:
        raise ProviderFailure("UNSUPPORTED")
    return [binary]


class Codex:
    def __init__(self, model: str, timeout: float, external: bool):
        self.model = model
        self.timeout = timeout
        self.external = external
        self._ready = False

    def health(self) -> None:
        exe = executable()
        timeout = min(self.timeout, 10)
        code, help_text, _ = run([*exe, "exec", "--help"], b"", timeout)
        if code or any(flag not in help_text for flag in _REQUIRED):
            raise ProviderFailure("UNSUPPORTED")
        code, features, _ = run([*exe, "features", "list"], b"", timeout)
        names = {line.split()[0] for line in features.splitlines() if line.strip()}
        if code or any(name.encode() not in names for name in _DISABLED):
            raise ProviderFailure("UNSUPPORTED")
        code, out, err = run([*exe, "login", "status"], b"", timeout)
        if code or b"logged in using chatgpt" not in {line.strip().lower() for line in (out + b"\n" + err).splitlines()}:
            raise ProviderFailure("AUTH_REQUIRED")
        self._ready = True

    def generate(self, payload: dict[str, object], cancel: Event | None = None) -> object:
        if not self.external:
            raise ProviderFailure("POLICY_DENIED")
        if cancel and cancel.is_set():
            raise ProviderFailure("CANCELLED")
        if not self._ready:
            self.health()
        with tempfile.TemporaryDirectory() as folder:
            result = Path(folder) / "reply.json"
            command = [*executable(), "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
                       "--cd", folder, "--sandbox", "read-only", "-c", 'web_search="disabled"',
                       "-c", 'forced_login_method="chatgpt"', "--output-last-message", str(result)]
            for name in _DISABLED:
                command.extend(["--disable", name])
            if self.model:
                command.extend(["--model", self.model])
            code, _, err = run([*command, "-"], prompt(payload).encode(), self.timeout, cancel, cwd=folder)
            if code:
                msg = err.lower()
                if any(k in msg for k in (b"quota", b"usage limit", b"rate limit", b"429")):
                    raise ProviderFailure("QUOTA")
                if any(k in msg for k in (b"login", b"unauthorized", b"401")):
                    raise ProviderFailure("AUTH_REQUIRED")
                raise ProviderFailure("TRANSIENT")
            if not result.is_file() or result.is_symlink() or result.stat().st_size > LIMIT:
                raise ProviderFailure("INVALID_OUTPUT")
            return decode(result.read_bytes())
