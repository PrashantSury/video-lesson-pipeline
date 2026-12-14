from pathlib import Path

import yaml

from vlp.cli import build_parser
from vlp.script.hybrid import Router
from vlp.script.providers import get_provider

ROOT = Path(__file__).resolve().parents[1]


def test_example_config():
    cfg = yaml.safe_load((ROOT / "config/llm.example.yaml").read_text("utf-8"))
    assert cfg["provider"] == "manual"
    assert Router(cfg).allowed == {"ollama"}
    for name in ("hybrid", "ollama", "codex"):
        assert get_provider(name, cfg).name == name


def test_guide_commands():
    commands = [line for line in (ROOT / "docs/autopilot/PROVIDERS.md").read_text("utf-8").splitlines()
                if line.startswith("vlp ")]
    assert "vlp providers status" in commands
    assert all(any("--provider " + name in cmd for cmd in commands) for name in ("hybrid", "codex", "ollama"))
    for line in commands:
        build_parser().parse_args(line.split()[1:])
