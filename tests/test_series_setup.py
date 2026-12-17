"""New series, lessons from the textbook and Add PDF on the Planner. Synthetic sources and books only."""

import json
import threading
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import pytest
import yaml

from test_dashboard_sources import pdf_bytes, request, token_for
from textbook_fixtures import make_book
from vlp.config import Project
from vlp.dashboard.app import create_server
from vlp.dashboard.planner import Plan, PlanError
from vlp.dashboard.series_setup import (
    SetupError,
    catalog,
    chapter_records,
    create_series,
    series_files,
    textbook_chapters,
    textbook_destination,
)

EXAM = """name: "Demo Scholarship"
medium: marathi
book_sources:
  - board: balbharati
    medium: marathi
    class: [class-4]
    subjects: [marathi, maths]
"""


@pytest.fixture
def sources(project: Project):
    root = project.root / "sources"
    exam = root / "demo-exam"
    (exam / "class-4" / "paper-1" / "marathi" / "syllabus").mkdir(parents=True)
    (exam / "class-4" / "paper-1" / "maths").mkdir(parents=True)
    (exam / "exam.yaml").write_text(EXAM, encoding="utf-8")
    (exam / "class-4" / "class.yaml").write_text("papers: [paper-1]\nsubjects: [marathi, maths]\n", encoding="utf-8")
    (exam / "class-4" / "paper-1" / "paper.yaml").write_text("subjects: {}\n", encoding="utf-8")
    (root / "boards").mkdir()
    (root / "inbox").mkdir()
    make_book(root / "boards/balbharati/class-4/marathi/marathi/book.pdf", garble=True)
    return root


def test_catalog_lists_exam_tree_and_linked_textbooks(project, sources):
    data = catalog(project)
    exam = next(e for e in data["exams"] if e["key"] == "demo-exam")
    assert exam["label"] == "Demo Scholarship" and exam["language"] == "mr"
    subjects = exam["classes"][0]["papers"][0]["subjects"]
    books = {s["key"]: [(b["label"], b["found"]) for b in s["books"]] for s in subjects}
    assert books == {"marathi": [("Balbharati Class 4 Marathi", True)],
                     "maths": [("Balbharati Class 4 Maths (Marathi medium)", False)]}
    assert all(e["key"] not in {"boards", "inbox"} for e in data["exams"])


def test_create_series_is_safe_and_never_overwrites(project, sources):
    key, created, _ = create_series(project, "demo-exam", "class-4", "paper-1", "maths", "mr")
    assert (key, created) == ("demo-exam-class-4-paper-1-maths", True)
    path = project.root / "content/series" / f"{key}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["sources"] == {"exam": "demo-exam", "class": "class-4", "paper": "paper-1", "subject": "maths"}
    assert data["episodes"] == [] and data["style"]["qa"] == {"duration_min": 180, "duration_max": 420}
    before = path.read_bytes()
    assert create_series(project, "demo-exam", "class-4", "paper-1", "maths", "mr")[1] is False
    assert path.read_bytes() == before
    for bad in (("../etc", "class-4", "paper-1", "maths", "mr"), ("demo-exam", "class-4", "paper-1", "../x", "mr"),
                ("demo-exam", "class-9", "paper-1", "maths", "mr"), ("demo-exam", "class-4", "paper-1", "maths", "xx")):
        with pytest.raises(SetupError):
            create_series(project, *bad)


def test_chapters_listed_from_textbook_and_added_as_lessons(project, sources):
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "marathi", "mr")
    series = project.series(key)
    (series.subject_dir / "syllabus" / "syllabus.txt").write_text("१. पहिला धडा\n२. कौतुकाची थाप\n३. वाचन कौशल्य\n",
                                                                   encoding="utf-8")
    data = textbook_chapters(series, allow_ocr=False)
    assert data["problem"] is None
    assert [(c["number"], c["title"], c["pages"], c["on_syllabus"]) for c in data["chapters"]] == [
        (1, "पहिला धडा", "1–2", True), (2, "पावसाची गंमत (कविता)", "3–4", False), (3, "कौतुकाची थाप", "5–8", True)]
    assert data["syllabus"]["missing"] == ["वाचन कौशल्य"]
    plan = Plan(project, key)
    refs = [data["chapters"][0]["ref"], data["chapters"][2]["ref"]]
    plan.change({"action": "add_chapters", "chapters": json.dumps(refs), "rev": plan.rev})
    assert plan.result == {"message": "Added 2 lessons from the textbook."}
    episodes = project.series(key).data["episodes"]
    assert [(e["id"], e["topic"]) for e in episodes] == [("lesson-01", "पहिला धडा"), ("lesson-02", "कौतुकाची थाप")]
    assert episodes[1]["textbook"] == {"ref": refs[1], "file": "boards/balbharati/class-4/marathi/marathi/book.pdf",
                                       "chapter": 3, "pages": [5, 8], "pdf_pages": [7, 10]}
    again = textbook_chapters(project.series(key), allow_ocr=False)
    assert [c["already"] for c in again["chapters"]] == [True, False, True]
    plan = Plan(project, key)
    with pytest.raises(PlanError, match="already in this series"):
        plan.change({"action": "add_chapters", "chapters": json.dumps(refs[:1]), "rev": plan.rev})
    with pytest.raises(PlanError):
        plan.change({"action": "add_chapters", "chapters": json.dumps(["../../x"]), "rev": plan.rev})


def test_chapter_records_reject_unknown_refs(project, sources):
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "marathi", "mr")
    with pytest.raises(SetupError, match="changed"):
        chapter_records(project.series(key), ["0123456789ab-1"])
    with pytest.raises(SetupError):
        chapter_records(project.series(key), [])


def test_missing_textbook_and_unlinked_exam_say_so_plainly(project, sources):
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "maths", "mr")
    data = textbook_chapters(project.series(key), allow_ocr=False)
    assert data["chapters"] == []
    assert data["problem"] == ("The textbook for this series isn't on this PC yet: Balbharati Class 4 Maths "
                               "(Marathi medium). Add it with Add PDF → Textbook.")
    example = textbook_chapters(project.series("example"), allow_ocr=False)
    assert example["chapters"] == [] and example["problem"]


def test_series_files_and_textbook_destination(project, sources):
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "marathi", "mr")
    series = project.series(key)
    (series.subject_dir / "syllabus" / "syllabus.pdf").write_bytes(pdf_bytes())
    files = series_files(series)
    assert files["textbooks"][0]["files"] == ["book.pdf"]
    assert files["exam_files"] == [{"kind": "Syllabus", "name": "syllabus.pdf"}]
    assert textbook_destination(series) == sources / "boards/balbharati/class-4/marathi/marathi"


@pytest.fixture
def dashboard(project):
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(3)


def post_form(server, path, fields):
    body = urlencode(fields).encode()
    return request(server, "POST", path, body, {
        "Origin": f"http://127.0.0.1:{server.server_port}", "Content-Type": "application/x-www-form-urlencoded",
        "Content-Length": str(len(body)),
    })


def test_setup_endpoints_create_list_and_need_csrf(project, sources, dashboard):
    status, body = request(dashboard, "GET", "/api/setup/catalog")
    assert status == 200 and any(e["key"] == "demo-exam" for e in json.loads(body)["exams"])
    fields = {"exam": "demo-exam", "class": "class-4", "paper": "paper-1", "subject": "marathi", "language": "mr"}
    status, _ = post_form(dashboard, "/api/setup/series", {"token": "wrong", **fields})
    assert status == 403
    token = token_for(dashboard)
    status, body = post_form(dashboard, "/api/setup/series", {"token": token, **fields})
    assert status == 201 and json.loads(body)["series"] == "demo-exam-class-4-paper-1-marathi"
    status, body = post_form(dashboard, "/api/setup/series", {"token": token, **fields})
    assert status == 200 and json.loads(body)["created"] is False
    status, body = post_form(dashboard, "/api/setup/series", {"token": token, **fields, "exam": "../x"})
    assert status == 400 and "Choose" in json.loads(body)["error"]
    status, body = request(dashboard, "GET", "/api/setup/chapters?series=demo-exam-class-4-paper-1-marathi")
    assert status == 200 and len(json.loads(body)["chapters"]) == 3
    status, body = request(dashboard, "GET", "/api/setup/files?series=demo-exam-class-4-paper-1-marathi")
    assert status == 200 and json.loads(body)["textbooks"][0]["found"] is True
    assert request(dashboard, "GET", "/api/setup/chapters?series=../../etc")[0] == 400


def test_textbook_upload_goes_to_shared_board_folder(project, sources, dashboard):
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "maths", "mr")
    token = token_for(dashboard)
    data = pdf_bytes("maths book")

    def send(name, payload):
        return request(dashboard, "POST", f"/api/sources/upload?series={key}&kind=textbook&filename={quote(name)}",
                       payload, {"Origin": f"http://127.0.0.1:{dashboard.server_port}", "X-VLP-Token": token,
                                 "Content-Type": "application/pdf", "Content-Length": str(len(payload))})

    status, body = send("maths.pdf", data)
    assert status == 201, body
    target = sources / "boards/balbharati/class-4/marathi/maths/maths.pdf"
    assert target.read_bytes() == data and json.loads(body)["status"] == "saved"
    assert send("maths.pdf", data)[0] == 200
    assert send("maths.pdf", pdf_bytes("other"))[0] == 409
    assert send("../maths.pdf", data)[0] == 400
    assert not list(target.parent.glob(".upload-*"))
    assert series_files(project.series(key))["textbooks"][0]["found"] is True
