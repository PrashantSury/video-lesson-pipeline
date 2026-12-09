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


def test_approve_requires_qa(project, capsys):
    run(project, "script", "--series", "example", "ex01", "--offline")
    assert run(project, "approve", "--series", "example", "ex01", "--by", "Prashant") == 2
    assert "only a qa_passed" in capsys.readouterr().err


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
