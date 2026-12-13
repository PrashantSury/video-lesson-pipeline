from vlp.util import read_json


def test_batch(visual, capsys):
    v = visual
    bad = dict(v.d, id="absent", source="missing.pdf", name="bad.png")
    v.save(v.d, bad)
    assert v.run("crop", "--all", dry=True) == 1
    assert not v.png.parent.exists() and not v.lesson.with_suffix(".figures.status.json").exists()
    capsys.readouterr()
    assert v.run("crop", "--all") == 1
    log = capsys.readouterr().out
    assert log.index("absent:") < log.index("part:") and "prepared=1" in log and "failed=1" in log
    side = v.png.with_suffix(".provenance.json")
    old = side.read_bytes()
    assert v.run("list") == 0
    assert "absent: failed" in capsys.readouterr().out
    (v.root / "missing.pdf").write_bytes(v.source.read_bytes())
    assert v.run("crop", "--pending-only") == 0
    assert not (v.png.parent / "bad.png").exists()
    assert v.run("crop", "--retry-failed") == 0
    assert (v.png.parent / "bad.png").exists()
    assert v.run("crop", "--all") == 0 and side.read_bytes() == old
    assert v.run("crop", "--all", "--dpi", "200") == 1
    assert "stale=2" in capsys.readouterr().out
    assert v.run("crop", "--all", "--dpi", "200", "--force") == 0
    assert read_json(side)["dpi"] == 200
    v.png.write_bytes(b"edited")
    assert v.run("list") == 0
    assert "part: stale" in capsys.readouterr().out
    assert v.run("crop", "--all", "--name", "override.png") == 2
