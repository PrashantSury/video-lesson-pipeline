import hashlib
import sys
from pathlib import Path

import pytest

from vlp.lessons.exam_registry import load_level
from vlp.sources.source_destinations import board_book, legacy_subject_path, resolve_destination


@pytest.fixture
def level(tmp_path):
    folder = tmp_path / "demo" / "junior"
    folder.mkdir(parents=True)
    (folder.parent / "exam.yaml").write_text("medium: marathi")
    (folder / "class.yaml").write_text("papers: [p1, p2]\nstages: [local, final]")
    for pid, stage in (("p1", "local"), ("p2", "final")):
        (folder / pid).mkdir()
        (folder / pid / "paper.yaml").write_text(
            f"name: Theory\nstage: {stage}\nsets: [A, B]\nsubjects: {{maths: {{}}, marathi: {{}}}}\nresources: {{book: false}}"
        )
    return load_level(tmp_path, "demo", "junior")


def test_combined(tmp_path, level):
    def plan(subjects):
        return resolve_destination(
            tmp_path,
            level,
            "previous-papers",
            "Paper.PDF",
            scope="paper",
            stage="local",
            paper="Theory",
            subjects=subjects,
            year=2026,
            medium="marathi",
            set_id="A",
        )

    result = plan(("maths", "marathi"))
    assert result.relative_path == plan(("marathi", "maths")).relative_path
    assert result.relative_path.as_posix() == "demo/junior/p1/previous-papers/year-2026/medium-marathi/set-A/Paper.pdf"
    assert result.original_filename == "Paper.PDF"
    assert result.subjects == ("maths", "marathi")
    assert result.status == "new"
    assert not (tmp_path / result.relative_path).parent.exists()


def test_versions(tmp_path, level):
    paths = {
        resolve_destination(
            tmp_path, level, "answer-keys", "key.pdf", scope="paper", paper="p1", set_id="B", version=v
        ).relative_path
        for v in ("provisional", "final", "revised-1")
    }
    assert len(paths) == 3
    assert all(p.parent.parent.name == "set-B" for p in paths)


def test_board_conflicts(tmp_path):
    def plan(digest=None):
        return board_book(tmp_path, "board", "junior", "marathi", "maths", "book.pdf", digest=digest)

    dest = plan()
    assert dest.relative_path.as_posix() == "boards/board/junior/marathi/maths/book.pdf"
    file = tmp_path / dest.relative_path
    file.parent.mkdir(parents=True)
    file.write_bytes(b"fixture")
    assert plan(hashlib.sha256(b"fixture").hexdigest()).status == "duplicate"
    assert plan("0" * 64).status == plan().status == "conflict"
    assert file.read_bytes() == b"fixture"


@pytest.mark.parametrize(
    "scope,stage,folder",
    [
        ("exam", None, "demo"),
        ("level", None, "demo/junior"),
        ("stage", "final", "demo/junior/stages/final"),
    ],
)
def test_syllabus(tmp_path, level, scope, stage, folder):
    result = resolve_destination(tmp_path, level, "syllabus", "s.pdf", scope=scope, stage=stage)
    assert result.relative_path.as_posix() == folder + "/syllabus/s.pdf"


def test_dashboard_compatibility(tmp_path, level):
    mapping = dict(exam="demo", paper="p1", subject="maths", **{"class": "junior"})
    path = legacy_subject_path(tmp_path, mapping, "notes", "Old.PDF")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"original")
    result = resolve_destination(tmp_path, level, "notes", "Old.PDF", scope="subject", paper="p1", subjects=("maths",))
    assert tmp_path / result.relative_path == path
    assert result.status == "conflict"


@pytest.mark.parametrize(
    "name",
    [
        r"..\x.pdf",
        "../x.pdf",
        "/x.pdf",
        "x:stream.pdf",
        "NUL.pdf",
        "con.a.pdf",
        "x.pdf ",
        "abc.txt",
        ".pdf",
        "a\x00b.pdf",
        "a?.pdf",
    ],
)
def test_bad_filenames(tmp_path, name):
    with pytest.raises(ValueError):
        board_book(tmp_path, "board", "level", "medium", "subject", name)


@pytest.mark.parametrize(
    "options",
    [
        {"paper": "Theory"},
        {"stage": "missing"},
        {"subjects": ("unknown",)},
        {"subjects": ("maths", "maths")},
        {"set_id": "C"},
        {"medium": "english"},
        {"year": True},
        {"version": "../x"},
        {"scope": "unknown"},
        {"scope": "subject", "subjects": ("maths", "marathi")},
        {"paper": None},
        {"scope": "level"},
        {"scope": "subject", "subjects": ("maths",), "kind": "books"},
    ],
)
def test_reject_invalid_routes(tmp_path, level, options):
    with pytest.raises(ValueError):
        resolve_destination(
            tmp_path, level, filename="x.pdf", **{"scope": "paper", "paper": "p1", "kind": "answer-keys", **options}
        )


def test_board_traversal(tmp_path):
    with pytest.raises(ValueError):
        board_book(tmp_path, "..", "level", "medium", "subject", "x.pdf")


def test_linked_folder(tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    link = tmp_path / "boards"
    try:
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("linked folders unavailable")
    with pytest.raises(ValueError, match="Linked"):
        board_book(tmp_path, "board", "level", "medium", "subject", "x.pdf")


def test_symlink_mode_even_without_windows_privileges(tmp_path, monkeypatch):
    import os
    import stat

    original = Path.lstat

    def fake(path):
        if path.name == "x.pdf":
            return os.stat_result((stat.S_IFLNK, *([0] * 9)))
        return original(path)

    monkeypatch.setattr(Path, "lstat", fake)
    with pytest.raises(ValueError, match="Linked"):
        board_book(tmp_path, "board", "level", "medium", "subject", "x.pdf")


def test_reparse_point_attribute_rejected_without_os_junction(tmp_path, monkeypatch):
    import stat

    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    original = Path.lstat

    class ReparseInfo:
        st_mode = stat.S_IFDIR | 0o755
        st_file_attributes = reparse

    def fake(path):
        if path.name == "boards":
            return ReparseInfo()
        return original(path)

    monkeypatch.setattr(Path, "lstat", fake)
    with pytest.raises(ValueError, match="Linked"):
        board_book(tmp_path, "board", "level", "medium", "subject", "x.pdf")


def test_nfc_filename_normalization_and_legacy_checks(tmp_path):
    import unicodedata

    nfd = unicodedata.normalize("NFD", "का\u0902.PDF")
    dest = board_book(tmp_path, "board", "junior", "marathi", "maths", nfd)
    assert dest.relative_path.name == unicodedata.normalize("NFC", "का\u0902") + ".pdf"
    assert dest.original_filename == nfd
    mapping = dict(exam="demo", paper="p1", subject="maths", **{"class": "junior"})
    with pytest.raises(ValueError, match="Invalid source kind"):
        legacy_subject_path(tmp_path, mapping, "practice-answers", "x.pdf")
