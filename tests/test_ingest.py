from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest
import yaml

from vlp.cli import main
from vlp.sources.ingest import KnownTree, classify, infer_paper, say
from vlp.sources.sources import init_tree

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


def test_invalid_pdf_rejected_and_combined_paper_routed_via_catalog(project, inbox):
    from vlp.sources.ingest import ingest, inspect_source
    from vlp.sources.source_catalog import SourceCatalog

    root = project.root / "sources"
    (root / "msce-scholarship/exam.yaml").parent.mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/exam.yaml").write_text(
        yaml.safe_dump({"name": "MSCE Scholarship", "medium": ["marathi", "english"]}), encoding="utf-8"
    )
    (root / "msce-scholarship/class-4").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/class-4/class.yaml").write_text(
        yaml.safe_dump({"papers": ["paper-1", "paper-2"], "subjects": ["marathi", "maths", "english", "intelligence"]}),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4/paper-1").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/class-4/paper-1/paper.yaml").write_text(
        yaml.safe_dump({"subjects": {"marathi": {}, "maths": {}}, "sets": ["A", "B"]}), encoding="utf-8"
    )
    (root / "msce-scholarship/class-4/paper-2").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/class-4/paper-2/paper.yaml").write_text(
        yaml.safe_dump({"subjects": {"english": {}, "intelligence": {}}, "sets": ["A", "B"]}), encoding="utf-8"
    )

    # Synthetic filename classification checks matching reference patterns (without fabricating real PDF bytes)
    d1 = classify_one("4TH_1_MARATHI_MEDIUM_FL.pdf", "MSCE Scholarship syllabus", root=root)
    assert (d1.exam, d1.klass, d1.paper, d1.subject, d1.kind) == (
        "msce-scholarship", "class-4", "paper-1", "marathi", "syllabus"
    )
    d2 = classify_one("4TH_2_MARATHI_MEDIUM_MATHS.pdf", "MSCE Scholarship syllabus", root=root)
    assert (d2.exam, d2.klass, d2.paper, d2.subject, d2.kind) == (
        "msce-scholarship", "class-4", "paper-1", "maths", "syllabus"
    )
    d3 = classify_one("4TH_3_OTHERTHAN_ENGLISH_MEDIUM_TL.pdf", "MSCE Scholarship syllabus", root=root)
    assert (d3.exam, d3.klass, d3.paper, d3.subject, d3.kind) == (
        "msce-scholarship", "class-4", "paper-2", "english", "syllabus"
    )
    d4 = classify_one("4TH_4_MARATHI_MEDIUM_IQ.pdf", "MSCE Scholarship syllabus", root=root)
    assert (d4.exam, d4.klass, d4.paper, d4.subject, d4.kind) == (
        "msce-scholarship", "class-4", "paper-2", "intelligence", "syllabus"
    )
    d_p2 = classify_one("CCC_0102_4th_Marathi-II-26_-_A.pdf", "MSCE Scholarship (PSE)", root=root)
    assert (d_p2.exam, d_p2.klass, d_p2.paper, d_p2.year, d_p2.set_id) == (
        "msce-scholarship", "class-4", "paper-2", 2026, "A"
    )

    # Corrupt PDF + valid combined Paper 1 PDF in inbox
    (inbox / "bad.pdf").write_bytes(b"not-a-pdf-body")
    combo = make_pdf(inbox / "0101_4th_MarathiI-P-1_26_A.pdf", "MSCE (PSE) Paper 1 Marathi Maths question paper")
    preview = inspect_source(combo, root)
    assert preview.valid_pdf and preview.config_valid
    assert preview.detection.scope == "paper" and set(preview.detection.subjects) == {"marathi", "maths"}
    assert preview.proposed_path == (
        "msce-scholarship/class-4/paper-1/previous-papers/year-2026/medium-marathi/set-A/0101_4th_MarathiI-P-1_26_A.pdf"
    )

    cat = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=True)
    res = ingest(root, inbox=inbox, catalog=cat)
    by_name = {it.path.name: it for it in res.items}
    assert by_name["bad.pdf"].action == "invalid" and (inbox / "bad.pdf").is_file()
    moved = by_name["0101_4th_MarathiI-P-1_26_A.pdf"]
    assert moved.action == "moved" and moved.source_id
    assert (root / preview.proposed_path).is_file()
    rec = cat.get(moved.source_id)
    from vlp.research.local import load_index

    assert rec["indexing_status"] == "indexed" and not res.index_errors
    for subject in ("maths", "marathi"):
        combined = load_index(root / "msce-scholarship/class-4/paper-1" / subject)
        assert combined["documents"][0]["sha256"] == rec["sha256"]
    assert rec is not None and {s["subject"] for s in rec["scopes"] if s["subject"]} == {"marathi", "maths"}


def test_ingest_board_textbook_and_cross_channel_duplicate(project, inbox):
    from vlp.sources.ingest import ingest
    from vlp.sources.source_catalog import SourceCatalog

    root = project.root / "sources"
    (root / "msce-scholarship").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/exam.yaml").write_text(
        yaml.safe_dump({
            "name": "MSCE Scholarship",
            "medium": "marathi",
            "book_sources": [{"board": "balbharati", "medium": "marathi", "class": ["class-4"], "subjects": ["maths"]}],
        }),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/class-4/class.yaml").write_text(
        yaml.safe_dump({"papers": ["paper-1"], "subjects": ["maths"]}), encoding="utf-8"
    )
    (root / "msce-scholarship/class-4/paper-1").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/class-4/paper-1/paper.yaml").write_text(
        yaml.safe_dump({"subjects": {"maths": {}}}), encoding="utf-8"
    )

    cat = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=True)
    first = make_pdf(inbox / "Math Book.pdf", "MSCE Scholarship Std 4 Maths textbook")
    res1 = ingest(root, inbox=inbox, catalog=cat)
    assert len(res1.items) == 1 and res1.items[0].action == "moved"
    shared = root / "boards/balbharati/class-4/marathi/maths/Math Book.pdf"
    assert shared.is_file() and not first.exists()
    assert not res1.index_errors and res1.indexed == [shared.parent]
    assert cat.get(res1.items[0].source_id)["indexing_status"] == "indexed"
    assert json.loads((shared.parent / "index.json").read_text(encoding="utf-8"))["documents"][0]["folder"] == "books"

    # Renamed copy in inbox must deduplicate against SourceCatalog rather than creating a second file
    shutil.copy2(shared, inbox / "Balbharati-Math-Std4.pdf")
    res2 = ingest(root, inbox=inbox, catalog=cat)
    assert len(res2.items) == 1 and res2.items[0].action == "duplicate"
    assert len(list((root / "boards").rglob("*.pdf"))) == 1
