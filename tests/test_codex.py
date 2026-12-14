import sys

import pytest

from vlp.script import codex
from vlp.script.contract import ProviderFailure


@pytest.fixture
def binary(tmp_path, monkeypatch):
    path = tmp_path / "fake.py"
    monkeypatch.setattr(codex, "executable", lambda: [sys.executable, str(path)])
    monkeypatch.setenv("OPENAI_API_KEY", "never-forward")
    path.write_text(f"""
import os, sys
from pathlib import Path
args = sys.argv[1:]
assert "OPENAI_API_KEY" not in os.environ
if "--help" in args:
    print({b" ".join(codex._REQUIRED).decode()!r})
elif "features" in args:
    print({chr(10).join(codex._DISABLED)!r})
elif "login" in args:
    print("Logged in using ChatGPT")
else:
    assert args[-1] == "-" and "--ephemeral" in args and "--ignore-user-config" in args
    assert args[args.index("--sandbox")+1] == "read-only" and "shell_tool" in args
    # Windows TEMP may use the 8.3 alias for the runner's profile.
    assert Path.cwd().samefile(args[args.index("--cd")+1])
    assert b"example question" in sys.stdin.buffer.read()
    Path(args[args.index("--output-last-message")+1]).write_text('{{"why":"ok"}}')
""", encoding="utf-8")
    return path


def test_account_and_isolation(binary):
    assert codex.Codex("demo", 10, True).generate({"task": "creative_explanation", "question": "example question"}) == {
        "why": "ok"}


@pytest.mark.parametrize(("original", "replacement", "error"), [
    ("Logged in using ChatGPT", "API key", "AUTH_REQUIRED"),
    ("Logged in using ChatGPT", "Not logged in using ChatGPT", "AUTH_REQUIRED"),
    ("--ephemeral", "missing", "UNSUPPORTED"),
    ('{"why":"ok"}', "broken", "INVALID_OUTPUT"),
])
def test_reject_bad_cli(binary, original, replacement, error):
    binary.write_text(binary.read_text("utf-8").replace(original, replacement), encoding="utf-8")
    with pytest.raises(ProviderFailure, match=error):
        codex.Codex("", 10, True).generate({"task": "creative_explanation", "question": "example question"})


def test_binary_missing(monkeypatch):
    monkeypatch.setattr(codex.shutil, "which", lambda _: None)
    with pytest.raises(ProviderFailure, match="BINARY_MISSING"):
        codex.Codex("", 10, True).health()
