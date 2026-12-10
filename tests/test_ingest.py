from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest
import yaml

from vlp.cli import main
from vlp.ingest import KnownTree, classify, infer_paper, say
from vlp.sources import init_tree

pymupdf = pytest.importorskip("pymupdf")
FONT = Path(__file__).resolve().parents[1] / "src/vlp/assets/fonts/Mukta-Regular.ttf"


def make_pdf(path: Path, *pages: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for text in pages or ("",):
        page = doc.new_page()
        page.insert_font(fontname="mukta", fontfile=str(FONT))
        for i, line in enumerate(text.splitlines()):
            page.insert_text((72, 72 + 24 * i), line, fontname="mukta", fontsize=16)
    doc.save(path)
    doc.close()
    return path


def run(project, *args: str) -> int:
    return main(["--root", str(project.root), *args])


def classify_one(name: str, text: str = "", root: Path | None = None):
    tree = KnownTree.load(root or Path("/nonexistent-sources"))
    det = classify(name, text, tree)
    det.paper = det.paper or infer_paper(det, tree)
    return det


# ---------------------------------------------------------------- classification (unit)
@pytest.mark.parametrize(("name", "text", "expected"), [
    ("msce_scholarship_class_4_marathi_syllabus.pdf", "",
     ("msce-scholarship", "class-4", "paper-1", "marathi", "syllabus")),
    ("scan001.pdf", "इयत्ता ४ थी शिष्यवृत्ती परीक्षा\nमराठी अभ्यासक्रम",
     ("msce-scholarship", "class-4", "paper-1", "marathi", "syllabus")),
    ("इ. ४ थी मराठी बालभारती पाठ्यपुस्तक.pdf", "", (None, "class-4", None, "marathi", "books")),
    ("इयत्ता पाचवी गणित पाठ्यपुस्तक.pdf", "", (None, "class-5", None, "maths", "books")),
    ("4th std english scholarship.pdf", "", ("msce-scholarship", "class-4", "paper-2", "english", None)),
    ("पेपर २ बुद्धिमत्ता नमुना प्रश्नपत्रिका.pdf", "", (None, None, "paper-2", "intelligence", "practice-papers")),
    ("scholarship paper ii intelligence mock test.pdf", "",
     ("msce-scholarship", None, "paper-2", "intelligence", "practice-papers")),
    ("MSCE-2026-A-marathi-question-paper.pdf", "",
     ("msce-scholarship", None, "paper-1", "marathi", "previous-papers")),
    ("2026-B-english.pdf", "महाराष्ट्र राज्य परीक्षा परिषद पुणे",
     ("msce-scholarship", None, "paper-2", "english", "previous-papers")),
    ("scholarship_class4_english_answer_key.pdf", "",
     ("msce-scholarship", "class-4", "paper-2", "english", "answer-keys")),
    ("scan.pdf", "शिष्यवृत्ती परीक्षा इयत्ता ४ थी अंतिम उत्तरसूची मराठी",
     ("msce-scholarship", "class-4", "paper-1", "marathi", "answer-keys")),
    ("class 8 navodaya mental ability.pdf", "", ("navodaya", "class-8", None, "intelligence", None)),
    ("nmms_class_8_science.pdf", "", ("nmms", "class-8", None, "science", None)),
    ("इंग्रजी व्याकरण.pdf", "", (None, None, None, "english", None)),
    ("random-download.pdf", "", (None, None, None, None, None)),
])
def test_classification(name, text, expected):
    d = classify_one(name, text)
    assert (d.exam, d.klass, d.paper, d.subject, d.kind) == expected


def test_filename_wins_over_page_text():
    d = classify_one("class-5-maths-syllabus.pdf", "इयत्ता ४ थी मराठी पाठ्यपुस्तक")
    assert (d.klass, d.subject, d.kind) == ("class-5", "maths", "syllabus")


def test_two_subjects_on_the_page_are_ambiguous():
    d = classify_one("scan.pdf", "शिष्यवृत्ती परीक्षा इयत्ता ४ थी पेपर १ (मराठी व गणित) प्रश्नपत्रिका")
    assert d.subject is None and d.ambiguous["subject"] == ["marathi", "maths"]
    assert (d.exam, d.klass, d.paper, d.kind) == ("msce-scholarship", "class-4", "paper-1", "previous-papers")


def test_short_it_abbreviation_only_from_filename():
    assert classify_one("scholarship_IT_paper.pdf").subject == "intelligence"
    assert classify_one("scan.pdf", "read it carefully").subject is None


def test_existing_exam_yaml_and_paper_yaml_are_used(tmp_path):
    root = tmp_path / "sources"
    init_tree(root, "state-talent", "class-8", ["paper-a"], ["science"])
    init_tree(root, "state-talent", "class-8", ["paper-b"], ["maths", "science"])
    (root / "state-talent/exam.yaml").write_text(yaml.safe_dump({"name": "State Talent Search"}), encoding="utf-8")
    d = classify_one("state talent search class 8 maths textbook.pdf", root=root)
    assert (d.exam, d.klass, d.paper, d.subject, d.kind) == ("state-talent", "class-8", "paper-b", "maths", "books")
    d = classify_one("state talent search class 8 science notes.pdf", root=root)
    assert d.paper is None  # science is in both papers, so no guess


# ---------------------------------------------------------------- ingest (integration)
def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture
def inbox(project) -> Path:
    box = project.root / "sources/inbox"
    box.mkdir(parents=True)
    return box


def test_dry_run_previews_and_touches_nothing(project, inbox, capsys):
    make_pdf(inbox / "syllabus.pdf", "इयत्ता ४ थी शिष्यवृत्ती परीक्षा मराठी अभ्यासक्रम")
    before = snapshot(project.root / "sources")
    assert run(project, "--dry-run", "sources", "ingest") == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out
    assert "sources/msce-scholarship/class-4/paper-1/marathi/syllabus/syllabus.pdf" in out
    assert snapshot(project.root / "sources") == before


def test_ingest_scaffolds_moves_and_indexes(project, inbox, capsys):
    make_pdf(inbox / "syllabus.pdf", "इयत्ता ४ थी शिष्यवृत्ती परीक्षा मराठी अभ्यासक्रम")
    make_pdf(inbox / "मराठी_बालभारती_book.pdf", "इयत्ता ४ थी शिष्यवृत्ती मराठी बालभारती पाठ्यपुस्तक")
    (inbox / "notes-ignored.txt").write_text("x", encoding="utf-8")  # stays: no exam/class/paper
    (inbox / ".hidden.pdf").write_bytes(b"%PDF")
    assert run(project, "sources", "ingest") == 0
    subject = project.root / "sources/msce-scholarship/class-4/paper-1/marathi"
    assert (subject / "syllabus/syllabus.pdf").is_file()
    assert (subject / "books/मराठी_बालभारती_book.pdf").is_file()
    assert (subject / "answer-keys/README.md").is_file()  # scaffolded by init_tree
    assert (project.root / "sources/msce-scholarship/exam.yaml").is_file()
    assert not (inbox / "syllabus.pdf").exists()
    assert (inbox / "notes-ignored.txt").exists() and (inbox / ".hidden.pdf").exists()
    index = json.loads((subject / "index.json").read_text(encoding="utf-8"))
    paths = {d["path"]: d for d in index["documents"]}
    assert "syllabus/syllabus.pdf" in paths and "books/मराठी_बालभारती_book.pdf" in paths
    assert "अभ्यासक्रम" in paths["syllabus/syllabus.pdf"]["pages"][0]["text"]
    out = capsys.readouterr().out
    assert "moved" in out and "indexed" in out


def test_ambiguous_pdf_stays_then_overrides_file_it(project, inbox, capsys):
    make_pdf(inbox / "download.pdf", "hello world")
    assert run(project, "sources", "ingest") == 0
    out = capsys.readouterr().out
    assert (inbox / "download.pdf").exists()
    assert "could not detect: exam, class, paper, subject, kind" in out
    assert "vlp sources ingest --exam <exam>" in out
    assert run(project, "sources", "ingest", "--exam", "msce-scholarship", "--class", "4", "--subject", "marathi",
               "--kind", "notes") == 0
    assert (project.root / "sources/msce-scholarship/class-4/paper-1/marathi/notes/download.pdf").is_file()
    assert not (inbox / "download.pdf").exists()


def test_duplicate_and_conflict(project, inbox, capsys):
    dest = project.root / "sources/msce-scholarship/class-4/paper-1/marathi/syllabus/s.pdf"
    make_pdf(dest, "same")
    shutil.copy2(dest, inbox / "s.pdf")  # byte-identical copy
    assert run(project, "sources", "ingest", "--exam", "msce-scholarship", "--class", "class-4",
               "--subject", "marathi", "--kind", "syllabus") == 0
    assert "duplicate" in capsys.readouterr().out
    assert (inbox / "s.pdf").exists()

    (inbox / "s.pdf").unlink()
    make_pdf(inbox / "s.pdf", "different content")
    old = dest.read_bytes()
    run(project, "sources", "ingest", "--exam", "msce-scholarship", "--class", "class-4", "--subject", "marathi",
        "--kind", "syllabus")
    assert "conflict" in capsys.readouterr().out
    assert (inbox / "s.pdf").exists() and dest.read_bytes() == old

    run(project, "sources", "ingest", "--exam", "msce-scholarship", "--class", "class-4", "--subject", "marathi",
        "--kind", "syllabus", "--force")
    assert not (inbox / "s.pdf").exists() and dest.read_bytes() != old


def test_copy_keeps_original_in_inbox(project, inbox):
    make_pdf(inbox / "class 4 scholarship marathi syllabus.pdf", "")
    assert run(project, "sources", "ingest", "--copy", "--no-index") == 0
    assert (inbox / "class 4 scholarship marathi syllabus.pdf").exists()
    subject = project.root / "sources/msce-scholarship/class-4/paper-1/marathi"
    assert (subject / "syllabus/class 4 scholarship marathi syllabus.pdf").is_file()
    assert not (subject / "index.json").exists()


def test_txt_file_and_custom_inbox(project, tmp_path):
    other = tmp_path / "drop"
    other.mkdir()
    (other / "msce_class_4_maths_practice_worksheet.txt").write_text("सराव", encoding="utf-8")
    assert run(project, "sources", "ingest", "--inbox", str(other)) == 0
    assert (project.root / "sources/msce-scholarship/class-4/paper-1/maths/practice-papers"
            / "msce_class_4_maths_practice_worksheet.txt").is_file()


def test_bad_override_is_a_clear_error(project, inbox, capsys):
    assert run(project, "sources", "ingest", "--exam", "../escape") == 2
    assert "simple folder name" in capsys.readouterr().err


def test_output_is_cp1252_safe():
    buf = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    say("moved  मराठी_अभ्यासक्रम.pdf -> sources/x", buf)
    buf.flush()
    assert b"moved" in buf.buffer.getvalue()


def test_inbox_readme_is_tracked_and_drops_are_ignored():
    import subprocess

    repo = Path(__file__).resolve().parents[1]
    assert (repo / "sources/inbox/README.md").is_file()
    assert subprocess.run(["git", "check-ignore", "-q", "sources/inbox/README.md"], cwd=repo).returncode == 1
    for name in ("a.pdf", "a.txt", "a.md", "a.json", "a.png"):
        assert subprocess.run(["git", "check-ignore", "-q", f"sources/inbox/{name}"], cwd=repo).returncode == 0
