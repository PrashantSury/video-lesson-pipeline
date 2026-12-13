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


def test_preview(visual):
    from vlp.figure_preview import preview

    v = visual
    name = "\u092e\u0930\u093e\u0920\u0940.pdf"
    v.source.rename(v.root / name)
    v.save(dict(v.d, source=name))
    assert v.run("crop", "--all") == 0
    original = {p: p.read_bytes() for p in v.png.parent.iterdir()}
    sheet = v.out / "figures-contact-sheet.png"
    assert v.run("preview", "--lines", dry=True) == 0 and not sheet.exists()
    report = preview(v.series, "ex01", lines=True, dry_run=False)
    assert not report.missing_glyphs
    assert sheet.read_bytes() != (v.out / "figures-lines.png").read_bytes()
    assert all(p.read_bytes() == data for p, data in original.items())
