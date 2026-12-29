"""Phase 2: shared Class 4-10 board textbooks. Everything is mocked: catalogs are inline HTML/JSON strings, PDFs are
synthetic bytes, and an autouse fixture makes any real network attempt fail the test."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from vlp.cli import main
from vlp.research.local import search_index
from vlp.research.run import run_research
from vlp.sources import boards
from vlp.sources.boards import (
    ADAPTERS,
    BoardError,
    BookEntry,
    CatalogAdapter,
    book_dirs_for_subject_dir,
    build_board_index,
    fetch_books,
    get_adapter,
    load_board_config,
    normalize_class,
    register_adapter,
    resolve_exam_book_sources,
    safe_text,
)

REPO = Path(__file__).resolve().parents[1]
BASE = "https://catalog.test/balbharati/"

HTML = """<html><body>
<h2>\u0907\u092f\u0924\u094d\u0924\u093e \u096a\u0925\u0940 - Class 4 - Marathi Medium</h2>
<table>
 <tr><td>English</td><td><a href="pdf/class4_english.pdf">English Balbharati Class 4</a></td></tr>
 <tr><td>Mathematics</td><td><a href="pdf/class4_maths.pdf">Maths Part 1</a></td></tr>
 <tr><td>मराठी</td>
  <td><a href="/pdf/मराठी इ.२.pdf">मराठी पाठ्यपुस्तक</a></td></tr>
</table>
<h2>Class 5 - Marathi Medium</h2>
<table><tr><td>English</td><td><a href="pdf/class5_english.pdf">English Class 5</a></td></tr></table>
<h2>Class 4 - English Medium</h2>
<table><tr><td>Science</td><td><a href="pdf/class4_science_en.pdf">Science</a></td></tr></table>
<a href="notes.html">not a pdf</a>
<a href="pdf/class4_evs.pdf" data-class="4" data-medium="Marathi" data-subject="EVS">EVS (hinted)</a>
</body></html>"""
# the last anchor is outside every table: it relies on data-* hints only

NCERT_JSON = json.dumps({"books": [
    {"title": "Math-Magic", "pdf": "https://ncert.test/pdf/demh1.pdf", "class": "4", "language": "English",
     "subject": "Mathematics"},
    {"title": "Marigold", "pdf": "https://ncert.test/pdf/demg1.pdf", "class": "Class 4", "medium": "english",
     "subject": "English"},
    {"title": "Rimjhim", "pdf": "https://ncert.test/pdf/dehr1.pdf", "class": "4", "medium": "Hindi", "subject": "Hindi"},
    {"title": "Marigold 5", "pdf": "https://ncert.test/pdf/eeg1.pdf", "class": "5", "medium": "english", "subject": "English"},
    {"title": "no link", "class": "4", "medium": "english"},
]})


def pdf_bytes(tag: str) -> bytes:
    # Automatic indexing requires a readable page. Keep identical tags byte-identical.
    with pytest.importorskip("pymupdf").open() as doc:
        doc.new_page().insert_text((72, 72), tag)
        return doc.tobytes(no_new_id=True)


class FakeNet:
    """Injectable fetcher: URL -> bytes, records every call, can fail chosen URLs."""

    def __init__(self, pages: dict[str, bytes | str], fail: set[str] | None = None) -> None:
        self.pages = {k: v.encode("utf-8") if isinstance(v, str) else v for k, v in pages.items()}
        self.fail = set(fail or ())
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if url in self.fail:
            raise OSError(f"simulated network failure for {url}")
        return self.pages[url]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket
    import urllib.request

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("test tried to use the network")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    monkeypatch.setattr(boards, "make_live_fetcher", boom)


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    (tmp_path / "sources").mkdir()
    return tmp_path / "sources"


def write_board_yaml(sources: Path, data: dict) -> None:
    (sources / "boards").mkdir(parents=True, exist_ok=True)
    (sources / "boards" / "board.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def balbharati_cfg(sources: Path, url: str = BASE + "catalog") -> None:
    write_board_yaml(sources, {"boards": {"balbharati": {"catalog_url": url}}})


def net_for_html() -> FakeNet:
    return FakeNet({BASE + "catalog": HTML,
                    BASE + "pdf/class4_english.pdf": pdf_bytes("en4"),
                    BASE + "pdf/class4_maths.pdf": pdf_bytes("m4"),
                    "https://catalog.test/pdf/\u092e\u0930\u093e\u0920\u0940 \u0907.\u0968.pdf": pdf_bytes("mr4"),
                    BASE + "pdf/class4_evs.pdf": pdf_bytes("evs4")})


def tree(path: Path) -> list[str]:
    return sorted(str(p.relative_to(path)) for p in path.rglob("*")) if path.exists() else []


def collect() -> tuple[list[str], boards.Printer]:
    lines: list[str] = []
    return lines, lines.append


# ---------------------------------------------------------------- config
def test_builtin_boards_and_adapters_are_registered(sources):
    cfg = load_board_config(sources)
    assert {"balbharati", "ncert"} <= set(cfg)
    assert get_adapter("ncert").name == "ncert"
    assert get_adapter("ebalbharati") is get_adapter("balbharati") is ADAPTERS["ebalbharati"]
    with pytest.raises(BoardError, match="unknown adapter"):
        get_adapter("nope")


def test_board_yaml_overrides_and_adds_boards(sources):
    write_board_yaml(sources, {"boards": {"balbharati": {"catalog_url": "https://x.test/c"},
                                          "my-board": {"adapter": "ncert", "mediums": ["urdu"]}}})
    cfg = load_board_config(sources)
    assert cfg["balbharati"]["adapter"] == "ebalbharati" and cfg["balbharati"]["catalog_url"] == "https://x.test/c"
    assert cfg["my-board"]["mediums"] == ["urdu"]
    assert validate("my-board", "class-6", "urdu")[2] == "urdu"


def test_per_board_board_yaml_is_read(sources):
    d = sources / "boards" / "state-x"
    d.mkdir(parents=True)
    (d / "board.yaml").write_text("adapter: ncert\ncatalog_url: https://x.test/s\n", encoding="utf-8")
    assert load_board_config(sources)["state-x"]["catalog_url"] == "https://x.test/s"


@pytest.mark.parametrize(("text", "msg"), [
    ("boards: [1, 2]", "top-level 'boards:'"),
    ("boards:\n  foo: {name: x}\n", "needs an 'adapter'"),
    ("boards:\n  Bad Name: {adapter: ncert}\n", "must be lower-case"),
    ("boards:\n  foo: {adapter: ncert, mediums: hindi}\n", "must be a list"),
    ("boards: [unclosed", "invalid YAML"),
])
def test_board_yaml_validation(sources, text, msg):
    (sources / "boards").mkdir()
    (sources / "boards" / "board.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(BoardError, match=msg):
        load_board_config(sources)


def validate(board, klass, medium):
    return boards.validate_request(load_board_config(Path("/nonexistent-sources-xyz")) | {"my-board": {"adapter": "ncert",
                                   "mediums": ["urdu"]}}, board, klass, medium)


@pytest.mark.parametrize(("raw", "expected"), [("4", "class-4"), ("Class 10", "class-10"), ("class4", "class-4"),
                                               ("std-7", "class-7"), ("\u096b", "class-5")])
def test_normalize_class(raw, expected):
    assert normalize_class(raw) == expected


@pytest.mark.parametrize("args", [("cbse", "class-4", "english"), ("ncert", "class-3", "english"),
                                  ("ncert", "class-11", "english"), ("ncert", "class-4", "french")])
def test_request_validation_rejects(args):
    with pytest.raises(BoardError):
        validate(*args)


# ---------------------------------------------------------------- adapters
def test_ncert_json_adapter_filters_class_medium_subject():
    net = FakeNet({"https://ncert.test/c": NCERT_JSON})
    cfg = {"catalog_url": "https://ncert.test/c"}
    ad = get_adapter("ncert")
    books = ad.list_books(cfg, "ncert", "class-4", "english", fetcher=net)
    assert [(b.subject, b.filename) for b in books] == [("english", "demg1.pdf"), ("maths", "demh1.pdf")]
    assert all(isinstance(b, BookEntry) and b.board == "ncert" for b in books)
    assert [b.subject for b in ad.list_books(cfg, "ncert", "class-4", "hindi", fetcher=net)] == ["hindi"]
    assert [b.title for b in ad.list_books(cfg, "ncert", "class-4", "english", "mathematics", net)] == ["Math-Magic"]
    assert ad.list_books(cfg, "ncert", "class-9", "english", fetcher=net) == []
    assert net.calls == ["https://ncert.test/c"] * 4


def test_json_list_payload_and_bad_json():
    ad = get_adapter("ncert")
    raws = ad.parse(json.dumps([{"title": "T", "url": "a.pdf", "class": "6", "medium": "hindi", "subject": "science"}]),
                    "https://x.test/dir/")
    got = (raws[0].url, raws[0].klass, raws[0].medium, raws[0].subject)
    assert got == ("https://x.test/dir/a.pdf", "class-6", "hindi", "science")
    with pytest.raises(BoardError, match="invalid"):
        ad.parse("[oops")
    with pytest.raises(BoardError, match="no list"):
        ad.parse('{"x": 1}')


def test_ebalbharati_html_adapter_parses_devanagari_and_scopes_by_heading():
    net = FakeNet({BASE + "catalog": HTML})
    cfg = {"catalog_url": BASE + "catalog"}
    ad = get_adapter("balbharati")
    books = ad.list_books(cfg, "balbharati", "class-4", "marathi", fetcher=net)
    assert [(b.subject, b.filename) for b in books] == [
        ("english", "class4_english.pdf"), ("evs", "class4_evs.pdf"),
        ("marathi", "\u092e\u0930\u093e\u0920\u0940_\u0907.\u0968.pdf"), ("maths", "class4_maths.pdf")]
    assert books[0].url == BASE + "pdf/class4_english.pdf"
    assert [b.subject for b in ad.list_books(cfg, "balbharati", "class-4", "english", fetcher=net)] == ["science"]
    assert [b.subject for b in ad.list_books(cfg, "balbharati", "class-5", "marathi", fetcher=net)] == ["english"]
    only = ad.list_books(cfg, "balbharati", "class-4", "marathi", "English", net)
    assert [b.filename for b in only] == ["class4_english.pdf"]


def test_url_template_scopes_rows_without_hints_and_expands_placeholders():
    seen = []

    def net(url: str) -> bytes:
        seen.append(url)
        return b'<table><tr><td>Maths</td><td><a href="m.pdf">Ganit</a></td></tr></table>'

    cfg = {"catalog_url": "https://c.test/{class_number}/{medium}.html"}
    books = get_adapter("ebalbharati").list_books(cfg, "balbharati", "class-7", "marathi", fetcher=net)
    assert seen == ["https://c.test/7/marathi.html"]
    assert [(b.subject, b.url) for b in books] == [("maths", "https://c.test/7/m.pdf")]


def test_filename_is_sanitised_against_path_tricks():
    e = BookEntry("b", "class-4", "english", "maths", "T", "https://x.test/a/..%2F..%2Fevil name.pdf")
    assert "/" not in e.filename and ".." not in e.filename and e.filename.endswith(".pdf")
    assert BookEntry("b", "class-4", "english", "maths", "My Book!", "https://x.test/download?id=3").filename == "my-book.pdf"


def test_custom_adapter_can_be_registered():
    class Static(CatalogAdapter):
        name = "static-test"

        def list_books(self, cfg, board, klass, medium, subject=None, fetcher=None):
            return [BookEntry(board, klass, medium, "maths", "S", "https://s.test/s.pdf")]

    try:
        register_adapter(Static(), "static-alias")
        assert get_adapter("static-alias").name == "static-test"
    finally:
        ADAPTERS.pop("static-test", None)
        ADAPTERS.pop("static-alias", None)


# ---------------------------------------------------------------- fetch_books
def test_dry_run_writes_nothing_even_with_resume_and_index(sources):
    balbharati_cfg(sources)
    before = tree(sources)
    net = net_for_html()
    lines, out = collect()
    res = fetch_books(sources, "balbharati", "class-4", "marathi", index=True, dry_run=True, fetcher=net, printer=out)
    assert tree(sources) == before and not (sources / "boards" / ".runs").exists()
    assert net.calls == [BASE + "catalog"]  # the catalog is read, no PDF is downloaded
    assert res.dry_run and len(res.state.items) == 4
    text = "\n".join(lines)
    assert "[dry-run] would download" in text and "would index boards/balbharati/class-4/marathi/maths/index.json" in text
    assert "nothing will be written" in text


def test_fetch_installs_with_provenance_and_staging_cleanup(sources):
    balbharati_cfg(sources)
    net = net_for_html()
    lines, out = collect()
    res = fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=out)
    assert res.ok and res.counts == {"installed": 4}
    sdir = sources / "boards/balbharati/class-4/marathi/english"
    assert (sdir / "class4_english.pdf").read_bytes() == pdf_bytes("en4")
    assert (sources / "boards/balbharati/class-4/marathi/marathi/\u092e\u0930\u093e\u0920\u0940_\u0907.\u0968.pdf").is_file()
    rows = [json.loads(ln) for ln in (sdir / "provenance.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "installed" and row["board"] == "balbharati" and row["class"] == "class-4"
    assert row["medium"] == "marathi" and row["subject"] == "english" and row["filename"] == "class4_english.pdf"
    assert row["url"] == BASE + "pdf/class4_english.pdf" and row["run_id"] == res.run_id and row["timestamp"]
    import hashlib

    assert row["sha256"] == hashlib.sha256(pdf_bytes("en4")).hexdigest() and row["size_bytes"] == len(pdf_bytes("en4"))
    run_dir = sources / "boards/.runs" / res.run_id
    assert not (run_dir / "staging").exists()
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert {i["status"] for i in state["items"]} == {"installed"} and state["class"] == "class-4"
    assert any(line.startswith("[ok] balbharati/class-4/marathi/english/class4_english.pdf") for line in lines)
    assert not any(p.name.endswith(".tmp") for p in (sources / "boards").rglob("*"))


def test_second_run_marks_duplicates_and_leaves_files_alone(sources):
    balbharati_cfg(sources)
    net = net_for_html()
    fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=lambda t: None)
    target = sources / "boards/balbharati/class-4/marathi/maths/class4_maths.pdf"
    mtime = target.stat().st_mtime_ns
    lines, out = collect()
    res = fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=out)
    assert res.counts == {"duplicate": 4} and target.stat().st_mtime_ns == mtime
    assert any("[skip]" in ln and "same sha256" in ln for ln in lines)
    assert not (sources / "boards/.runs" / res.run_id / "staging").exists()
    prov = (target.parent / "provenance.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(p)["status"] for p in prov] == ["installed", "duplicate"]


def test_changed_file_is_a_conflict_and_existing_pdf_is_untouched(sources):
    balbharati_cfg(sources)
    net = net_for_html()
    fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=lambda t: None)
    existing = sources / "boards/balbharati/class-4/marathi/maths/class4_maths.pdf"
    net.pages[BASE + "pdf/class4_maths.pdf"] = pdf_bytes("m4-NEW-EDITION")
    lines, out = collect()
    res = fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=out)
    assert res.counts == {"conflict": 1, "duplicate": 3}
    assert existing.read_bytes() == pdf_bytes("m4")
    staged = sources / "boards/.runs" / res.run_id / "staging/maths/class4_maths.pdf"
    assert staged.read_bytes() == pdf_bytes("m4-NEW-EDITION")
    assert any(ln.startswith("[conflict]") for ln in lines)
    last = json.loads((existing.parent / "provenance.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert last["status"] == "conflict"
    assert res.ok  # a conflict is reported, not a failure


def test_resume_retries_only_failed_items_without_redownloading_done_ones(sources):
    balbharati_cfg(sources)
    bad = BASE + "pdf/class4_maths.pdf"
    net = net_for_html()
    net.fail = {bad}
    lines, out = collect()
    first = fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=out)
    assert first.counts == {"installed": 3, "failed": 1} and not first.ok
    assert any("--resume " + first.run_id in ln for ln in lines)
    state = json.loads((sources / "boards/.runs" / first.run_id / "state.json").read_text(encoding="utf-8"))
    failed = [i for i in state["items"] if i["status"] == "failed"]
    assert len(failed) == 1 and "simulated network failure" in failed[0]["error"]

    net.fail = set()
    net.calls.clear()
    lines2, out2 = collect()
    second = fetch_books(sources, resume=first.run_id, fetcher=net, printer=out2)
    assert second.run_id == first.run_id and second.counts == {"installed": 4} and second.ok
    assert net.calls == [bad]  # no catalog fetch, no re-download of finished books
    assert any("resuming run" in ln for ln in lines2) and sum(ln.startswith("[skip]") for ln in lines2) == 3
    assert (sources / "boards/balbharati/class-4/marathi/maths/class4_maths.pdf").read_bytes() == pdf_bytes("m4")
    statuses = [json.loads(ln)["status"] for ln in
                (sources / "boards/balbharati/class-4/marathi/maths/provenance.jsonl").read_text(encoding="utf-8").splitlines()]
    assert statuses == ["failed", "installed"]


def test_resume_installs_a_downloaded_but_not_installed_item_from_staging(sources):
    balbharati_cfg(sources)
    net = net_for_html()
    first = fetch_books(sources, "balbharati", "class-4", "marathi", "maths", fetcher=net, printer=lambda t: None)
    run = sources / "boards/.runs" / first.run_id
    dest = sources / "boards/balbharati/class-4/marathi/maths/class4_maths.pdf"
    # simulate a crash between download and install
    (run / "staging/maths").mkdir(parents=True)
    shutil.move(dest, run / "staging/maths/class4_maths.pdf")
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    state["items"][0]["status"] = "downloaded"
    (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
    net.calls.clear()
    res = fetch_books(sources, resume=first.run_id, fetcher=net, printer=lambda t: None)
    assert res.counts == {"installed": 1} and net.calls == [] and dest.read_bytes() == pdf_bytes("m4")


def test_resume_errors(sources):
    balbharati_cfg(sources)
    with pytest.raises(BoardError, match="no such run"):
        fetch_books(sources, resume="nope", fetcher=FakeNet({}))
    with pytest.raises(BoardError, match="bad run id"):
        fetch_books(sources, resume="../x", fetcher=FakeNet({}))
    first = fetch_books(sources, "balbharati", "class-4", "marathi", "maths", fetcher=net_for_html(), printer=lambda t: None)
    with pytest.raises(BoardError, match="not 'ncert'"):
        fetch_books(sources, "ncert", resume=first.run_id, fetcher=FakeNet({}))
    with pytest.raises(BoardError, match="--board, --class and --medium"):
        fetch_books(sources, "balbharati", fetcher=FakeNet({}))


def test_non_pdf_download_is_a_failure_and_nothing_is_installed(sources):
    balbharati_cfg(sources)
    net = net_for_html()
    net.pages[BASE + "pdf/class4_maths.pdf"] = b"<html>Service unavailable</html>"
    res = fetch_books(sources, "balbharati", "class-4", "marathi", "maths", fetcher=net, printer=lambda t: None)
    assert res.counts == {"failed": 1}
    assert not (sources / "boards/balbharati/class-4/marathi/maths/class4_maths.pdf").exists()


def test_empty_catalog_result_is_not_an_error(sources):
    balbharati_cfg(sources)
    lines, out = collect()
    res = fetch_books(sources, "balbharati", "class-4", "hindi", fetcher=net_for_html(), printer=out)
    assert res.ok and res.state.items == [] and any("no balbharati class-4 hindi books" in ln for ln in lines)


# ---------------------------------------------------------------- index
def make_pdf(path: Path, text: str) -> bytes:
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(text.splitlines()):
        page.insert_text((72, 72 + 20 * i), line, fontsize=14)
    data = doc.tobytes()
    doc.close()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def test_fetch_with_index_builds_searchable_index_json(sources):
    balbharati_cfg(sources)
    real = make_pdf(sources / "scratch.pdf", "Photosynthesis makes food in green leaves\nChlorophyll absorbs sunlight")
    page = '<h2>Class 4 Marathi Medium</h2><table><tr><td>EVS</td><td><a href="evs.pdf">EVS</a></td></tr></table>'
    net = FakeNet({BASE + "catalog": page,
                   BASE + "evs.pdf": real})
    lines, out = collect()
    res = fetch_books(sources, "balbharati", "class-4", "marathi", index=True, fetcher=net, printer=out)
    idx_path = sources / "boards/balbharati/class-4/marathi/evs/index.json"
    assert res.indexed == [idx_path]
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    assert set(idx) == {"built", "subject_dir", "documents", "answer_keys"} and idx["subject_dir"] == "evs"
    doc = idx["documents"][0]
    assert doc["path"] == "evs.pdf" and doc["folder"] == "books" and len(doc["sha256"]) == 64
    assert doc["pages"][0]["page"] == 1 and "Chlorophyll" in doc["pages"][0]["text"]
    assert search_index(idx, "chlorophyll sunlight")[0].path == "evs.pdf"
    assert any(ln.startswith("[ok] indexed 1 document(s)") for ln in lines)


def test_board_index_failure_resumes_without_downloading(sources, monkeypatch):
    balbharati_cfg(sources)
    net = net_for_html()
    lines, out = collect()
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise RuntimeError("index interrupted")

        patch.setattr(boards, "build_board_index", fail)
        result = fetch_books(sources, "balbharati", "class-4", "marathi", "maths", fetcher=net, printer=out)
    assert not result.ok and result.index_errors
    assert any(f"--resume {result.run_id}" in line for line in lines)
    net.calls.clear()
    retried = fetch_books(sources, resume=result.run_id, fetcher=net, printer=out)
    assert retried.ok and len(retried.indexed) == 1 and not net.calls


def test_index_passes_ocr_options_to_extract_pdf(sources, monkeypatch):
    import vlp.sources.sources as vs

    seen = {}

    def fake_extract(pdf, *, ocr=False, ocr_lang="eng", regions=None):
        seen.update(ocr=ocr, lang=ocr_lang, name=pdf.name)
        return [{"page": 1, "pdf_page": 1, "text": "stub"}]

    monkeypatch.setattr(vs, "extract_pdf", fake_extract)
    sdir = sources / "boards/ncert/class-6/hindi/science"
    sdir.mkdir(parents=True)
    (sdir / "b.pdf").write_bytes(pdf_bytes("b"))
    idx = build_board_index(sdir, ocr=True, ocr_lang="hin")
    assert seen == {"ocr": True, "lang": "hin", "name": "b.pdf"} and idx["documents"][0]["pages"][0]["text"] == "stub"


# ---------------------------------------------------------------- console / cp1252
class StrictCp1252:
    def __init__(self) -> None:
        self.raw = io.BytesIO()
        self.stream = io.TextIOWrapper(self.raw, encoding="cp1252", errors="strict", newline="\n", write_through=True)

    def text(self) -> str:
        return self.raw.getvalue().decode("cp1252")


def test_safe_text_never_raises_for_cp1252():
    assert safe_text("\u092e\u0930\u093e\u0920\u0940 book \u2192 ok", "cp1252").encode("cp1252")
    assert safe_text("plain", "cp1252") == "plain"
    assert safe_text("x", "not-a-codec") == "x"


def test_cp1252_console_survives_devanagari_titles_in_every_mode(sources):
    balbharati_cfg(sources)
    con = StrictCp1252()
    printer = lambda t: boards.say(t, con.stream)  # noqa: E731
    net = net_for_html()
    fetch_books(sources, "balbharati", "class-4", "marathi", dry_run=True, fetcher=net, printer=printer)
    fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=printer)
    fetch_books(sources, "balbharati", "class-4", "marathi", fetcher=net, printer=printer)  # duplicates
    out = con.text()  # strict decode of strictly encoded bytes: any unencodable char would have raised already
    assert "[dry-run]" in out and "[ok]" in out and "[skip]" in out and "?" in out  # Devanagari became '?'
    assert out.isascii() or out.encode("cp1252")


# ---------------------------------------------------------------- CLI
def run_cli(project, *args: str) -> int:
    return main(["--root", str(project.root), *args])


def cli_setup(project) -> FakeNet:
    sources = project.root / "sources"
    balbharati_cfg(sources)
    net = net_for_html()
    return net


def test_cli_fetch_books_dry_run_then_real_run(project, capsys, monkeypatch):
    net = cli_setup(project)
    monkeypatch.setattr(boards, "make_live_fetcher", lambda allowed, delay=1.0: net)
    sources = project.root / "sources"
    before = tree(sources)
    assert run_cli(project, "--dry-run", "sources", "fetch-books", "--board", "balbharati", "--class", "class-4",
                   "--medium", "marathi", "--subject", "english", "--index") == 0
    out = capsys.readouterr().out
    assert "[dry-run] would download" in out and "class4_english.pdf" in out and "class4_maths.pdf" not in out
    assert tree(sources) == before
    assert run_cli(project, "sources", "fetch-books", "--board", "balbharati", "--class", "4", "--medium", "marathi",
                   "--subject", "english") == 0
    assert "[ok] balbharati/class-4/marathi/english/class4_english.pdf" in capsys.readouterr().out
    assert (sources / "boards/balbharati/class-4/marathi/english/class4_english.pdf").is_file()


def test_cli_resume_and_exit_codes(project, capsys, monkeypatch):
    net = cli_setup(project)
    monkeypatch.setattr(boards, "make_live_fetcher", lambda allowed, delay=1.0: net)
    net.fail = {BASE + "pdf/class4_maths.pdf"}
    args = ("sources", "fetch-books", "--board", "balbharati", "--class", "class-4", "--medium", "marathi")
    assert run_cli(project, *args) == 1
    out = capsys.readouterr().out
    run_id = out.split("--resume ")[1].split()[0]
    net.fail = set()
    assert run_cli(project, "sources", "fetch-books", "--resume", run_id) == 0
    assert "installed" in capsys.readouterr().out


def test_cli_errors_are_clean(project, capsys):
    assert run_cli(project, "sources", "fetch-books", "--board", "nope", "--class", "class-4", "--medium", "marathi") == 2
    assert "unknown board" in capsys.readouterr().err
    assert run_cli(project, "sources", "fetch-books", "--board", "ncert", "--class", "class-12", "--medium", "english") == 2
    assert "class must be one of" in capsys.readouterr().err
    assert run_cli(project, "sources", "fetch-books", "--board", "ncert") == 2
    assert "--board, --class and --medium" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        run_cli(project, "sources", "fetch-books", "--bogus")


def test_cli_output_with_devanagari_on_a_strict_cp1252_stdout(project, monkeypatch):
    net = cli_setup(project)
    monkeypatch.setattr(boards, "make_live_fetcher", lambda allowed, delay=1.0: net)
    con = StrictCp1252()
    monkeypatch.setattr(sys, "stdout", con.stream)
    for extra in (["--dry-run"], []):
        assert run_cli(project, *extra, "sources", "fetch-books", "--board", "balbharati", "--class", "class-4",
                       "--medium", "marathi") == 0
    out = con.text()
    assert "[dry-run]" in out and "[ok]" in out and "class4_english.pdf" in out


# ---------------------------------------------------------------- book_sources: resolution + research
def make_exam(sources: Path, exam: str, medium: str, book_sources, klass: str = "class-4", paper: str = "paper-2",
              subjects=("english",)) -> Path:
    (sources / exam).mkdir(parents=True, exist_ok=True)
    (sources / exam / "exam.yaml").write_text(yaml.safe_dump({"name": exam, "medium": medium, "book_sources": book_sources}),
                                              encoding="utf-8")
    for s in subjects:
        (sources / exam / klass / paper / s).mkdir(parents=True, exist_ok=True)
    return sources / exam / klass / paper / subjects[0]


def make_shared(sources: Path, board: str, klass: str, medium: str, subject: str, text: str | None = None) -> Path:
    d = sources / "boards" / board / klass / medium / subject
    d.mkdir(parents=True)
    if text is not None:
        (d / "index.json").write_text(json.dumps({"built": "t", "subject_dir": subject, "answer_keys": [], "documents": [
            {"path": "book.pdf", "folder": "books", "sha256": "0" * 64,
             "pages": [{"page": 7, "pdf_page": 9, "text": text}]}]}), encoding="utf-8")
    return d


def test_resolve_exam_book_sources_variants(sources):
    en = make_shared(sources, "balbharati", "class-4", "marathi", "english")
    en_en = make_shared(sources, "balbharati", "class-4", "english", "english")
    ma = make_shared(sources, "balbharati", "class-4", "marathi", "maths")
    c5 = make_shared(sources, "balbharati", "class-5", "marathi", "english")
    nc = make_shared(sources, "ncert", "class-4", "english", "english")
    make_exam(sources, "msce", "marathi", [{"board": "balbharati"}])
    # default medium = exam medium, default class = the class asked for, default subject = the one asked for
    assert resolve_exam_book_sources(sources, "msce", "class-4", "english") == [en]
    assert resolve_exam_book_sources(sources, "msce", "class-4") == sorted([en, ma])
    assert resolve_exam_book_sources(sources, "msce", "4", "Mathematics") == [ma]
    assert resolve_exam_book_sources(sources, "msce", "class-5", "english") == [c5]
    assert resolve_exam_book_sources(sources, "msce", "class-6", "english") == []
    assert resolve_exam_book_sources(sources, "msce", "class-99") == []
    make_exam(sources, "any-medium", "", [{"board": "balbharati", "medium": "*", "subjects": ["english"]}])
    assert resolve_exam_book_sources(sources, "any-medium", "class-4") == sorted([en, en_en])
    assert resolve_exam_book_sources(sources, "any-medium", "class-4", "maths") == []
    make_exam(sources, "jnvst", "english", ["ncert/class-4", "balbharati/class-4/english/english"], klass="class-6")
    assert resolve_exam_book_sources(sources, "jnvst", "class-4") == sorted([en_en, nc])
    assert resolve_exam_book_sources(sources, "jnvst", "class-4", "english") == sorted([en_en, nc])
    assert resolve_exam_book_sources(sources, "jnvst", "class-6") == []  # shorthand pins class-4
    make_exam(sources, "nmms", "english", {"board": "ncert", "class": "*"}, klass="class-8")
    assert resolve_exam_book_sources(sources, "nmms", "class-4", "english") == [nc]
    make_exam(sources, "multi", "marathi", [{"board": "balbharati", "class": ["class-4", "class-5"], "subject": "english"}])
    assert resolve_exam_book_sources(sources, "multi", "class-5") == [c5]
    assert resolve_exam_book_sources(sources, "multi", "class-7") == []


def test_resolve_is_graceful_for_missing_things(sources):
    assert resolve_exam_book_sources(sources, "no-such-exam", "class-4") == []
    make_exam(sources, "plain", "marathi", [])
    assert resolve_exam_book_sources(sources, "plain", "class-4") == []
    make_exam(sources, "ghost", "marathi", [{"board": "balbharati"}])
    assert resolve_exam_book_sources(sources, "ghost", "class-4") == []  # nothing fetched yet
    (sources / "bad").mkdir()
    (sources / "bad" / "exam.yaml").write_text("book_sources: [{class: class-4}]", encoding="utf-8")
    with pytest.raises(BoardError, match="needs a board"):
        resolve_exam_book_sources(sources, "bad", "class-4")


def test_two_exams_share_one_textbook_index_without_duplicating_pdfs(sources):
    shared = make_shared(sources, "balbharati", "class-4", "marathi", "english",
                         "The quick brown fox jumps over the lazy dog. Nouns name people, places and things.")
    msce = make_exam(sources, "msce-scholarship", "marathi", [{"board": "balbharati", "subjects": ["english"]}])
    jnvst = make_exam(sources, "jnvst", "marathi", ["balbharati/class-4/marathi"], paper="paper-1")
    for subject_dir in (msce, jnvst):
        assert book_dirs_for_subject_dir(subject_dir) == [shared]
        res, md = run_research("nouns", subject_dir, keywords=["places"], offline=True)
        assert res.local and res.local[0].path == "boards/balbharati/class-4/marathi/english/book.pdf"
        assert res.local[0].page == 7 and res.local[0].folder == "books"
        assert "boards/balbharati/class-4/marathi/english/book.pdf" in md.read_text(encoding="utf-8")
    pdfs = [p for p in sources.rglob("*.pdf")]
    assert pdfs == []  # exams hold no copy of any textbook
    assert not (msce / "books").exists() and not (jnvst / "books").exists()


def test_research_merges_own_and_shared_hits_and_tolerates_missing_index(sources):
    shared = make_shared(sources, "balbharati", "class-4", "marathi", "english", "An adjective describes a noun")
    make_shared(sources, "balbharati", "class-4", "marathi", "maths")  # no index.json: skipped quietly
    exam = make_exam(sources, "msce", "marathi", [{"board": "balbharati"}], subjects=("english", "maths"))
    own = {"built": "t", "subject_dir": "english", "answer_keys": [], "documents": [
        {"path": "previous-papers/2025-A.pdf", "folder": "previous-papers", "sha256": "1",
         "pages": [{"page": 1, "pdf_page": 1, "text": "Q1 Choose the adjective that describes the noun"}]}]}
    (exam / "index.json").write_text(json.dumps(own), encoding="utf-8")
    res, _ = run_research("adjective noun", exam, offline=True)
    assert {h.path for h in res.local} == {"previous-papers/2025-A.pdf", "boards/balbharati/class-4/marathi/english/book.pdf"}
    assert (shared / "index.json").is_file()
    maths = exam.parent / "maths"
    res2, _ = run_research("fractions", maths, offline=True)  # no own index, shared maths has none either
    assert res2.local == [] and any("no index" in n for n in res2.notes)


def test_research_outside_an_exam_tree_is_unchanged(tmp_path):
    d = tmp_path / "loose" / "subject"
    d.mkdir(parents=True)
    assert book_dirs_for_subject_dir(d) == []
    res, _ = run_research("anything", d, offline=True)
    assert res.local == [] and any("no index" in n for n in res.notes)


# ---------------------------------------------------------------- .gitignore
@pytest.mark.skipif(shutil.which("git") is None or not (REPO / ".git").exists(), reason="needs git and a git checkout")
def test_gitignore_tracks_board_config_but_not_textbooks():
    def ignored(path: str) -> bool:
        return subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO, check=False).returncode == 0

    for tracked in ("sources/boards/board.example.yaml", "sources/boards/board.yaml", "sources/boards/README.md",
                    "sources/boards/balbharati/board.yaml", "sources/boards/ncert/class-4/english/board.yaml"):
        assert not ignored(tracked), tracked
    for private in ("sources/boards/balbharati/class-4/marathi/english/book.pdf",
                    "sources/boards/balbharati/class-4/marathi/english/index.json",
                    "sources/boards/balbharati/class-4/marathi/english/provenance.jsonl",
                    "sources/boards/.runs/20261210-101500-ab12/state.json",
                    "sources/boards/.runs/20261210-101500-ab12/staging/english/book.pdf"):
        assert ignored(private), private


def test_example_board_yaml_loads_cleanly(sources):
    (sources / "boards").mkdir()
    shutil.copy(REPO / "sources/boards/board.example.yaml", sources / "boards/board.yaml")
    cfg = load_board_config(sources)
    assert cfg["balbharati"]["adapter"] == "ebalbharati"
    assert cfg["balbharati"]["catalog_url"] == "https://books.ebalbharati.in/ebook.aspx"
    assert cfg["balbharati"]["allowed_domains"] == ["ebalbharati.in"] and cfg["ncert"]["allowed_domains"] == ["ncert.nic.in"]
