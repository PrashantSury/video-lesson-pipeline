"""vlp sources fetch: official-sources MVP. Every test uses a fake HTTP client and in-memory catalog pages;
nothing here touches the network."""

from __future__ import annotations

import io
import json
import subprocess
import urllib.request
from pathlib import Path

import pytest
import yaml

from vlp.cli import main
from vlp.sources import fetch as F
from vlp.sources.ingest import say
from vlp.sources.sources import init_tree

pymupdf = pytest.importorskip("pymupdf")
REPO = Path(__file__).resolve().parents[1]
FONT = REPO / "src/vlp/assets/fonts/Mukta-Regular.ttf"
HOST = "https://council.example.org"
EXAM, KLASS = "msce-scholarship", "class-4"


def pdf_bytes(tmp: Path, *pages: str) -> bytes:
    path = tmp / "_t.pdf"
    doc = pymupdf.open()
    for text in pages or ("",):
        page = doc.new_page()
        page.insert_font(fontname="mukta", fontfile=str(FONT))
        for i, line in enumerate(text.splitlines()):
            page.insert_text((72, 72 + 24 * i), line, fontname="mukta", fontsize=16)
    doc.save(path)
    doc.close()
    data = path.read_bytes()
    path.unlink()
    return data


class FakeClient:
    """Serves pages/PDFs from dicts and records every request. Unknown URLs are 404."""

    def __init__(self, pages: dict[str, str], pdfs: dict[str, bytes], redirects: dict[str, str] | None = None):
        self.pages, self.pdfs, self.redirects = pages, pdfs, redirects or {}
        self.calls: list[tuple[str, str]] = []
        self.explode_on: str | None = None

    def request(self, url, *, method="GET", allow=None):
        self.calls.append((method, url))
        if url == self.explode_on:
            raise KeyboardInterrupt
        final = self.redirects.get(url, url)
        if url in self.pdfs:
            return F.Response(final, 200, "application/pdf", b"" if method == "HEAD" else self.pdfs[url])
        if url in self.pages:
            return F.Response(final, 200, "text/html; charset=utf-8", b"" if method == "HEAD" else self.pages[url].encode())
        return F.Response(final, 404, "", b"")

    def downloads(self) -> list[str]:
        return [u for m, u in self.calls if m == "GET" and u.endswith(".pdf")]


def source_cfg(**over):
    cfg = {"id": "council", "publisher": "Example Council", "authority": "exam_authority",
           "allowed_domains": ["council.example.org"], "adapter": "html_links",
           "document_types": ["syllabus", "previous-papers", "answer-keys"],
           "entry_urls": [{"url": f"{HOST}/catalog.html", "kinds": ["syllabus", "previous-papers", "answer-keys"]}]}
    cfg.update(over)
    return cfg


def make_root(tmp_path: Path, sources: list[dict] | None = None, subjects=("marathi", "maths")) -> Path:
    root = tmp_path / "sources"
    init_tree(root, EXAM, KLASS, ["paper-1"], list(subjects), exam_name="MSCE", medium="marathi")
    path = root / EXAM / "exam.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["official_sources"] = sources or [source_cfg()]
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return root


CATALOG = """<html><body><h2>Class 4 Scholarship</h2><ul>
<li><a href="/f/syl.pdf">इयत्ता ४ थी मराठी अभ्यासक्रम</a></li>
<li><a href="/f/q2026a.pdf">Class 4 Marathi question paper 2026 Set A (Marathi medium)</a></li>
<li><a href="/f/q2026a.pdf#again">Class 4 Marathi question paper 2026 Set A (Marathi medium)</a></li>
<li><a href="/f/key2026a.pdf">Answer key 2026 Set A Class 4 Marathi</a></li>
<li><a href="/f/combo.pdf">Class 4 question paper 2025 Marathi and Maths</a></li>
<li><a href="/f/old.pdf">Class 4 Marathi question paper (older)</a></li>
<li><a href="/viewer/view?id=7">Class 4 Marathi syllabus online viewer</a></li>
<li><a href="https://evil.example.com/x.pdf">Class 4 Marathi 2026 question paper</a></li>
<li><a href="/f/c5.pdf">Class 5 Marathi syllabus</a></li>
<li><a href="mailto:a@b.c">Contact</a></li>
</ul><a href="/catalog.html?page=2">Next</a></body></html>"""
PAGE2 = """<ul><li><a href="/f/key2025b.pdf">Answer key 2025 Set B Class 4 Marathi</a></li></ul>"""


@pytest.fixture
def world(tmp_path):
    root = make_root(tmp_path)
    t = tmp_path
    pdfs = {
        f"{HOST}/f/syl.pdf": pdf_bytes(t, "Class 4 Marathi syllabus"),
        f"{HOST}/f/q2026a.pdf": pdf_bytes(t, "Class 4 Marathi question paper 2026"),
        f"{HOST}/f/key2026a.pdf": pdf_bytes(t, "Answer key 2026 Marathi"),
        f"{HOST}/f/key2025b.pdf": pdf_bytes(t, "Answer key 2025 Set B Marathi"),
        f"{HOST}/f/combo.pdf": pdf_bytes(t, "Marathi and Maths 2025"),
        f"{HOST}/f/old.pdf": pdf_bytes(t, "Marathi old paper"),
        f"{HOST}/f/c5.pdf": pdf_bytes(t, "Class 5"),
    }
    pages = {f"{HOST}/catalog.html": CATALOG, f"{HOST}/catalog.html?page=2": PAGE2,
             f"{HOST}/viewer/view?id=7": "<html>viewer</html>"}
    client = FakeClient(pages, pdfs)
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"])
    return root, client, scope


def snapshot(base: Path) -> dict[str, bytes]:
    return {str(p.relative_to(base)): p.read_bytes() for p in sorted(base.rglob("*")) if p.is_file()}


def statuses(result: F.FetchResult) -> dict[str, str]:
    return {i.url.rsplit("/", 1)[-1]: i.status for i in result.run.items}


# ---------------------------------------------------------------- 1. gap check
def test_gap_check_by_year_and_kind(tmp_path):
    root = make_root(tmp_path)
    sub = root / EXAM / KLASS / "paper-1" / "marathi"
    (sub / "syllabus" / "s.pdf").write_bytes(b"x")
    (sub / "previous-papers" / "2026-A-marathi.pdf").write_bytes(b"x")
    (sub / "answer-keys" / "2026-A.json").write_text("{}", encoding="utf-8")
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], years=[2025, 2026])
    targets = {t.label(): t.hit for t in F.build_targets(root, scope, F.load_sources(root, EXAM))}
    assert targets["paper-1/marathi/syllabus"] is True          # content file present; README ignored
    assert targets["paper-1/marathi/previous-papers [2026]"] is True
    assert targets["paper-1/marathi/previous-papers [2025]"] is False
    assert targets["paper-1/marathi/answer-keys [2026]"] is True  # the key JSON counts
    assert targets["paper-1/marathi/answer-keys [2025]"] is False


def test_local_hit_is_not_fetched(world):
    root, client, scope = world
    scope.kinds = ["syllabus"]
    (root / EXAM / KLASS / "paper-1" / "marathi" / "syllabus" / "mine.pdf").write_bytes(b"x")
    res = F.fetch(root, scope, client=client)
    assert not res.run.gaps and not res.run.items and client.calls == []


def test_year_filter_limits_downloads(world):
    root, client, scope = world
    scope.kinds, scope.years = ["answer-keys"], [2025]
    res = F.fetch(root, scope, client=client, dry_run=True)
    assert [i.url.rsplit("/", 1)[-1] for i in res.run.items] == ["key2025b.pdf"]
    assert any("other year (2026)" in o["reason"] for o in res.run.out_of_scope)


# ---------------------------------------------------------------- 2. dry run
def test_dry_run_writes_and_downloads_nothing(world, tmp_path):
    root, client, scope = world
    before = snapshot(tmp_path)
    res = F.fetch(root, scope, client=client, dry_run=True)
    assert snapshot(tmp_path) == before
    assert client.downloads() == []
    assert not (root / "inbox").exists()
    assert any(i.status == "pending" for i in res.run.items)
    out: list[str] = []
    F.report(res, root, printer=out.append)
    text = "\n".join(out)
    assert "DRY RUN" in text and "would-download" in text and "GAP" in text
    assert "sources/msce-scholarship/class-4/paper-1/marathi/previous-papers/2026-A-marathi.pdf" in text


# ---------------------------------------------------------------- 3. html_links adapter
def test_adapter_pagination_dedup_domain_and_viewer(world):
    root, client, scope = world
    res = F.fetch(root, scope, client=client, dry_run=True)
    names = [i.url.rsplit("/", 1)[-1] for i in res.run.items]
    assert names.count("q2026a.pdf") == 1 and res.run.duplicate_links == 1          # fragment + repeat merged
    assert "key2025b.pdf" in names                                                   # page 2 followed
    assert all("evil.example.com" not in i.url for i in res.run.items)
    assert {"url": "https://evil.example.com/x.pdf", "reason": "outside_allowed_domains", "source": "council"} in res.run.rejected
    viewer = next(i for i in res.run.items if "viewer" in i.url)
    assert viewer.status == "link_only" and viewer.reason == "non_downloadable_viewer"
    assert next(i for i in res.run.items if i.url.endswith("syl.pdf")).text == "इयत्ता ४ थी मराठी अभ्यासक्रम"
    assert any("other class" in o["reason"] for o in res.run.out_of_scope)            # class-5 file skipped


def test_adapter_respects_max_pages(tmp_path):
    pages = {f"{HOST}/c.html": '<a href="/c.html?page=2">Next</a><a href="/a.pdf">A</a>',
             f"{HOST}/c.html?page=2": '<a href="/c.html?page=3">Next</a><a href="/b.pdf">B</a>',
             f"{HOST}/c.html?page=3": '<a href="/c.pdf">C</a>'}
    src = F.parse_sources({"official_sources": [source_cfg(entry_urls=[{"url": f"{HOST}/c.html", "max_pages": 2}])]})[0]
    disc = F.html_links(src, src.entries[0], F.Fetcher(FakeClient(pages, {}), src))
    assert disc.pages == 2 and [lk.url.rsplit("/", 1)[-1] for lk in disc.links] == ["a.pdf", "b.pdf"]
    assert any("max_pages=2" in w for w in disc.warnings)


def test_adapter_context_and_layout_drift_warning():
    html = '<h3>Class 4</h3><table><tr><td>Marathi</td><td><a href="/x.pdf" title="Syllabus">PDF</a></td></tr></table>'
    link = F.parse_links(html)[0]
    assert link["text"] == "PDF" and link["title"] == "Syllabus" and "Marathi" in link["context"] and "Class 4" in link["context"]
    src = F.parse_sources({"official_sources": [source_cfg()]})[0]
    disc = F.html_links(src, src.entries[0], F.Fetcher(FakeClient({f"{HOST}/catalog.html": "<p>moved</p>"}, {}), src))
    assert any("no links found" in w for w in disc.warnings)
    gone = F.html_links(src, src.entries[0], F.Fetcher(FakeClient({}, {}), src))
    assert any("http_404" in w for w in gone.warnings)  # a dead catalog page warns instead of crashing


def test_redirect_outside_allowed_domains_fails_item(world):
    root, client, scope = world
    client.redirects[f"{HOST}/f/syl.pdf"] = "https://evil.example.com/syl.pdf"
    scope.kinds = ["syllabus"]
    res = F.fetch(root, scope, client=client)
    item = next(i for i in res.run.items if i.url.endswith("syl.pdf"))
    assert item.status == "failed" and item.reason == "redirect_outside_allowed_domains"
    assert not list((root / EXAM).rglob("syllabus/*.pdf"))


# ---------------------------------------------------------------- 4/5. filing, staging, canonical names
def test_full_run_files_stages_and_names(world):
    root, client, scope = world
    res = F.fetch(root, scope, client=client)
    sub = root / EXAM / KLASS / "paper-1" / "marathi"
    st = statuses(res)
    assert st["syl.pdf"] == "filed" and (sub / "syllabus" / "syl.pdf").is_file()
    assert st["q2026a.pdf"] == "filed" and (sub / "previous-papers" / "2026-A-marathi.pdf").is_file()   # canonical
    assert st["key2026a.pdf"] == "filed" and (sub / "answer-keys" / "2026-A.pdf").is_file()
    assert st["key2025b.pdf"] == "filed" and (sub / "answer-keys" / "2025-B.pdf").is_file()
    assert st["old.pdf"] == "filed" and (sub / "previous-papers" / "old.pdf").is_file()                 # year/set unclear: keep name
    assert st["combo.pdf"] == "staged"
    combo = next(i for i in res.run.items if i.url.endswith("combo.pdf"))
    assert "ambiguous" in combo.reason and "subject" in combo.reason
    assert (res.run_dir / combo.file).is_file()                                                         # still in staging
    assert not list(sub.rglob("combo.pdf"))
    assert (sub / "index.json").is_file()
    assert not list((sub / "answer-keys").rglob("*.json"))  # never generates key JSON
    assert all(p == sub / "index.json" or p.is_relative_to(sub / ".vlp-pages") for p in sub.rglob("*.json"))
    assert st["view?id=7"] == "link_only"


def test_unclear_fields_stay_staged_never_misfiled(tmp_path):
    root = make_root(tmp_path)
    pages = {f"{HOST}/catalog.html": '<a href="/f/scan.pdf">Class 4 syllabus</a>'}
    client = FakeClient(pages, {f"{HOST}/f/scan.pdf": pdf_bytes(tmp_path, "")})
    res = F.fetch(root, F.Scope(EXAM, KLASS, "marathi"), client=client)
    item = res.run.items[0]
    assert item.status == "staged" and "missing" in item.reason and "subject" in item.reason
    assert (res.run_dir / item.file).is_file()


def test_canonical_name_rules():
    c = F.canonical_name
    assert c("previous-papers", "x.pdf", "2026 Set A Marathi medium paper", "", "maths") == ("2026-A-marathi.pdf", True)
    assert c("previous-papers", "x.pdf", "2026 Set A English", "", "maths") == ("2026-A-english.pdf", True)
    assert c("previous-papers", "x.pdf", "2026 Set A Marathi", "", "marathi") == ("x.pdf", False)     # "marathi" may be the subject
    assert c("previous-papers", "x.pdf", "2026 paper", "", "maths") == ("x.pdf", False)               # no set
    assert c("previous-papers", "x.pdf", "2025-26 Set A Marathi medium", "", "maths") == ("x.pdf", False)  # year span
    assert c("previous-papers", "x.pdf", "2025 and 2026 Set A Marathi medium", "", "maths") == ("x.pdf", False)
    assert c("previous-papers", "2026-A-marathi.pdf", "", "", "marathi") == ("2026-A-marathi.pdf", False)
    assert c("answer-keys", "k.pdf", "Key 2026 Set C", "", "marathi") == ("2026-C.pdf", True)
    assert c("answer-keys", "k.pdf", "Key 2026", "", "marathi") == ("k.pdf", False)
    assert c("syllabus", "s.pdf", "2026 Set A", "", "marathi") == ("s.pdf", False)
    assert F.detect_medium_marker("मराठी माध्यम") == "marathi" and F.detect_medium_marker("Marathi paper") is None


# ---------------------------------------------------------------- 6. duplicates and conflicts
def one_item_world(tmp_path, data: bytes):
    root = make_root(tmp_path)
    client = FakeClient({f"{HOST}/catalog.html": '<a href="/f/q.pdf">Class 4 Marathi question paper 2026 Set A Marathi medium</a>'},
                        {f"{HOST}/f/q.pdf": data})
    return root, client, F.Scope(EXAM, KLASS, "marathi", kinds=["previous-papers"])


def test_identical_file_already_local_is_duplicate(tmp_path):
    data = pdf_bytes(tmp_path, "Class 4 Marathi 2026")
    root, client, scope = one_item_world(tmp_path, data)
    dest_dir = root / EXAM / KLASS / "paper-1" / "marathi" / "previous-papers"
    (dest_dir / "mine.pdf").write_bytes(data)           # same bytes, different name, no year in its name -> 2026 is a gap
    scope.subjects, scope.years = ["marathi"], [2026]
    res = F.fetch(root, scope, client=client)
    item = res.run.items[0]
    assert item.status == "duplicate" and "mine.pdf" in item.reason
    assert sorted(p.name for p in dest_dir.glob("*.pdf")) == ["mine.pdf"]


def test_filename_conflict_is_kept_staged_until_force(tmp_path):
    data = pdf_bytes(tmp_path, "Class 4 Marathi 2026")
    root, client, scope = one_item_world(tmp_path, data)
    dest = root / EXAM / KLASS / "paper-1" / "marathi" / "previous-papers" / "2026-A-marathi.pdf"
    dest.write_bytes(b"%PDF-1.4 other")
    run = F.Run("r1", scope, "now", gaps=[F.Target("paper-1", "marathi", "previous-papers", 2026, False)],
                items=[F.Item(f"{HOST}/f/q.pdf", "council", "Example Council", "exam_authority",
                              text="Class 4 Marathi question paper 2026 Set A Marathi medium")])
    run_dir = F.run_path(root, "r1")
    run_dir.mkdir(parents=True)
    src = {s.id: s for s in F.load_sources(root, EXAM)}
    tree = F.KnownTree.load(root)
    F._execute(root, run, run_dir, src, client, tree, force=False, ocr=False, ocr_lang="eng")
    assert run.items[0].status == "conflict" and dest.read_bytes() == b"%PDF-1.4 other"
    assert (run_dir / run.items[0].file).is_file()
    F._execute(root, run, run_dir, src, client, tree, force=True, ocr=False, ocr_lang="eng")   # resume with --force
    assert run.items[0].status == "filed" and dest.read_bytes() == data
    assert client.downloads() == [f"{HOST}/f/q.pdf"]                                          # staged file reused


def test_same_content_from_two_urls_is_duplicate(tmp_path):
    root = make_root(tmp_path)
    data = pdf_bytes(tmp_path, "Class 4 Marathi syllabus")
    pages = {f"{HOST}/catalog.html": '<a href="/a.pdf">Class 4 Marathi syllabus</a><a href="/b.pdf">Class 4 Marathi syllabus copy</a>'}
    client = FakeClient(pages, {f"{HOST}/a.pdf": data, f"{HOST}/b.pdf": data})
    res = F.fetch(root, F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["syllabus"]), client=client)
    assert statuses(res) == {"a.pdf": "filed", "b.pdf": "duplicate"}
    assert len(list((root / EXAM / KLASS / "paper-1" / "marathi" / "syllabus").glob("*.pdf"))) == 1


# ---------------------------------------------------------------- 7. answer-key authority
def test_only_exam_authority_files_answer_keys(tmp_path):
    prep = source_cfg(id="board", authority="textbook_board", allowed_domains=["board.example.org"],
                      entry_urls=[{"url": "https://board.example.org/c.html"}])
    root = make_root(tmp_path, [prep])
    client = FakeClient({"https://board.example.org/c.html": '<a href="/k.pdf">Answer key 2026 Set A Class 4 Marathi</a>'},
                        {"https://board.example.org/k.pdf": pdf_bytes(tmp_path, "Answer key")})
    res = F.fetch(root, F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["answer-keys"]), client=client)
    item = res.run.items[0]
    assert item.status == "staged" and item.reason.startswith("unverified_key_authority")
    assert not list((root / EXAM / KLASS).rglob("answer-keys/*.pdf"))


def test_final_release_keeps_legacy_path_and_catalog_version(world):
    from vlp.sources.source_catalog import SourceCatalog

    root, client, scope = world
    scope.kinds = ["answer-keys"]
    client.pages[f"{HOST}/catalog.html"] = CATALOG.replace("Answer key 2026", "Final answer key 2026")
    catalog = SourceCatalog(root.parent / "output/source-catalog.sqlite", root)
    F.fetch(root, scope, client=client, catalog=catalog)
    rows = catalog.query(resource_type="answer-keys", version="final", exam_year=2026)
    assert len(rows) == 1 and rows[0]["relative_path"].endswith("answer-keys/2026-A.pdf")
    assert rows[0]["verification_status"] == "unverified"


def test_official_key_filed_without_json(world):
    root, client, scope = world
    scope.kinds = ["answer-keys"]
    F.fetch(root, scope, client=client)
    keys = root / EXAM / KLASS / "paper-1" / "marathi" / "answer-keys"
    assert sorted(p.name for p in keys.iterdir() if p.name != "README.md") == ["2025-B.pdf", "2026-A.pdf"]


# ---------------------------------------------------------------- provenance
def test_provenance_one_line_per_item(world):
    root, client, scope = world
    res = F.fetch(root, scope, client=client)
    lines = [json.loads(ln) for ln in (root / EXAM / KLASS / "provenance.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(lines) == len(res.run.items)
    rec = next(r for r in lines if r["url"].endswith("q2026a.pdf"))
    assert set(rec) >= {"run_id", "url", "accessed_at", "publisher", "authority", "kind", "sha256", "destination", "decision", "reason"}
    assert rec["decision"] == "filed" and rec["authority"] == "exam_authority" and rec["kind"] == "previous-papers"
    assert rec["destination"].endswith("previous-papers/2026-A-marathi.pdf") and len(rec["sha256"]) == 64
    assert any(r["decision"] == "link_only" and r["reason"] == "non_downloadable_viewer" for r in lines)
    again = F.fetch(root, scope, client=client)       # second run: nothing left to fetch for filed targets
    assert all(i.status != "filed" for i in again.run.items)


# ---------------------------------------------------------------- 8. resume
def test_resume_after_interrupt_skips_finished_items(world):
    root, client, scope = world
    scope.kinds = ["syllabus", "answer-keys"]
    client.explode_on = f"{HOST}/f/key2026a.pdf"
    with pytest.raises(KeyboardInterrupt):
        F.fetch(root, scope, client=client)
    (run_dir,) = (root / "inbox").glob("fetch-*")
    state = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    done = {i["url"].rsplit("/", 1)[-1]: i["status"] for i in state["items"]}
    assert done["syl.pdf"] == "filed" and done["key2026a.pdf"] == "pending"
    client.explode_on = None
    client.calls.clear()
    res = F.fetch(root, scope, client=client, resume=run_dir.name.removeprefix("fetch-"))
    assert f"{HOST}/f/syl.pdf" not in client.downloads()           # finished item is not downloaded again
    assert f"{HOST}/f/key2026a.pdf" in client.downloads()
    assert all(i.status in ("filed", "staged", "link_only", "duplicate") for i in res.run.items)
    assert (root / EXAM / KLASS / "paper-1" / "marathi" / "answer-keys" / "2026-A.pdf").is_file()
    lines = (root / EXAM / KLASS / "provenance.jsonl").read_text(encoding="utf-8").splitlines()
    assert len([ln for ln in lines if "syl.pdf" in ln]) == 1        # not logged twice


def test_resume_bad_run_id(world):
    root, client, scope = world
    with pytest.raises(F.FetchError):
        F.fetch(root, scope, client=client, resume="nope")
    with pytest.raises(F.FetchError):
        F.fetch(root, scope, client=client, resume="../x")


# ---------------------------------------------------------------- 9. index
def test_index_only_affected_subjects_and_regions(world):
    root, client, scope = world
    scope.kinds = ["syllabus"]
    sub = root / EXAM / KLASS / "paper-1" / "marathi"
    (sub / "regions.yaml").write_text(yaml.safe_dump({"syl.pdf": {"page_offset": 1}}), encoding="utf-8")
    res = F.fetch(root, scope, client=client, index=True)
    assert res.indexed == [sub] and not res.index_errors
    index = json.loads((sub / "index.json").read_text(encoding="utf-8"))
    assert [d["path"] for d in index["documents"]] == ["syllabus/syl.pdf"]
    assert index["documents"][0]["pages"][0]["page"] == 0 and index["documents"][0]["pages"][0]["pdf_page"] == 1   # regions.yaml honoured
    assert not (root / EXAM / KLASS / "paper-1" / "maths" / "index.json").exists()


# ---------------------------------------------------------------- config validation
@pytest.mark.parametrize(("over", "msg"), [
    ({"authority": "prep_site"}, "authority"),
    ({"adapter": "ncert"}, "not available"),
    ({"allowed_domains": ["https://x.org/"]}, "bare host"),
    ({"document_types": ["videos"]}, "unknown"),
    ({"entry_urls": [{"url": "https://other.example.net/c.html"}]}, "outside allowed_domains"),
    ({"entry_urls": [{"url": f"{HOST}/c", "kinds": ["books"]}]}, "within document_types"),
    ({"entry_urls": []}, "entry_urls"),
])
def test_config_validation(over, msg):
    with pytest.raises(F.FetchError, match=msg):
        F.parse_sources({"official_sources": [source_cfg(**over)]})


def test_domain_matching_is_strict():
    d = ("example.org",)
    assert F.host_allowed("https://example.org/a", d) and F.host_allowed("https://www.example.org/a", d)
    assert not F.host_allowed("https://notexample.org/a", d) and not F.host_allowed("https://example.org.evil.com/a", d)
    assert not F.host_allowed("ftp://example.org/a", d)


def test_adapter_registry_is_pluggable(tmp_path):
    @F.register_adapter("static_test")
    def static(source, entry, fetcher):
        return F.Discovery(links=[F.Link(f"{HOST}/f/syl.pdf", "Class 4 Marathi syllabus")], pages=1)

    try:
        root = make_root(tmp_path, [source_cfg(adapter="static_test")])
        client = FakeClient({}, {f"{HOST}/f/syl.pdf": pdf_bytes(tmp_path, "x")})
        res = F.fetch(root, F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["syllabus"]), client=client)
        assert statuses(res) == {"syl.pdf": "filed"}
    finally:
        F.ADAPTERS.pop("static_test")


# ---------------------------------------------------------------- real client pieces (no network)
def test_redirect_guard_and_robots_without_network():
    guard = F._Guard(lambda u: u.startswith(HOST))
    req = urllib.request.Request(f"{HOST}/a")
    with pytest.raises(F.TransportError, match="redirect_outside"):
        guard.redirect_request(req, None, 302, "Found", {}, "https://evil.example.com/a")

    class Offline(F.UrllibClient):
        def __init__(self):
            super().__init__(delay=0)
            self.seen: list[str] = []

        def _open(self, url, method, allow, limit):
            self.seen.append(url)
            if url.endswith("/robots.txt"):
                return F.Response(url, 200, "text/plain", b"User-agent: *\nDisallow: /private/\n")
            return F.Response(url, 200, "text/html", b"ok")

    c = Offline()
    assert c.request(f"{HOST}/public/a.html").body == b"ok"
    with pytest.raises(F.TransportError, match="robots"):
        c.request(f"{HOST}/private/a.html")
    assert c.seen.count(f"{HOST}/robots.txt") == 1                  # robots.txt cached per site


# ---------------------------------------------------------------- CLI + console
def test_cli_dry_run_and_errors(project, monkeypatch, capsys, world):
    root, client, _ = world
    proj_sources = project.root / "sources"
    import shutil

    shutil.copytree(root, proj_sources, dirs_exist_ok=True)
    monkeypatch.setattr(F, "default_client", lambda delay=1.0: client)
    rc = main(["--root", str(project.root), "--dry-run", "sources", "fetch", "--exam", EXAM, "--class", KLASS,
               "--medium", "marathi", "--subject", "marathi", "--kind", "syllabus,answer-keys", "--year", "2026"])
    out = capsys.readouterr().out
    assert rc == 0 and "DRY RUN" in out and "would-download" in out and client.downloads() == []
    assert not (proj_sources / "inbox").exists()
    assert main(["--root", str(project.root), "sources", "fetch", "--exam", EXAM]) == 2
    assert main(["--root", str(project.root), "sources", "fetch", "--exam", "nope", "--class", KLASS, "--medium", "marathi"]) == 2
    real = main(["--root", str(project.root), "sources", "fetch", "--exam", EXAM, "--class", KLASS, "--medium", "marathi",
                 "--subject", "marathi", "--kind", "syllabus", "--index"])
    out = capsys.readouterr().out
    assert real == 0 and "filed" in out and (proj_sources / EXAM / KLASS / "paper-1" / "marathi" / "index.json").is_file()


def test_report_is_cp1252_safe(world):
    root, client, scope = world
    res = F.fetch(root, scope, client=client, dry_run=True)
    assert any("अभ्यासक्रम" in i.text for i in res.run.items)
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    F.report(res, root, printer=lambda line: say(line, out))      # would raise UnicodeEncodeError without the safe printer
    out.flush()
    assert b"would-download" in raw.getvalue()


# ---------------------------------------------------------------- .gitignore
@pytest.mark.parametrize(("path", "ignored"), [
    ("sources/msce/exam.yaml", False), ("sources/msce/class-4/class.yaml", False),
    ("sources/msce/class-4/paper-1/paper.yaml", False), ("sources/msce/class-4/paper-1/marathi/regions.yaml", False),
    ("sources/exam.example.yaml", False), ("sources/inbox/README.md", False), ("sources/msce/class-4/paper-1/marathi/syllabus/README.md", False),
    ("sources/msce/class-4/provenance.jsonl", True), ("sources/inbox/fetch-1/run.json", True),
    ("sources/inbox/fetch-1/001-a.pdf", True), ("sources/inbox/fetch-1/exam.yaml", True), ("sources/inbox/loose.pdf", True),
    ("sources/msce/class-4/paper-1/marathi/books/b.pdf", True), ("sources/msce/class-4/paper-1/marathi/index.json", True),
    ("sources/msce/class-4/paper-1/marathi/web-research/x.md", True), ("sources/msce/class-4/paper-1/marathi/notes/a.txt", True),
])
def test_gitignore_rules(path, ignored):
    r = subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO, capture_output=True)
    assert r.returncode in (0, 1)
    assert (r.returncode == 0) is ignored


# ---------------------------------------------------------------- 9. Phase 1 <-> Phase 2: shared board textbooks
def _link_shared_book(root: Path, *, pdf: bool, link: bool = True) -> Path:
    """Create sources/boards/balbharati/class-4/marathi/marathi/ (optionally with a book PDF) and link it from exam.yaml."""
    sdir = root / "boards" / "balbharati" / KLASS / "marathi" / "marathi"
    sdir.mkdir(parents=True)
    if pdf:
        (sdir / "balbharati-marathi-std4.pdf").write_bytes(b"%PDF-1.4 shared")
    (sdir / "index.json").write_text("{}", encoding="utf-8")
    if link:
        path = root / EXAM / "exam.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["book_sources"] = [{"board": "balbharati"}]
        path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return sdir


def test_known_tree_ignores_boards_folder(tmp_path):
    from vlp.sources.ingest import KnownTree

    root = make_root(tmp_path)
    _link_shared_book(root, pdf=True, link=False)
    (root / "boards" / "ncert" / KLASS / "english" / "science").mkdir(parents=True)
    tree = KnownTree.load(root)
    assert "boards" not in tree.exams
    assert not any(exam == "boards" for exam, _, _ in tree.papers_by_subject)
    assert EXAM in tree.exams and "marathi" in tree.subjects


def test_shared_board_book_is_local_hit_and_not_fetched(tmp_path):
    root = make_root(tmp_path)
    _link_shared_book(root, pdf=True)
    client = FakeClient({}, {})
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["books"])
    res = F.fetch(root, scope, client=client)
    books = [t for t in res.targets if t.kind == "books"]
    assert books and all(t.hit for t in books)
    assert "shared boards/balbharati/class-4/marathi/marathi/balbharati-marathi-std4.pdf" in books[0].evidence
    assert not res.run.gaps and client.calls == []


def test_shared_board_folder_without_pdf_or_link_is_still_a_gap(tmp_path):
    root = make_root(tmp_path / "a")
    _link_shared_book(root, pdf=False)  # linked, but only index.json
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["books"])
    assert [t.hit for t in F.build_targets(root, scope, F.load_sources(root, EXAM))] == [False]

    root2 = make_root(tmp_path / "b")
    _link_shared_book(root2, pdf=True, link=False)  # book exists, but exam.yaml has no book_sources:
    assert [t.hit for t in F.build_targets(root2, scope, F.load_sources(root2, EXAM))] == [False]


# ---------------------------------------------------------------- 10. R-10.2E discovery, sets, catalog & retries
def _make_set_root(tmp_path: Path, sets: tuple[str, ...] = ("A", "B")) -> Path:
    root = make_root(tmp_path)
    paper_yaml = root / EXAM / KLASS / "paper-1" / "paper.yaml"
    data = yaml.safe_load(paper_yaml.read_text(encoding="utf-8"))
    data["sets"] = list(sets)
    paper_yaml.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return root


def test_absent_set_b_reported_despite_set_a_and_medium_mismatch_not_masked(tmp_path):
    root = _make_set_root(tmp_path, ("A", "B"))
    papers_dir = root / EXAM / KLASS / "paper-1" / "marathi" / "previous-papers"
    (papers_dir / "2026-A-marathi.pdf").write_bytes(b"%PDF-1.4 set A marathi")
    # An English Set B paper must NOT satisfy a Marathi-medium request.
    (papers_dir / "2026-B-english.pdf").write_bytes(b"%PDF-1.4 set B english")
    pages = {f"{HOST}/catalog.html": '<a href="/f/q2026a.pdf">Class 4 Marathi question paper 2026 Set A Marathi medium</a>'}
    client = FakeClient(pages, {f"{HOST}/f/q2026a.pdf": pdf_bytes(tmp_path, "Class 4 Marathi 2026 Set A")})
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["previous-papers"], years=[2026])
    res = F.fetch(root, scope, client=client)

    by_set = {t.set_id: t for t in res.targets}
    assert by_set["A"].hit is True
    assert by_set["B"].hit is False
    missing = res.missing_targets()
    assert len(missing) == 1 and missing[0].set_id == "B"
    out: list[str] = []
    F.report(res, root, printer=out.append)
    assert any("MISSING" in line and "set B" in line for line in out)


def test_fetch_all_and_set_filter_deduplicate_via_catalog(tmp_path):
    from vlp.sources.source_catalog import SourceCatalog

    root = _make_set_root(tmp_path, ("A", "B"))
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", root)
    data_a = pdf_bytes(tmp_path, "Class 4 Marathi question paper 2026 Set A")
    data_b = pdf_bytes(tmp_path, "Class 4 Marathi question paper 2026 Set B")
    (root / EXAM / KLASS / "paper-1" / "marathi" / "previous-papers" / "2026-A-marathi.pdf").write_bytes(data_a)
    pages = {
        f"{HOST}/catalog.html": (
            '<a href="/f/a.pdf">Class 4 Marathi question paper 2026 Set A Marathi medium</a>'
            '<a href="/f/b.pdf">Class 4 Marathi question paper 2026 Set B Marathi medium</a>'
        )
    }
    client = FakeClient(pages, {f"{HOST}/f/a.pdf": data_a, f"{HOST}/f/b.pdf": data_b})
    # Set-specific fetch targets only Set B and marks Set B out-of-scope for Set A links.
    res_b = F.fetch(
        root,
        F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["previous-papers"], years=[2026], sets=["B"]),
        client=client,
        catalog=catalog,
    )
    assert statuses(res_b) == {"b.pdf": "filed"}
    assert any("other set (A)" in o["reason"] for o in res_b.run.out_of_scope)
    # Fetch All checks local targets again but keeps SHA-256 deduplication intact.
    res_all = F.fetch(
        root,
        F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["previous-papers"], years=[2026], fetch_all=True),
        client=client,
        catalog=catalog,
    )
    assert statuses(res_all)["b.pdf"] == "duplicate"


def test_combined_paper_and_cross_channel_duplicate_with_catalog(tmp_path):
    from vlp.sources.source_catalog import ProvenanceInput, ScopeSpec, SourceCatalog

    root = make_root(tmp_path)
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", root)
    combo_bytes = pdf_bytes(tmp_path, "Class 4 Marathi and Maths 2025 Set A")
    syl_bytes = pdf_bytes(tmp_path, "Class 4 Marathi syllabus")

    # Pre-register syl.pdf as if uploaded from dashboard earlier.
    existing_syl = root / EXAM / KLASS / "paper-1" / "marathi" / "syllabus" / "dash_syl.pdf"
    existing_syl.write_bytes(syl_bytes)
    dash_res = catalog.register_existing(
        f"{EXAM}/{KLASS}/paper-1/marathi/syllabus/dash_syl.pdf",
        original_filename="dash_syl.pdf",
        primary_scope=ScopeSpec(
            scope="subject", resource_type="syllabus", exam=EXAM, level=KLASS, paper="paper-1", subject="marathi",
        ),
        provenance=ProvenanceInput(ingestion_method="dashboard_upload", source_authority="user_upload", channel_ref="dash-1"),
    )

    pages = {
        f"{HOST}/catalog.html": (
            '<a href="/f/combo.pdf">Class 4 question paper 2025 Set A Marathi and Maths</a>'
            '<a href="/f/syl.pdf">Class 4 Marathi syllabus</a>'
        )
    }
    client = FakeClient(pages, {f"{HOST}/f/combo.pdf": combo_bytes, f"{HOST}/f/syl.pdf": syl_bytes})
    # No single-subject restriction + fetch_all -> combined paper routes once at paper scope and syl.pdf deduplicates.
    res = F.fetch(
        root,
        F.Scope(EXAM, KLASS, "marathi", kinds=["previous-papers", "syllabus"], years=[2025], fetch_all=True),
        client=client,
        catalog=catalog,
    )
    assert statuses(res) == {"combo.pdf": "filed", "syl.pdf": "duplicate"}
    combo_item = next(i for i in res.run.items if i.url.endswith("combo.pdf"))
    assert combo_item.destination.startswith(f"{EXAM}/{KLASS}/paper-1/previous-papers/")
    combo_rec = catalog.get(combo_item.source_id)
    assert combo_rec is not None and combo_rec["subjects"] == ["marathi", "maths"]
    assert not res.index_errors and combo_rec["indexing_status"] == "indexed"
    assert (root / EXAM / KLASS / "paper-1" / "index.json").is_file()

    # Dashboard + Fetch provenance events both live on the same source_id with one physical file.
    syl_rec = catalog.get(dash_res.source_id)
    assert syl_rec is not None and syl_rec["indexing_status"] == "indexed"
    assert {ev["ingestion_method"] for ev in syl_rec["provenance"]} == {"dashboard_upload", "fetch"}


def test_supplementary_authority_and_provisional_revised_keys(tmp_path):
    from vlp.sources.source_catalog import SourceCatalog

    sup = source_cfg(
        id="sup",
        authority="supplementary_approved",
        allowed_domains=["sup.example.org"],
        document_types=["answer-keys", "practice-papers", "practice-answers", "marking-schemes", "model-solutions"],
        entry_urls=[{"url": "https://sup.example.org/c.html"}],
    )
    official = source_cfg(
        id="official",
        authority="exam_authority",
        allowed_domains=[HOST.removeprefix("https://")],
        document_types=["answer-keys", "marking-schemes"],
        entry_urls=[{"url": f"{HOST}/keys.html"}],
    )
    root = make_root(tmp_path, [sup, official])
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", root)
    pages = {
        "https://sup.example.org/c.html": (
            '<a href="/pa.pdf">Class 4 Marathi practice answers 2026</a>'
            '<a href="/badkey.pdf">Answer key 2026 Set A Class 4 Marathi</a>'
        ),
        f"{HOST}/keys.html": (
            '<a href="/prov.pdf">Answer key 2026 Set A Provisional Class 4 Marathi</a>'
            '<a href="/rev.pdf">Answer key 2026 Set A Revised Class 4 Marathi</a>'
        ),
    }
    pdfs = {
        "https://sup.example.org/pa.pdf": pdf_bytes(tmp_path, "Practice answers Marathi 2026"),
        "https://sup.example.org/badkey.pdf": pdf_bytes(tmp_path, "Unofficial key"),
        f"{HOST}/prov.pdf": pdf_bytes(tmp_path, "Provisional key 2026 Set A"),
        f"{HOST}/rev.pdf": pdf_bytes(tmp_path, "Revised key 2026 Set A"),
    }
    res = F.fetch(
        root,
        F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["answer-keys", "practice-answers"], years=[2026]),
        client=FakeClient(pages, pdfs),
        catalog=catalog,
    )
    st = statuses(res)
    assert st["pa.pdf"] == "filed"
    assert st["badkey.pdf"] == "staged"
    assert st["prov.pdf"] == "filed" and st["rev.pdf"] == "filed"
    prov_item = next(i for i in res.run.items if i.url.endswith("prov.pdf"))
    rev_item = next(i for i in res.run.items if i.url.endswith("rev.pdf"))
    assert "version-provisional" in prov_item.destination and "version-revised" in rev_item.destination
    assert catalog.get(prov_item.source_id)["verification_status"] == "unverified"


def test_rate_limit_retries_timeout_and_resume_reconciliation(tmp_path):
    from vlp.sources.source_catalog import SourceCatalog

    slept: list[float] = []
    now = [0.0]

    def fake_sleep(sec: float) -> None:
        slept.append(sec)
        now[0] += sec

    class FlakyClient(F.UrllibClient):
        def __init__(self):
            super().__init__(
                delay=0.5, respect_robots=False, max_retries=2, max_retry_delay=3.0,
                sleep=fake_sleep, monotonic=lambda: now[0],
            )
            self.attempts: dict[str, int] = {}

        def _open(self, url, method, allow, limit):
            self.attempts[url] = self.attempts.get(url, 0) + 1
            n = self.attempts[url]
            if url.endswith("flaky.pdf") and n == 1:
                return F.Response(url, 429, "", b"", retry_after=2.0)
            if url.endswith("flaky.pdf") and n == 2:
                raise F.TransportError("timeout")
            if url.endswith("always429.pdf"):
                return F.Response(url, 429, "", b"", retry_after=1.0)
            return F.Response(url, 200, "application/pdf", b"%PDF-1.4 ok")

    c = FlakyClient()
    src = F.parse_sources({"official_sources": [source_cfg()]})[0]
    fetcher = F.Fetcher(c, src)
    resp = fetcher.get(f"{HOST}/flaky.pdf")
    assert resp.status == 200 and c.attempts[f"{HOST}/flaky.pdf"] == 3
    assert 2.0 in slept  # honoured Retry-After=2.0
    with pytest.raises(F.TransportError, match="rate_limited_429"):
        fetcher.get(f"{HOST}/always429.pdf")

    # Resume after simulated timeout reconciles SourceCatalog before continuing.
    root = make_root(tmp_path)
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", root)
    pages = {f"{HOST}/catalog.html": '<a href="/f/syl.pdf">Class 4 Marathi syllabus</a><a href="/f/p.pdf">Class 4 Marathi question paper 2026 Set A Marathi medium</a>'}
    pdfs = {
        f"{HOST}/f/syl.pdf": pdf_bytes(tmp_path, "Class 4 Marathi syllabus"),
        f"{HOST}/f/p.pdf": pdf_bytes(tmp_path, "Class 4 Marathi 2026 Set A"),
    }

    class TimeoutOnSecond(FakeClient):
        def request(self, url, *, method="GET", allow=None):
            if url.endswith("p.pdf") and not getattr(self, "allow_p", False):
                raise F.TransportError("timeout")
            return super().request(url, method=method, allow=allow)

    tc = TimeoutOnSecond(pages, pdfs)
    scope = F.Scope(EXAM, KLASS, "marathi", subjects=["marathi"], kinds=["syllabus", "previous-papers"])
    res1 = F.fetch(root, scope, client=tc, catalog=catalog)
    assert statuses(res1) == {"syl.pdf": "filed", "p.pdf": "failed"}
    assert next(i for i in res1.run.items if i.url.endswith("p.pdf")).reason == "timeout"
    tc.allow_p = True
    tc.calls.clear()
    res2 = F.fetch(root, scope, client=tc, resume=res1.run.run_id, catalog=catalog, index=True)
    assert f"{HOST}/f/syl.pdf" not in tc.downloads()
    assert statuses(res2) == {"syl.pdf": "filed", "p.pdf": "filed"}
    assert (root / EXAM / KLASS / "paper-1" / "marathi" / "index.json").is_file()


def test_cli_automatic_indexing_and_no_index_flag(project, monkeypatch, capsys, world):
    import shutil

    root, client, _ = world
    proj_sources = project.root / "sources"
    shutil.copytree(root, proj_sources, dirs_exist_ok=True)
    monkeypatch.setattr(F, "default_client", lambda delay=1.0: client)
    rc_no = main([
        "--root", str(project.root), "sources", "fetch", "--exam", EXAM, "--class", KLASS,
        "--medium", "marathi", "--subject", "marathi", "--kind", "syllabus", "--no-index",
    ])
    capsys.readouterr()
    assert rc_no == 0
    assert not (proj_sources / EXAM / KLASS / "paper-1" / "marathi" / "index.json").exists()
    # Removing syllabus triggers automatic indexing without needing --index.
    (proj_sources / EXAM / KLASS / "paper-1" / "marathi" / "syllabus" / "syl.pdf").unlink()
    rc_auto = main([
        "--root", str(project.root), "sources", "fetch", "--exam", EXAM, "--class", KLASS,
        "--medium", "marathi", "--subject", "marathi", "--kind", "syllabus",
    ])
    out = capsys.readouterr().out
    assert rc_auto == 0 and "indexed" in out
    assert (proj_sources / EXAM / KLASS / "paper-1" / "marathi" / "index.json").is_file()
    assert (project.output_dir / "source-catalog.sqlite").is_file()
