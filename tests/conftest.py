from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from vlp.config import Project

REPO = Path(__file__).resolve().parents[1]

CHANNEL = """
youtube:
  handle: "@TestChannel"
  made_for_kids: false
  default_privacy: unlisted
  category_id: "27"
  default_language: mr
  default_audio_language: mr
quota:
  daily_units: 10000
  daily_video_inserts: 100
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    """A throwaway project: example series + lesson + demo sources + a test channel config."""
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    (root / "config" / "channel.yaml").write_text(CHANNEL, encoding="utf-8")
    shutil.copytree(REPO / "content", root / "content")
    shutil.copytree(REPO / "examples", root / "examples")
    series = (root / "content/series/example.yaml").read_text(encoding="utf-8")
    series = series.replace("""    lesson: content/lessons/example/ex01.json
""", """    lesson: content/lessons/example/ex01.json
  - id: ex02
    topic: "Second"
    lesson: content/lessons/example/ex01.json
  - id: ex03
    topic: "Third"
    lesson: content/lessons/example/ex01.json
""")
    (root / "content/series/example.yaml").write_text(series, encoding="utf-8")
    monkeypatch.setenv("VLP_USER_DIR", str(tmp_path / "user"))
    return Project(root)


@pytest.fixture
def lesson_data() -> dict[str, Any]:
    return json.loads((REPO / "content/lessons/example/ex01.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- fake YouTube client
class Req:
    def __init__(self, fn: Any):
        self.fn = fn

    def execute(self, num_retries: int = 0) -> Any:
        return self.fn()


class InsertReq:
    def __init__(self, yt: FakeYouTube, body: dict[str, Any]):
        self.yt, self.body, self.http, self.resumable_uri = yt, body, None, None

    def next_chunk(self, http: Any = None, num_retries: int = 0) -> Any:
        self.yt.insert_calls += 1
        if self.yt.fail_insert:
            exc = self.yt.fail_insert
            self.yt.fail_insert = None
            raise exc
        vid = f"VID{len(self.yt.store) + 1}"
        self.yt.store[vid] = self.body
        return None, {"id": vid}


class Res:
    def __init__(self, **methods: Any):
        for k, v in methods.items():
            setattr(self, k, v)


class FakeYouTube:
    def __init__(self) -> None:
        self.store: dict[str, dict[str, Any]] = {}
        self.insert_calls = 0
        self.fail_insert: BaseException | None = None
        self.playlist_items: list[tuple[str, str]] = []
        self.thumbs: list[str] = []
        self.captions_: list[str] = []

    def channels(self) -> Res:
        def lst(part: str, mine: bool = False, forHandle: str | None = None) -> Req:
            item = {"id": "UC_TEST", "contentDetails": {"relatedPlaylists": {"uploads": "UU_TEST"}}}
            return Req(lambda: {"items": [item]})
        return Res(list=lst)

    def playlists(self) -> Res:
        return Res(list=lambda **k: Req(lambda: {"items": [{"id": "PL1", "snippet": {"title": "Example lessons"}}]}),
                   list_next=lambda req, page: None)

    def playlistItems(self) -> Res:
        def lst(part: str, playlistId: str, videoId: str | None = None, maxResults: int = 50) -> Req:
            if playlistId == "UU_TEST":
                return Req(lambda: {"items": [{"contentDetails": {"videoId": v}} for v in self.store]})
            return Req(lambda: {"items": [{"id": "x"} for p, v in self.playlist_items if p == playlistId and v == videoId]})

        def ins(part: str, body: dict[str, Any]) -> Req:
            s = body["snippet"]
            return Req(lambda: self.playlist_items.append((s["playlistId"], s["resourceId"]["videoId"])) or {})
        return Res(list=lst, insert=ins)

    def videos(self) -> Res:
        def lst(part: str, id: str) -> Req:
            return Req(lambda: {"items": [{"id": v, "snippet": self.store[v]["snippet"]} for v in id.split(",")]})
        return Res(list=lst, insert=lambda part, body, media_body: InsertReq(self, body))

    def thumbnails(self) -> Res:
        return Res(set=lambda videoId, media_body: Req(lambda: self.thumbs.append(videoId) or {}))

    def captions(self) -> Res:
        return Res(insert=lambda part, body, media_body: Req(lambda: self.captions_.append(body["snippet"]["videoId"]) or {}))


@pytest.fixture
def fake_yt() -> FakeYouTube:
    return FakeYouTube()


def fake_media(path: str, mimetype: str, resumable: bool) -> str:
    return path


@pytest.fixture
def visual(project):
    from types import SimpleNamespace

    from vlp.cli import main
    from vlp.figures import figures

    pdf = pytest.importorskip("pymupdf")
    series = project.series("example")
    root = series.sources_root
    lesson = series.lesson_path("ex01")
    source = root / "demo.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((20, 40), "Synthetic passage")
        doc.save(source)
    d = dict(
        id="part", slide="read", source="demo.pdf", page=1, name="piece.png", role="poem", purpose="reading", bbox=[0, 0, 144, 72]
    )

    def save(*items):
        figures.save(lesson.with_suffix(".figures.json"), root, list(items))

    save(d)

    def run(action, *args, dry=False):
        command = ["crop"] if action == "crop" else ["figures", action]
        return main(
            [
                "--root",
                str(project.root),
                *(["--dry-run"] if dry else []),
                "sources",
                *command,
                "--series",
                "example",
                "ex01",
                *args,
            ]
        )

    return SimpleNamespace(
        run=run,
        save=save,
        d=d,
        series=series,
        lesson=lesson,
        root=root,
        source=source,
        png=figures.asset(lesson, d["name"]),
        out=series.episode_dir("ex01"),
    )


@pytest.fixture
def unprepared_marathi_project(tmp_path: Path) -> Project:
    """A syllabus series with no local teacher corrections, templates or prepared drafts."""
    (tmp_path / "config").mkdir()
    series = tmp_path / "content/series"
    series.mkdir(parents=True)
    shutil.copy(REPO / "content/series/class4-scholarship-marathi.yaml", series)
    for config in (REPO / "sources/msce-scholarship").rglob("*.yaml"):
        if config.name in {"exam.yaml", "class.yaml", "paper.yaml"}:
            target = tmp_path / config.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(config, target)
    return Project(tmp_path)
