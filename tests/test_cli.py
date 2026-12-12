import pytest

from vlp.cli import main


def run(project, *args):
    return main(["--root", str(project.root), *args])


def test_script_review_status_flow(project, capsys):
    assert run(project, "script", "--series", "example", "ex01", "--offline") == 0
    assert run(project, "review", "--series", "example", "ex01") == 0
    out = capsys.readouterr().out
    assert "reviewed" in out and "s5-original" in out
    assert (project.root / "output/example/ex01/review.md").is_file()
    assert run(project, "status", "--series", "example") == 0
    assert "ex01       reviewed" in capsys.readouterr().out


def test_approve_requires_qa(project, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "ex01")
    run(project, "script", "--series", "example", "ex01", "--offline")
    assert run(project, "approve", "--series", "example", "ex01", "--by", "Prashant") == 2
    assert "only a qa_passed" in capsys.readouterr().err


@pytest.mark.parametrize(("action", "flags"), [("signoff", ["--all"]), ("approve", [])])
def test_approval_commands_refuse_noninteractive_stdin_but_allow_preview(project, capsys, monkeypatch, action, flags):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.delenv("VLP_ALLOW_NONINTERACTIVE_APPROVAL", raising=False)
    args = [action, "--series", "example", "ex01", "--by", "Reviewer", *flags]
    assert run(project, *args) == 2
    assert "requires an interactive terminal" in capsys.readouterr().err
    assert run(project, "--dry-run", *args) == 0
    assert "DRY RUN" in capsys.readouterr().out
    assert not (project.root / "output/example/state.json").exists()


def test_signoff_requires_matching_episode_id(project, capsys, monkeypatch):
    assert run(project, "script", "--series", "example", "ex01", "--offline") == 0
    assert run(project, "review", "--series", "example", "ex01") == 0
    capsys.readouterr()
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "ex02")
    args = ["signoff", "--series", "example", "ex01", "--by", "Reviewer", "--all"]
    assert run(project, *args) == 2
    output = capsys.readouterr()
    assert "state=reviewed" in output.out and "video SHA-256=" in output.out and "s5-original" in output.out
    assert "confirmation did not match" in output.err
    monkeypatch.setattr("builtins.input", lambda _: "ex01")
    assert run(project, *args) == 0
    assert "signed off ['s5-original']" in capsys.readouterr().out


def test_dry_run_upload_uploads_nothing(project, capsys):
    assert run(project, "--dry-run", "upload", "--series", "example") == 0
    assert "uploaded 0" in capsys.readouterr().out


def test_sources_init_dry_run_writes_nothing(project):
    assert run(project, "--dry-run", "sources", "init", "--exam", "e", "--class", "c", "--papers", "p",
               "--subjects", "s") == 0
    assert not (project.root / "sources/e").exists()


def test_missing_channel_config_is_a_clear_error(project, capsys):
    (project.root / "config/channel.yaml").unlink()
    assert run(project, "upload", "--series", "example") == 2
    assert "channel" in capsys.readouterr().err
