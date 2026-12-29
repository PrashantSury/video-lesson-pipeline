"""Regression tests for the 11 Dec 2026 review of `vlp sources fetch` / `fetch-books`: packaging, network guards,
medium-strict gap checks, board index routing, YAML error surfacing, slug/filename safety. No test touches the network."""

from __future__ import annotations

import io
import json
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from test_fetch import EXAM, HOST, KLASS, FakeClient, make_root, pdf_bytes, source_cfg
from vlp import util
from vlp.cli import main
from vlp.lessons.plan import plan
from vlp.research.local import book_dirs, book_dirs_checked
from vlp.research.run import run_research
from vlp.sources import boards
from vlp.sources import fetch as F
from vlp.sources.boards import BoardError, fetch_books, load_board_config, resolve_exam_book_sources

REPO = Path(__file__).resolve().parents[1]
REAL_MAKE_LIVE_FETCHER = boards.make_live_fetcher  # captured at import, before the autouse fixture replaces it
CAT = "https://www.books.test/catalog"
CAT_HTML = """<html><body><h2>Class 4 - Marathi Medium</h2><table>
<tr><td>English</td><td><a href="/pdf/c4_english.pdf">English</a></td></tr>
<tr><td>Mathematics</td><td><a href="https://cdn.books.test/pdf/c4_maths.pdf">Maths</a></td></tr>
<tr><td>EVS</td><td><a href="https://evil.example.com/pdf/c4_evs.pdf">EVS</a></td></tr>
<tr><td>Science</td><td><a href="file:///etc/c4_science.pdf">Science</a></td></tr>
</table></body></html>"""


def pdf(tag: str) -> bytes:
    return b"%PDF-1.4\n% " + tag.encode() + b"\n%%EOF\n"


class Net:
    """Injectable fetcher: URL -> bytes, records calls."""

    def __init__(self, pages: dict[str, bytes | str]):
        self.pages = {k: v.encode() if isinstance(v, str) else v for k, v in pages.items()}
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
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
def src(tmp_path: Path) -> Path:
    (tmp_path / "sources" / "boards").mkdir(parents=True)
    return tmp_path / "sources"


def board_yaml(sources: Path, **cfg) -> None:
    (sources / "boards" / "board.yaml").write_text(yaml.safe_dump({"boards": {"balbharati": cfg}}), encoding="utf-8")


def cat_net() -> Net:
    return Net({CAT: CAT_HTML, "https://www.books.test/pdf/c4_english.pdf": pdf("en"),
                "https://cdn.books.test/pdf/c4_maths.pdf": pdf("ma"), "https://evil.example.com/pdf/c4_evs.pdf": pdf("x"),
                "file:///etc/c4_science.pdf": pdf("x")})


def lines() -> tuple[list[str], boards.Printer]:
    out: list[str] = []
    return out, out.append


# ---------------------------------------------------------------- 1. packaging
def test_wheel_package_data_ships_transliteration_table():
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    pkg = data["tool"]["setuptools"]["package-data"]["vlp"]
    assert "assets/translit/*.json" in pkg
    assert (REPO / "src/vlp/assets/translit/en-mr.json").is_file()


# ---------------------------------------------------------------- 2.1 fetch-books network guards
def test_default_allowed_domains_is_catalog_host_without_www_and_validated():
    assert boards.board_allowed_domains({}, CAT) == ("books.test",)
    assert boards.board_allowed_domains({}, "https://ncert.nic.in/textbook.php") == ("ncert.nic.in",)
    assert boards.board_allowed_domains({"allowed_domains": ["Books.Test", ".cdn.test"]}, CAT) == ("books.test", "cdn.test")
    with pytest.raises(BoardError, match="inside allowed_domains"):
        boards.board_allowed_domains({"allowed_domains": ["other.test"]}, CAT)
    with pytest.raises(BoardError, match="bare host names"):
        boards.board_allowed_domains({"allowed_domains": ["https://books.test/"]}, CAT)
    with pytest.raises(BoardError, match="http"):
        boards.board_allowed_domains({}, "file:///etc/passwd")


def test_allowlist_is_enforced_on_discovered_book_urls_even_with_an_injected_fetcher(src):
    board_yaml(src, catalog_url=CAT)
    net, (out, printer) = cat_net(), lines()
    res = fetch_books(src, "balbharati", "class-4", "marathi", fetcher=net, printer=printer)
    got = {it.url: it.status for it in res.state.items}
    assert got == {"https://www.books.test/pdf/c4_english.pdf": "installed",
                   "https://cdn.books.test/pdf/c4_maths.pdf": "installed"}
    assert "https://evil.example.com/pdf/c4_evs.pdf" not in net.calls and "file:///etc/c4_science.pdf" not in net.calls
    assert any(line.startswith("[refused] https://evil.example.com/") for line in out)
    assert any(line.startswith("[refused] file:///etc/") for line in out)
    # narrowing allowed_domains in board.yaml drops the CDN too
    board_yaml(src, catalog_url=CAT, allowed_domains=["www.books.test"])
    net2 = cat_net()
    res2 = fetch_books(src, "balbharati", "class-4", "marathi", fetcher=net2, printer=lines()[1], dry_run=True)
    assert [it.url for it in res2.state.items] == ["https://www.books.test/pdf/c4_english.pdf"]


def test_catalog_url_outside_allowed_domains_is_refused_before_any_request(src):
    board_yaml(src, catalog_url=CAT, allowed_domains=["ebalbharati.in"])
    net = cat_net()
    with pytest.raises(BoardError, match="not an http"):
        fetch_books(src, "balbharati", "class-4", "marathi", fetcher=net, printer=lines()[1])
    assert net.calls == []


def test_resume_refuses_a_url_outside_allowed_domains(src):
    board_yaml(src, catalog_url=CAT)
    net = cat_net()
    net.pages["https://cdn.books.test/pdf/c4_maths.pdf"] = b"<html>oops</html>"
    res = fetch_books(src, "balbharati", "class-4", "marathi", fetcher=net, printer=lines()[1])
    state_file = src / "boards" / ".runs" / res.run_id / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8"))
    for it in state["items"]:
        if it["status"] == "failed":
            it["url"] = "https://evil.example.com/pdf/c4_maths.pdf"  # tampered state.json
    state_file.write_text(json.dumps(state), encoding="utf-8")
    net.calls.clear()
    res2 = fetch_books(src, resume=res.run_id, fetcher=net, printer=lines()[1])
    bad = [i for i in res2.state.items if "evil" in i.url]
    assert bad and bad[0].status == "failed" and "outside allowed_domains" in bad[0].error and net.calls == []


def test_default_path_uses_guarded_live_fetcher_with_allowed_domains_and_cli_delay(src, monkeypatch, project):
    seen: dict[str, object] = {}

    def fake_make(allowed, delay=1.0):
        seen["allowed"], seen["delay"] = tuple(allowed), delay
        return cat_net()

    monkeypatch.setattr(boards, "make_live_fetcher", fake_make)
    psrc = project.root / "sources"
    (psrc / "boards").mkdir(parents=True, exist_ok=True)
    board_yaml(psrc, catalog_url=CAT)
    rc = main(["--root", str(project.root), "--dry-run", "sources", "fetch-books", "--board", "balbharati",
               "--class", "class-4", "--medium", "marathi", "--delay", "2.5"])
    assert rc == 0 and seen == {"allowed": ("books.test",), "delay": 2.5}


class GuardClient:
    """A fake HttpClient behind make_live_fetcher: lets a test redirect or fail."""

    def __init__(self, final: dict[str, str] | None = None, status: int = 200):
        self.final, self.status, self.calls = final or {}, status, []

    def request(self, url, *, method="GET", allow=None):
        self.calls.append((url, allow))
        return F.Response(self.final.get(url, url), self.status, "application/pdf", pdf("x"))


def test_live_fetcher_reuses_fetch_guards():
    make = REAL_MAKE_LIVE_FETCHER
    c = GuardClient(final={"https://books.test/r.pdf": "https://evil.example.com/r.pdf"})
    get = make(("books.test",), 0, client=c)
    assert get("https://cdn.books.test/a.pdf").startswith(b"%PDF-")
    _, allow = c.calls[-1]
    assert allow("https://books.test/x") and not allow("https://evil.example.com/x")  # redirect guard installed
    with pytest.raises(BoardError, match="outside_allowed_domains"):
        get("https://evil.example.com/a.pdf")
    assert all("evil" not in u for u, _ in c.calls)  # refused before any request
    with pytest.raises(BoardError, match="redirect_outside_allowed_domains"):
        get("https://books.test/r.pdf")
    with pytest.raises(BoardError, match="http_404"):
        make(("books.test",), 0, client=GuardClient(status=404))("https://books.test/a.pdf")



def test_urllib_client_checks_content_length_before_buffering(monkeypatch):
    class Resp:
        headers = {"Content-Length": str(F.MAX_PDF_BYTES + 1), "Content-Type": "application/pdf"}
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            raise AssertionError("body must not be read when Content-Length is over the cap")

        def geturl(self):
            return "https://books.test/a.pdf"

    class Opener:
        def open(self, req, timeout=None):
            return Resp()

    monkeypatch.setattr(F.urllib.request, "build_opener", lambda *h: Opener())
    c = F.UrllibClient(delay=0, respect_robots=False)
    with pytest.raises(F.TransportError, match="too_large"):
        c.request("https://books.test/a.pdf")


def test_robots_txt_redirects_stay_on_allowed_hosts():
    class Spy(F.UrllibClient):
        def __init__(self):
            super().__init__(delay=0)
            self.allows: list = []

        def _open(self, url, method, allow, limit):
            self.allows.append((url, allow))
            return F.Response(url, 404, "", b"")

    c = Spy()
    c.request("https://books.test/a.pdf", allow=lambda u: F.host_allowed(u, ("books.test",)))
    robots_url, robots_allow = c.allows[0]
    assert robots_url == "https://books.test/robots.txt" and robots_allow is not None
    assert robots_allow("https://cdn.books.test/robots.txt") and not robots_allow("http://169.254.169.254/robots.txt")
    c2 = Spy()
    c2.request("https://books.test/a.pdf")  # no allow given: robots.txt may only redirect within the same host
    _, same_host = c2.allows[0]
    assert same_host("http://books.test/robots.txt") and not same_host("https://evil.example.com/robots.txt")


# ---------------------------------------------------------------- 2.2 --medium respected in shared-book gap checks
def _shared(root: Path, medium: str, subject: str = "marathi") -> Path:
    d = root / "boards" / "balbharati" / KLASS / medium / subject
    d.mkdir(parents=True)
    (d / "book.pdf").write_bytes(b"%PDF-1.4 shared")
    return d


def _set_exam(root: Path, **keys) -> None:
    path = root / EXAM / "exam.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for k, v in keys.items():
        if v is None:
            data.pop(k, None)
        else:
            data[k] = v
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def _book_hits(root: Path, medium: str) -> list[bool]:
    scope = F.Scope(EXAM, KLASS, medium, subjects=["marathi"], kinds=["books"])
    return [t.hit for t in F.build_targets(root, scope, F.load_sources(root, EXAM))]


def test_explicit_medium_overrides_exam_yaml_medium(tmp_path):
    root = make_root(tmp_path)  # exam.yaml medium: marathi
    _set_exam(root, book_sources=[{"board": "balbharati"}])
    _shared(root, "english")
    assert _book_hits(root, "english") == [True]
    assert _book_hits(root, "marathi") == [False]  # the English-medium book is not a Marathi LOCAL HIT


def test_medium_without_exam_medium_never_wildcards(tmp_path):
    root = make_root(tmp_path)
    _set_exam(root, book_sources=[{"board": "balbharati"}], medium=None)
    _shared(root, "english")
    assert _book_hits(root, "marathi") == [False]
    assert _book_hits(root, "english") == [True]


def test_resolve_medium_param_is_strict(tmp_path):
    root = tmp_path / "sources"
    en, mr = _shared(root, "english"), _shared(root, "marathi")
    (root / "x").mkdir()
    (root / "x" / "exam.yaml").write_text(yaml.safe_dump({"medium": "marathi", "book_sources": [
        {"board": "balbharati", "medium": "*"}]}), encoding="utf-8")
    assert resolve_exam_book_sources(root, "x", KLASS) == [en, mr]
    assert resolve_exam_book_sources(root, "x", KLASS, medium="english") == [en]
    (root / "x" / "exam.yaml").write_text(yaml.safe_dump({"book_sources": ["balbharati/class-4/english"]}), encoding="utf-8")
    assert resolve_exam_book_sources(root, "x", KLASS, medium="Marathi") == []  # pinned to english
    assert resolve_exam_book_sources(root, "x", KLASS, medium="english") == [en]


# ---------------------------------------------------------------- 2.3 `vlp sources index boards/...`
@pytest.mark.parametrize("ref", ["boards/balbharati/class-4/marathi/english", "sources/boards/balbharati/class-4/marathi/english",
                                 "boards\\balbharati\\class-4\\marathi\\english/"])
def test_index_of_a_board_folder_uses_build_board_index(project, monkeypatch, capsys, ref):
    import vlp.sources.sources as S

    monkeypatch.setattr(S, "extract_pdf", lambda path, ocr=False, ocr_lang="eng": [{"page": 1, "pdf_page": 1, "text": "noun"}])
    d = project.root / "sources/boards/balbharati/class-4/marathi/english"
    d.mkdir(parents=True)
    (d / "book.pdf").write_bytes(pdf("b"))
    assert main(["--root", str(project.root), "sources", "index", ref]) == 0
    idx = json.loads((d / "index.json").read_text(encoding="utf-8"))
    assert [(x["path"], x["folder"]) for x in idx["documents"]] == [("book.pdf", "books")]
    assert "1 shared textbook(s)" in capsys.readouterr().out


def test_index_of_a_bad_board_path_never_wipes_an_index(project, capsys):
    d = project.root / "sources/boards/balbharati/class-4"
    d.mkdir(parents=True)
    (d / "index.json").write_text('{"documents": ["keep"]}', encoding="utf-8")
    assert main(["--root", str(project.root), "sources", "index", "boards/balbharati/class-4"]) == 2
    assert main(["--root", str(project.root), "sources", "index", "boards/balbharati/class-4/marathi/nope"]) == 2
    assert main(["--root", str(project.root), "sources", "index", "boards/../../x/y/z"]) == 2
    assert (d / "index.json").read_text(encoding="utf-8") == '{"documents": ["keep"]}'
    assert "boards/<board>/<class>/<medium>/<subject>" in capsys.readouterr().err


# ---------------------------------------------------------------- 2.4 surfaced book_sources errors in research / plan
def _bad_exam(tmp_path: Path) -> Path:
    root = tmp_path / "sources"
    sdir = root / "msce" / "class-4" / "paper-1" / "english"
    sdir.mkdir(parents=True)
    (root / "msce" / "exam.yaml").write_text("book_sources: [{class: class-4}]\n", encoding="utf-8")
    return sdir


def test_research_notes_a_broken_book_sources(tmp_path):
    sdir = _bad_exam(tmp_path)
    assert book_dirs(sdir) == []  # lenient helper unchanged
    dirs, warning = book_dirs_checked(sdir)
    assert dirs == [] and warning and "needs a board" in warning
    res, _ = run_research("nouns", sdir, offline=True)
    assert any(n.startswith("warning: shared textbooks") and "needs a board" in n for n in res.notes)


def test_plan_warns_on_stderr_cp1252_safe(tmp_path, monkeypatch):
    sdir = _bad_exam(tmp_path)
    (sdir.parents[2] / "exam.yaml").write_text("book_sources: [{class: इयत्ता}]\n", encoding="utf-8")
    raw = io.BytesIO()
    err = io.TextIOWrapper(raw, encoding="cp1252", errors="strict", write_through=True)
    monkeypatch.setattr(sys, "stderr", err)
    episodes = [{"id": "e1", "topic": "Nouns"}, {"id": "e2", "topic": "Verbs"}]
    series = SimpleNamespace(subject_dir=sdir, data={"episodes": episodes})
    rows = plan(series)  # type: ignore[arg-type]
    text = raw.getvalue().decode("cp1252")
    assert [r["id"] for r in rows] == ["e1", "e2"] and text.count("warning: shared textbooks") == 1


def test_good_book_sources_give_no_warning(tmp_path):
    root = tmp_path / "sources"
    sdir = root / "msce" / "class-4" / "paper-1" / "english"
    sdir.mkdir(parents=True)
    (root / "msce" / "exam.yaml").write_text("medium: marathi\nbook_sources: [balbharati]\n", encoding="utf-8")
    assert book_dirs_checked(sdir) == ([], None)


# ---------------------------------------------------------------- 2.5 empty board.yaml
@pytest.mark.parametrize("text", ["", "# only a comment\n", "boards:\n", "---\n"])
def test_empty_board_yaml_is_fine(src, text):
    (src / "boards" / "board.yaml").write_text(text, encoding="utf-8")
    (src / "boards" / "ncert").mkdir()
    (src / "boards" / "ncert" / "board.yaml").write_text("# nothing yet\n", encoding="utf-8")
    cfg = load_board_config(src)
    assert set(cfg) == {"balbharati", "ncert"} and cfg["ncert"]["adapter"] == "ncert"


def test_board_yaml_still_rejects_real_mistakes(src):
    (src / "boards" / "board.yaml").write_text("- a list\n", encoding="utf-8")
    with pytest.raises(BoardError, match="boards:"):
        load_board_config(src)
    (src / "boards" / "board.yaml").write_text("boards: {balbharati: {allowed_domains: x.test}}\n", encoding="utf-8")
    with pytest.raises(BoardError, match="allowed_domains"):
        load_board_config(src)


# ---------------------------------------------------------------- 2.6 malformed exam.yaml / class.yaml
def test_malformed_exam_yaml_is_a_clear_error(tmp_path):
    root = make_root(tmp_path)
    (root / EXAM / "exam.yaml").write_text("official_sources: [\n  - id: x\n", encoding="utf-8")
    with pytest.raises(F.FetchError, match=r"exam\.yaml: invalid YAML"):
        F.load_sources(root, EXAM)
    (root / EXAM / "exam.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(F.FetchError, match="must be a mapping"):
        F.load_sources(root, EXAM)


def test_malformed_class_yaml_is_a_clear_error(tmp_path, project, capsys):
    root = make_root(tmp_path)
    (root / EXAM / KLASS / "class.yaml").write_text("papers: [paper-1\n", encoding="utf-8")
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"])
    with pytest.raises(F.FetchError, match=r"class\.yaml: invalid YAML"):
        F.fetch(root, scope, client=FakeClient({}, {}), dry_run=True)
    import shutil

    shutil.copytree(root, project.root / "sources", dirs_exist_ok=True)
    rc = main(["--root", str(project.root), "sources", "fetch", "--exam", EXAM, "--class", KLASS, "--medium", "marathi"])
    assert rc == 2 and "class.yaml: invalid YAML" in capsys.readouterr().err


def test_empty_class_yaml_says_empty_not_missing(tmp_path):
    root = make_root(tmp_path)
    (root / EXAM / KLASS / "class.yaml").write_text("", encoding="utf-8")
    with pytest.raises(F.FetchError, match="is empty"):
        F.fetch(root, F.Scope(EXAM, KLASS, "marathi"), client=FakeClient({}, {}), dry_run=True)


# ---------------------------------------------------------------- 3. slugs, replace, filenames, robustness
@pytest.mark.parametrize(("field", "value"), [
    ("exam", "../x"), ("exam", ".."), ("exam", "a/b"), ("exam", "a\\b"), ("exam", ".hidden"), ("exam", "CON"),
    ("klass", "../class-4"), ("klass", ""), ("klass", "-rf"), ("medium", "mar/athi"),
    ("papers", ["../paper-1"]), ("papers", ["nul"]), ("subjects", ["..\\x"]), ("subjects", ["_x"]),
])
def test_scope_parts_must_be_safe_slugs(tmp_path, field, value):
    root = make_root(tmp_path)
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"])
    setattr(scope, field, value)
    before = sorted(p for p in tmp_path.rglob("*"))
    with pytest.raises(F.FetchError, match="not a safe name"):
        F.fetch(root, scope, client=FakeClient({}, {}))
    assert sorted(p for p in tmp_path.rglob("*")) == before


def test_safe_slugs_still_work():
    for v in ("msce-scholarship", "class-4", "paper_2", "मराठी", "english"):
        assert F.check_slug(v, "--x") == v


def test_cli_exam_escape_is_rejected(project, capsys):
    rc = main(["--root", str(project.root), "sources", "fetch", "--exam", "../x", "--class", KLASS, "--medium", "marathi"])
    assert rc == 2 and "not a safe name" in capsys.readouterr().err
    assert not (project.root / "x").exists()


def test_tampered_resume_scope_is_rejected(tmp_path):
    root = make_root(tmp_path)
    run = F.Run("r1", F.Scope("../evil", KLASS, "marathi"), "t")
    (F.run_path(root, "r1")).mkdir(parents=True)
    (F.run_path(root, "r1") / "run.json").write_text(json.dumps(run.to_json()), encoding="utf-8")
    with pytest.raises(F.FetchError, match="not a safe name"):
        F.fetch(root, F.Scope("", "", ""), client=FakeClient({}, {}), resume="r1")


def test_replace_with_retry_survives_a_brief_windows_lock(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("new")
    real, calls = util.os.replace, []

    def flaky(s, d):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("locked by antivirus")
        real(s, d)

    monkeypatch.setattr(util.os, "replace", flaky)
    monkeypatch.setattr(util.time, "sleep", lambda s: None)
    util.replace_with_retry(a, b)
    assert b.read_text() == "new" and len(calls) == 3
    calls.clear()
    monkeypatch.setattr(util.os, "replace", lambda s, d: (_ for _ in ()).throw(PermissionError("still locked")))
    with pytest.raises(PermissionError):
        util.replace_with_retry(b, a, attempts=2)


def test_fetch_files_through_replace_with_retry(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    page = '<ul><li><a href="/f/syl.pdf">Class 4 Marathi syllabus</a></li></ul>'
    client = FakeClient({f"{HOST}/catalog.html": page}, {f"{HOST}/f/syl.pdf": pdf_bytes(tmp_path, "Class 4 Marathi syllabus")})
    used: list[Path] = []
    real = F.replace_with_retry
    monkeypatch.setattr(F, "replace_with_retry", lambda s, d: (used.append(Path(d)), real(s, d))[1])
    res = F.fetch(root, F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["syllabus"]), client=client)
    assert [i.status for i in res.run.items] == ["filed"]
    assert used and used[0].name == "syl.pdf" and used[0].is_file()


@pytest.mark.parametrize(("name", "want"), [
    ("CON.pdf", "_CON.pdf"), ("con", "_con"), ("nul.tar.pdf", "_nul.tar.pdf"), ("Com1.pdf", "_Com1.pdf"),
    ("LPT9.pdf", "_LPT9.pdf"), ("aux .pdf", "_aux .pdf"), ("console.pdf", "console.pdf"), ("COM10.pdf", "COM10.pdf"),
    ("book.pdf.", "book.pdf"),
])
def test_windows_safe_name(name, want):
    assert util.windows_safe_name(name) == want


def test_long_names_are_shortened_uniquely():
    a, b = util.windows_safe_name("x" * 300 + "a.pdf"), util.windows_safe_name("x" * 300 + "b.pdf")
    assert len(a) <= util.MAX_FILENAME_CHARS and a.endswith(".pdf") and a != b


def test_fetch_and_board_filenames_avoid_reserved_names():
    assert F.safe_filename("https://x.test/f/CON.pdf") == "_CON.pdf"
    assert F.safe_filename("https://x.test/f/nul") == "_nul.pdf"
    assert len(F.safe_filename("https://x.test/f/" + "a" * 400 + ".pdf")) <= util.MAX_FILENAME_CHARS
    assert boards._filename_for("https://x.test/aux.pdf", "t") == "_aux.pdf"
    assert boards._filename_for("https://x.test/view?id=1", "PRN") == "_prn.pdf"
    assert len(boards._filename_for("https://x.test/" + "b" * 400 + ".pdf", "t")) <= util.MAX_FILENAME_CHARS


def test_board_subject_folder_is_windows_safe(src):
    net = Net({"https://ncert.test/books.json": json.dumps([
        {"title": "T", "url": "https://ncert.test/a.pdf", "class": "4", "medium": "english", "subject": "con"}])})
    books = boards.get_adapter("ncert").list_books({"catalog_url": "https://ncert.test/books.json"}, "ncert", "class-4",
                                                   "english", fetcher=net)
    assert [b.subject for b in books] == ["_con"]


def test_non_int_max_pages_is_a_fetch_error():
    cfg = source_cfg(entry_urls=[{"url": f"{HOST}/catalog.html", "max_pages": "abc"}])
    with pytest.raises(F.FetchError, match="max_pages must be a whole number"):
        F.parse_sources({"official_sources": [cfg]})
    ok = F.parse_sources({"official_sources": [source_cfg(entry_urls=[{"url": f"{HOST}/c.html", "max_pages": "3"}])]})
    assert ok[0].entries[0].max_pages == 3


def test_provenance_reader_skips_non_dict_lines(tmp_path):
    root = make_root(tmp_path)
    scope = F.Scope(EXAM, KLASS, "marathi")
    path = F.provenance_path(root, scope)
    path.write_text('[1, 2]\n"text"\n42\nnot json\n{"url": "u", "decision": "filed"}\n', encoding="utf-8")
    assert F._read_provenance(root, scope) == [{"url": "u", "decision": "filed"}]
