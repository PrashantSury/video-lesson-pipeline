"""Synthetic paper and key fixtures only. Never touch an operator's sources."""

from pathlib import Path

import pytest

from vlp.cli import build_parser
from vlp.sources import answer_keys, answer_links
from vlp.sources.ingest import detect_kind
from vlp.sources.source_catalog import ProvenanceInput, ScopeSpec, SourceCatalog


@pytest.fixture
def catalog(tmp_path):
    root = tmp_path / "sources"
    root.mkdir()
    return SourceCatalog(tmp_path / "output/source-catalog.sqlite", root)


def add(catalog, kind, version=None, authority="exam_authority", **changes):
    fields = dict(
        scope="subject",
        exam="exam",
        level="class-4",
        paper="paper-1",
        subject="maths",
        medium="marathi",
        exam_year=2026,
        set_id="A",
        resource_type=kind,
        version=version,
    )
    fields.update(changes)
    name = f"{kind}-{len(catalog.query())}.pdf"
    (catalog.sources_root / name).write_bytes(b"%PDF-1.4 " + name.encode())
    return catalog.register_existing(
        Path(name),
        original_filename=name,
        primary_scope=ScopeSpec(**fields),
        provenance=ProvenanceInput(
            ingestion_method="fetch" if authority == "exam_authority" else "dashboard_upload", source_authority=authority
        ),
    ).source_id


def command(catalog, paper, doc, action="verify", *extras):
    args = build_parser().parse_args(
        [
            "sources",
            "answers",
            action,
            "--paper-id",
            paper,
            "--document-id",
            doc,
            "--subject",
            "maths",
            "--by",
            "Synthetic",
            *extras,
        ]
    )
    return answer_links.run(catalog.sources_root, catalog.db_path.parent, args)


@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    return lambda doc: monkeypatch.setattr("builtins.input", lambda _: doc)


REF = "exam/class-4/paper-1/maths/2026-A-marathi-exam"


@pytest.mark.parametrize(
    "field,value",
    [
        ("exam", "other"),
        ("level", "class-5"),
        ("paper", "paper-2"),
        ("exam_year", 2025),
        ("medium", "english"),
        ("set_id", "B"),
        ("medium", None),
        ("subject", "other"),
    ],
)
def test_wrong_scope(catalog, field, value):
    paper = add(catalog, "previous-papers")
    doc = add(catalog, "answer-keys", "final", **{field: value})
    with pytest.raises(ValueError):
        command(catalog, paper, doc, "link")
    assert not catalog.relationships_for(paper)


@pytest.mark.parametrize(
    "version,authority",
    [
        ("provisional", "exam_authority"),
        (None, "exam_authority"),
        ("final", "user_upload"),
    ],
)
def test_association_never_verifies(catalog, version, authority):
    paper = add(catalog, "previous-papers")
    doc = add(catalog, "answer-keys", version, authority)
    for _ in range(2):
        command(catalog, paper, doc, "link")
    assert len(catalog.relationships_for(paper)) == 1
    with pytest.raises(ValueError, match="authority"):
        command(catalog, paper, doc, "verify", "--answers", "1:2")
    assert answer_keys.load_key(catalog.sources_root, REF) is None


def test_release_history_and_dispute(catalog, terminal):
    root = catalog.sources_root
    paper = add(catalog, "previous-papers")
    final = add(catalog, "answer-keys", "final")
    revised = add(catalog, "answer-keys", "revised")
    terminal(final)
    for _ in range(2):
        command(catalog, paper, final, "verify", "--answers", "1:2 2:4")
    terminal(revised)
    with pytest.raises(ValueError, match="Conflicting"):
        command(catalog, paper, revised, "verify", "--answers", "1:3 2:4")
    assert answer_keys.load_key(root, REF)["answers"]["1"] == 2
    command(catalog, paper, revised, "verify", "--answers", "1:3 2:4", "--replaces", final)
    assert answer_keys.load_key(root, REF)["answers"]["1"] == 3
    command(catalog, paper, revised, "dispute", "--dispute", "1")
    key = answer_keys.load_key(root, REF)
    assert key["answers"] == {"2": 4}
    assert [h["answers"]["1"] for h in key["history"]] == [2, 3, 3]
    assert any(r["relationship"] == "supersedes" for r in catalog.relationships_for(final))
    slide = {"question_ref": {"key": REF, "q": 1}, "answer": 3}
    assert "disputed" in answer_keys.check_slide(root, slide).detail
    slide["question_ref"]["q"] = 2
    assert answer_keys.check_slide(root, slide).status == "mismatch"
    slide["question_ref"]["q"] = 3
    assert answer_keys.check_slide(root, slide).status == "no_question"
    (root / catalog.get(revised)["relative_path"]).write_bytes(b"changed")
    assert answer_keys.load_key(root, REF) is None


@pytest.mark.parametrize(
    "name,kind",
    [
        ("model drawing", "model-drawings"),
        ("worked solution", "model-solutions"),
        ("marking scheme", "marking-schemes"),
    ],
)
def test_support_only(catalog, name, kind):
    assert detect_kind(name) == kind
    paper = add(catalog, "previous-papers")
    doc = add(catalog, kind, "final")
    command(catalog, paper, doc, "link")
    assert catalog.relationships_for(doc)[0]["relationship"] == "solutions_for"
    with pytest.raises(ValueError):
        command(catalog, paper, doc, "verify", "--answers", "1:2")


def test_combined_key_and_rejection(catalog, terminal):
    paper = add(catalog, "previous-papers", scope="paper")
    doc = add(catalog, "answer-keys", "final", scope="paper", subject=None)
    terminal(doc)
    command(catalog, paper, doc, "verify", "--answers", "1:2")
    assert answer_keys.load_key(catalog.sources_root, REF)["answers"] == {"1": 2}
    catalog.update_status(doc, verification_status="rejected")
    assert answer_keys.load_key(catalog.sources_root, REF) is None


def test_concurrent_confirmation(catalog, monkeypatch, terminal):
    paper = add(catalog, "previous-papers")
    doc = add(catalog, "answer-keys", "final")
    terminal(doc)
    command(catalog, paper, doc, "verify", "--answers", "1:2")

    def concurrent_dispute(_):
        terminal(doc)
        command(catalog, paper, doc, "dispute", "--dispute", "1")
        return doc

    monkeypatch.setattr("builtins.input", concurrent_dispute)
    with pytest.raises(ValueError, match="Another reviewer"):
        command(catalog, paper, doc, "verify", "--answers", "1:3", "--replaces", doc)
    assert answer_keys.load_key(catalog.sources_root, REF)["answers"] == {}


def test_practice_separation(catalog, terminal):
    paper = add(catalog, "practice-papers")
    doc = add(catalog, "practice-answers", "final")
    with pytest.raises(ValueError):
        command(catalog, paper, add(catalog, "answer-keys", "final"), "link")
    terminal(doc)
    command(catalog, paper, doc, "verify", "--answers", "1:2")
    assert answer_keys.load_key(catalog.sources_root, REF) is None
    assert answer_keys.load_key(catalog.sources_root, REF.replace("-exam", "-practice"))["answers"] == {"1": 2}


def test_human_gate_and_version(catalog, monkeypatch):
    paper = add(catalog, "previous-papers", "final")
    doc = add(catalog, "answer-keys", "final")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(ValueError, match="Interactive"):
        command(catalog, paper, doc, "verify", "--answers", "1:2")
    with pytest.raises(ValueError, match="version"):
        command(catalog, paper, add(catalog, "answer-keys", "revised"), "link")
    assert not catalog.relationships_for(paper)


@pytest.mark.parametrize("bad", ["1:2 1:3", "1:0", "1:2 junk", ""])
def test_bad_input(bad):
    with pytest.raises(answer_keys.AnswerKeyError):
        answer_keys.parse_checked(bad)
