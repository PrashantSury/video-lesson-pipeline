"""eBalbharati postback adapter: saved (trimmed) real page/answer fixtures and fake transports. No network."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs

import pytest
import yaml

from vlp.sources import boards
from vlp.sources import fetch as F
from vlp.sources.boards import (
    BoardError,
    board_allowed_domains,
    fetch_books,
    get_adapter,
    load_board_config,
    resolve_exam_book_sources,
)
from vlp.sources.boards_ebalbharati import POST_USER_AGENT, book_cards, subject_of

FIX = Path(__file__).parent / "fixtures" / "ebalbharati"
URL = "https://books.ebalbharati.in/ebook.aspx"
PAGE = (FIX / "ebook_page.html").read_text(encoding="utf-8")
ANSWER_C4_MR = (FIX / "answer_class4_marathi.txt").read_text(encoding="utf-8")  # real answer: class 4, Marathi, 1 page


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket
    import urllib.request

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("test tried to use the network")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)


def card(title: str, pdf_id: str) -> str:
    """One card in the exact markup of the live answer."""
    return (f"<div id='div2' class='bookDetails1' runat='server' ><div id='DivTitle' class='diveTitle' runat='server'>"
            f"<div class=divbooknm title='{title}'>{title}</div></div><div id='btnAddtoCart' class='addtocart_small'>"
            f"<div class='button' onclick='SaveToDisk(\"https://ebooks.ebalbharati.in/pdfs/{pdf_id}.pdf\",\"{pdf_id}.pdf\");'>"
            "Download&nbsp;</div></div></div>")


def answer(cards: list[tuple[str, str]], pages: int, number: int = 1) -> str:
    body = "".join(card(t, i) for t, i in cards)
    return (f'1|#||4|99|updatePanel|upBtn|<span id="lblPageNo">{number}</span> of <span id="lblNoOfPages" '
            f'class="lblDesign">{pages}</span>|{len(body)}|updatePanel|upMain|<div id="divImage"> {body}</div>|')


class PostNet:
    """Fetcher with GET + POST like boards.LiveFetcher; records the POSTs; pages = {(class_id, medium_id, n): answer}."""

    def __init__(self, page: str = PAGE, answers: dict[tuple[str, str, int], str] | None = None) -> None:
        self.page, self.answers, self.gets, self.posts = page, answers or {}, [], []

    def __call__(self, url: str) -> bytes:
        self.gets.append(url)
        return self.page.encode("utf-8")

    def post(self, url: str, body: bytes, headers: dict[str, str] | None = None) -> bytes:
        form = {k: v[0] for k, v in parse_qs(body.decode("ascii"), keep_blank_values=True).items()}
        self.posts.append((url, form, headers or {}))
        cls, med = form["__EVENTARGUMENT"].split("#")[0].split()
        return self.answers[(cls, med, int(form["__EVENTARGUMENT"].split("#")[1]))].encode("utf-8")


def real_net() -> PostNet:
    return PostNet(answers={("204", "301", 1): ANSWER_C4_MR})


def books(subject: str | None = None, net: PostNet | None = None, klass: str = "class-4", medium: str = "marathi"):
    return get_adapter("balbharati").list_books({}, "balbharati", klass, medium, subject, net or real_net())


# ---------------------------------------------------------------- titles -> subjects
@pytest.mark.parametrize(("title", "subject"), [
    ("४ थी गणित मराठी", "maths"),
    ("४ थी बालभारती मराठी", "marathi"),
    ("१० वी कुमारभारती मराठी", "marathi"),
    ("४ थी माय इंग्लिश बुक ", "english"),
    ("१० वी माय इंग्लिश कोर्स   बुक इंग्रजी", "english"),
    ("४ थी बालभारती इंग्रजी", "english"),
    ("४ थी आपल्या सभोवतालचे जग भा १ मराठी", "evs"),
    ("५ वी परिसर अभ्यास भाग-२ इंग्रजी", "evs"),
    ("७ वी सामान्य विज्ञान मराठी", "science"),
    ("१० वी सायन्स ऍन्ड टेक्नॉलॉजी भाग-१ मराठी", "science"),
    ("९ वी विज्ञान आणि तंत्रज्ञान मराठी", "science"),
    ("७ वी इतिहास व नागरिकशास्त्र मराठी", "social-science"),
    ("१० वी इतिहास व राज्यशास्त्र मराठी", "social-science"),
    ("८ वी भूगोल मराठी", "social-science"),
    ("४ थी कार्यशिक्षण मराठी", "co-curricular"),
    ("४ थी  शारीरिक शिक्षण व निरामयता  मराठी", "co-curricular"),
    ("४ थी  कला शिक्षण   मराठी", "co-curricular"),
    ("६ वी व्यावसायिक शिक्षण मराठी", "co-curricular"),
    ("१० वी संरक्षणशास्त्र कार्यपुस्तिका मराठी", "co-curricular"),
    ("५ वी खेळू, करू, शिकू मराठी", "co-curricular"),
    ("८ वी संस्कृतम् आमोद:(संपूर्ण)", "sanskrit"),
    ("८ वी पाली प्रवेश", "pali-ardhamagadhi"),
    ("८ वी सुगमभारती हिंदी", "hindi"),
    ("१ ली बालभारती उर्दु", "urdu"),
    ("८ वी साहित्य भारती (संयुक्त) गुजराती", "gujarati"),
    ("४ थी शिकू मराठी आनंदाने ", "marathi"),
    ("८ वी गरवी (संपूर्ण) गुजराती", "gujarati"),
    ("something else entirely", "general"),
])
def test_subject_of_drops_the_trailing_medium_word(title, subject):
    assert subject_of(title) == subject


def test_the_medium_word_is_not_mistaken_for_the_subject():
    # "गणित मराठी": the generic matcher would see both words; the book is maths, in Marathi medium
    assert subject_of("४ थी गणित मराठी") == "maths" and subject_of("४ थी गणित इंग्रजी") == "maths"
    assert subject_of("४ थी गणित हिंदी") == "maths"


# ---------------------------------------------------------------- parsing real saved data
def test_real_answer_has_eight_class4_marathi_books():
    cards = book_cards(ANSWER_C4_MR)
    assert len(cards) == 8
    assert ("४ थी गणित मराठी", "https://ebooks.ebalbharati.in/pdfs/401060004.pdf") in cards
    assert all(pdf.startswith("https://ebooks.ebalbharati.in/pdfs/") for _t, pdf in cards)


def test_unpaired_cards_are_refused_not_guessed():
    with pytest.raises(BoardError, match="catalog changed"):
        book_cards(card("४ थी गणित मराठी", "1") + "<div class=divbooknm title='x'>x</div>")


# ---------------------------------------------------------------- list_books through the postback
def test_class4_marathi_lists_exam_books_and_skips_cocurricular():
    got = books()
    assert [(b.subject, b.filename) for b in got] == [
        ("english", "403060035.pdf"), ("evs", "401000868.pdf"), ("evs", "401000869.pdf"),
        ("marathi", "401060001.pdf"), ("maths", "401060004.pdf")]
    assert {b.medium for b in got} == {"marathi"} and {b.klass for b in got} == {"class-4"}
    assert not any(b.subject == "co-curricular" for b in got)


def test_cocurricular_only_when_asked():
    got = books("co-curricular")
    assert sorted(b.filename for b in got) == ["401000871.pdf", "401000872.pdf", "401000874.pdf"]
    assert [b.subject for b in books("other")] == ["co-curricular"] * 3


def test_subject_filter():
    assert [b.filename for b in books("maths")] == ["401060004.pdf"]
    assert [b.filename for b in books("Mathematics")] == ["401060004.pdf"]
    assert [b.filename for b in books("environment")] == ["401000868.pdf", "401000869.pdf"]
    assert books("science") == []


def test_post_carries_the_page_fields_and_asp_net_headers():
    net = real_net()
    books(net=net)
    assert net.gets == [URL] and len(net.posts) == 1
    url, form, headers = net.posts[0]
    assert url == URL
    assert form["__EVENTTARGET"] == "upBtn" and form["__EVENTARGUMENT"] == " 204 301#1"
    assert form["__VIEWSTATE"].startswith("/wEPDwUKMTc5MzA0NTUwMA") and form["__VIEWSTATEGENERATOR"] == "F2067C02"
    assert form["__EVENTVALIDATION"].startswith("/wEdAASqtFvPJ76Z9yXA") and form["txtyear"] == "2026"
    assert form["ScriptManager1"] == "upBtn|upBtn" and form["__ASYNCPOST"] == "true" and form["txtSelected"] == ""
    assert headers["X-MicrosoftAjax"] == "Delta=true" and headers["Referer"] == URL
    assert headers["User-Agent"] == POST_USER_AGENT and POST_USER_AGENT.startswith("Mozilla/5.0 (compatible;")


@pytest.mark.parametrize(("klass", "medium", "arg"), [("class-4", "english", " 204 303#1"), ("class-10", "marathi", " 210 301#1"),
                                                      ("class-7", "hindi", " 207 302#1")])
def test_class_and_medium_ids(klass, medium, arg):
    net = PostNet(answers={(arg.split("#")[0].split()[0], arg.split("#")[0].split()[1], 1): answer([], 1)})
    assert books(net=net, klass=klass, medium=medium) == []
    assert net.posts[0][1]["__EVENTARGUMENT"] == arg


def test_paging_follows_lblNoOfPages_and_dedupes():
    p1 = answer([("८ वी गणित मराठी", "801"), ("८ वी भूगोल मराठी", "802"), ("८ वी कला शिक्षण   मराठी", "803")], 2, 1)
    p2 = answer([("८ वी भूगोल मराठी", "802"), ("८ वी सामान्य विज्ञान मराठी", "804"),
                 ("८ वी इतिहास व नागरिकशास्त्र मराठी", "805")], 2, 2)
    net = PostNet(answers={("208", "301", 1): p1, ("208", "301", 2): p2})
    got = books(net=net, klass="class-8")
    assert [a[1]["__EVENTARGUMENT"] for a in net.posts] == [" 208 301#1", " 208 301#2"]
    assert [(b.subject, b.filename) for b in got] == [("maths", "801.pdf"), ("science", "804.pdf"),
                                                      ("social-science", "802.pdf"), ("social-science", "805.pdf")]


def test_history_geography_and_civics_share_social_science():
    net = PostNet(answers={("207", "301", 1): answer([("७ वी इतिहास व नागरिकशास्त्र मराठी", "1"), ("७ वी भूगोल मराठी", "2")], 1)})
    assert [b.filename for b in books("history", net, "class-7")] == ["1.pdf", "2.pdf"]
    assert [b.filename for b in books("geography", net, "class-7")] == ["1.pdf", "2.pdf"]
    assert [b.filename for b in books("social-science", net, "class-7")] == ["1.pdf", "2.pdf"]


def test_error_answer_from_the_server_is_a_clear_error():
    msg = "179|error|500|The page is performing an async postback but the ScriptManager.SupportsPartialRendering is false.|"
    with pytest.raises(BoardError, match=r"refused the request \(HTTP 500\).*SupportsPartialRendering"):
        books(net=PostNet(answers={("204", "301", 1): msg}))


def test_transient_timeouts_are_retried_but_other_errors_are_not():
    class Flaky(PostNet):
        def __init__(self, fails: int, reason: str) -> None:
            super().__init__(answers={("204", "301", 1): ANSWER_C4_MR})
            self.fails, self.reason, self.attempts = fails, reason, 0

        def post(self, url, body, headers=None):
            self.attempts += 1
            if self.attempts <= self.fails:
                raise BoardError(f"{url}: {self.reason}")
            return super().post(url, body, headers)

    ok = Flaky(2, "network_error: The read operation timed out")
    assert len(books(net=ok)) == 5 and ok.attempts == 3
    blocked = Flaky(1, "disallowed_by_robots_txt")
    with pytest.raises(BoardError, match="robots"):
        books(net=blocked)
    assert blocked.attempts == 1
    dead = Flaky(9, "network_error: boom")
    with pytest.raises(BoardError, match="boom"):
        books(net=dead)
    assert dead.attempts == 3


def test_fetcher_without_post_is_refused_with_a_hint():
    plain = lambda url: PAGE.encode("utf-8")  # noqa: E731
    with pytest.raises(BoardError, match="can POST"):
        get_adapter("balbharati").list_books({}, "balbharati", "class-4", "marathi", None, plain)


def test_unknown_class_for_the_site_is_refused():
    with pytest.raises(BoardError, match="no filter"):
        books(net=PostNet(), medium="urdu")


def test_static_catalog_pages_still_use_the_generic_parser():
    html = '<h2>Class 4 - Marathi Medium</h2><table><tr><td>Maths</td><td><a href="m.pdf">Maths</a></td></tr></table>'
    net = PostNet(page=html)
    got = get_adapter("ebalbharati").list_books({"catalog_url": "https://books.ebalbharati.in/static"}, "balbharati",
                                                "class-4", "marathi", None, net)
    assert [(b.subject, b.url) for b in got] == [("maths", "https://books.ebalbharati.in/m.pdf")] and net.posts == []


# ---------------------------------------------------------------- defaults work without any board.yaml
def test_builtin_balbharati_points_at_the_verified_catalog(tmp_path):
    cfg = load_board_config(tmp_path / "sources")["balbharati"]
    adapter = get_adapter(str(cfg["adapter"]))
    assert adapter is get_adapter("ebalbharati_postback") is get_adapter("ebalbharati") is get_adapter("balbharati")
    assert adapter.catalog_url(cfg, "class-4", "marathi") == URL
    domains = board_allowed_domains(cfg, URL)
    assert domains == ("ebalbharati.in",)
    assert F.host_allowed("https://ebooks.ebalbharati.in/pdfs/401060004.pdf", domains)  # PDFs live on a sibling host
    assert not F.host_allowed("https://evil.example.com/pdfs/401060004.pdf", domains)


def test_board_yaml_may_name_the_postback_adapter_explicitly(tmp_path):
    (tmp_path / "sources" / "boards").mkdir(parents=True)
    (tmp_path / "sources" / "boards" / "board.yaml").write_text(
        yaml.safe_dump({"boards": {"balbharati": {"adapter": "ebalbharati_postback", "catalog_url": URL,
                                                  "allowed_domains": ["ebalbharati.in"]}}}), encoding="utf-8")
    cfg = load_board_config(tmp_path / "sources")["balbharati"]
    assert get_adapter(cfg["adapter"]).name == "ebalbharati"


def test_fetch_books_dry_run_end_to_end(tmp_path):
    lines: list[str] = []
    (tmp_path / "sources").mkdir()
    res = fetch_books(tmp_path / "sources", "balbharati", "class-4", "marathi", dry_run=True, fetcher=real_net(),
                      printer=lines.append)
    assert len(res.state.items) == 5 and res.counts == {"pending": 5}
    assert any("would download https://ebooks.ebalbharati.in/pdfs/401060004.pdf -> balbharati/class-4/marathi/maths/"
               "401060004.pdf" in ln for ln in lines)
    assert not (tmp_path / "sources" / "boards").exists()  # dry run writes nothing


def test_a_pdf_outside_allowed_domains_is_still_refused(tmp_path):
    evil = answer([("४ थी गणित मराठी", "1")], 1).replace("ebooks.ebalbharati.in", "evil.example.com")
    lines: list[str] = []
    (tmp_path / "sources").mkdir()
    res = fetch_books(tmp_path / "sources", "balbharati", "class-4", "marathi", dry_run=True,
                      fetcher=PostNet(answers={("204", "301", 1): evil}), printer=lines.append)
    assert res.state.items == [] and any("[refused] https://evil.example.com/pdfs/1.pdf" in ln for ln in lines)


# ---------------------------------------------------------------- the guarded live fetcher can POST
class RecordingClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def request(self, url, *, method="GET", allow=None, data=None, headers=None):
        self.calls.append({"url": url, "method": method, "data": data, "headers": headers, "allow": allow})
        return F.Response(url, 200, "text/plain", b"answer")


def test_live_fetcher_post_goes_through_the_allowlist():
    client = RecordingClient()
    fx = boards.make_live_fetcher(("ebalbharati.in",), client=client)
    assert fx(URL) == b"answer" and fx.post(URL, b"a=1", {"X-MicrosoftAjax": "Delta=true"}) == b"answer"
    get, post = client.calls
    assert get["method"] == "GET" and get["data"] is None and get["headers"] is None
    assert post["method"] == "POST" and post["data"] == b"a=1" and post["headers"] == {"X-MicrosoftAjax": "Delta=true"}
    assert post["allow"]("https://ebooks.ebalbharati.in/x") and not post["allow"]("https://evil.example.com/x")
    with pytest.raises(BoardError, match="outside_allowed_domains"):
        fx.post("https://evil.example.com/ebook.aspx", b"a=1")
    assert len(client.calls) == 2  # the refused POST never reached the client


def test_urllib_client_sends_the_body_and_headers(monkeypatch):
    seen = {}

    class Resp:
        status, headers = 200, {"Content-Type": "text/plain"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return URL

        def read(self, n=-1):
            return b"ok"

    class Opener:
        def open(self, req, timeout=None):
            seen.update(method=req.get_method(), data=req.data, ua=req.get_header("User-agent"),
                        ajax=req.get_header("X-microsoftajax"), timeout=timeout)
            return Resp()

    monkeypatch.setattr(F.urllib.request, "build_opener", lambda *a: Opener())
    client = F.UrllibClient(delay=0, respect_robots=False, timeout=77)
    client.request(URL, method="POST", data=b"x=1",
                   headers={"User-Agent": "Mozilla/5.0 (compatible; t)", "X-MicrosoftAjax": "Delta=true"})
    assert seen == {"method": "POST", "data": b"x=1", "ua": "Mozilla/5.0 (compatible; t)", "ajax": "Delta=true", "timeout": 77}


# ---------------------------------------------------------------- exam.yaml book_sources: book_class + subject_map
def make_books(sources: Path, *folders: str) -> dict[str, Path]:
    out = {}
    for f in folders:
        d = sources / "boards" / "balbharati" / f
        d.mkdir(parents=True)
        out[f] = d
    return out


def make_exam(sources: Path, exam: str, book_sources: list) -> None:
    (sources / exam).mkdir(parents=True, exist_ok=True)
    (sources / exam / "exam.yaml").write_text(yaml.safe_dump({"name": exam, "medium": "marathi", "book_sources": book_sources}))


def test_book_class_lets_an_exam_use_textbooks_of_other_classes(tmp_path):
    s = tmp_path / "sources"
    d = make_books(s, "class-4/marathi/evs", "class-5/marathi/evs", "class-6/marathi/science", "class-9/marathi/science")
    make_exam(s, "hb", [{"board": "balbharati", "class": "class-6", "book_class": ["class-4", "class-5", "class-6"],
                         "subjects": ["science", "evs"], "subject_map": {"science": ["science", "evs"]}}])
    assert resolve_exam_book_sources(s, "hb", "class-6", "science") == sorted(
        [d["class-4/marathi/evs"], d["class-5/marathi/evs"], d["class-6/marathi/science"]])
    assert resolve_exam_book_sources(s, "hb", "class-9", "science") == []  # entry is for the class-6 exam only


def test_subject_map_links_differently_named_exam_subjects(tmp_path):
    s = tmp_path / "sources"
    d = make_books(s, "class-5/marathi/maths", "class-5/marathi/marathi", "class-5/marathi/evs", "class-5/marathi/english")
    make_exam(s, "jn", [{"board": "balbharati", "class": "class-5", "subjects": ["maths", "marathi", "evs"],
                         "subject_map": {"arithmetic": "maths", "language": "marathi"}}])
    assert resolve_exam_book_sources(s, "jn", "class-5", "arithmetic") == [d["class-5/marathi/maths"]]
    assert resolve_exam_book_sources(s, "jn", "class-5", "language") == [d["class-5/marathi/marathi"]]
    assert resolve_exam_book_sources(s, "jn", "class-5", "evs") == [d["class-5/marathi/evs"]]
    assert resolve_exam_book_sources(s, "jn", "class-5", "mental-ability") == []  # no textbook for it
    assert resolve_exam_book_sources(s, "jn", "class-5") == sorted(
        [d["class-5/marathi/evs"], d["class-5/marathi/marathi"], d["class-5/marathi/maths"]])  # english not listed


def test_subject_map_must_be_a_mapping(tmp_path):
    s = tmp_path / "sources"
    make_exam(s, "bad", [{"board": "balbharati", "subject_map": ["maths"]}])
    with pytest.raises(BoardError, match="subject_map"):
        resolve_exam_book_sources(s, "bad", "class-5", "maths")
