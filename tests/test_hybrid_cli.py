import pytest

from vlp.cli import build_parser, main
from vlp.lessons.lesson import LessonError
from vlp.script.hybrid import Router
from vlp.script.providers import get_provider


@pytest.mark.parametrize("provider", ["codex", "ollama", "hybrid"])
def test_modes(provider):
    args = build_parser().parse_args(["script", "--series", "example", "ex01", "--provider", provider])
    assert get_provider(args.provider, {}).name == provider
    with pytest.raises(SystemExit):
        build_parser().parse_args(["script", "--series", "example", "ex01", "--provider", provider,
                                   "--plan-only", "--use-plan"])


@pytest.mark.parametrize("cfg", [
    {"hybrid": {"misspelled": []}}, {"hybrid": {"slide_planning": "codex"}}, {"codex": {"timeout_s": 0}},
    {"codex": {"model": "--anything"}}, {"ollama": {"endpoint": "https://user:secret@host"}},
    {"ollama": {"endpoint": "http://example.org"}}, {"ollama": {"timeout_s": True}},
])
def test_config_errors_are_redacted(cfg):
    with pytest.raises(LessonError) as exc:
        Router(cfg)
    assert "secret" not in str(exc.value)


def test_status_cli(project, monkeypatch, capsys):
    monkeypatch.setattr("vlp.script.codex.Codex.health", lambda self: None)
    assert main(["--root", str(project.root), "providers", "status"]) == 0
    out = capsys.readouterr().out
    assert "external processing disabled" in out and "NOT_CONFIGURED" in out
