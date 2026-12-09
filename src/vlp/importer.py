"""Import already-made videos so they can go through QA, sign-off, approval and upload without re-rendering.

One folder per episode (the folder name is the episode id):

    <ep>/<ep>.mp4          (or final.mp4, or the only .mp4 in the folder)
    <ep>/thumbnail.png     (or .jpg/.jpeg)       optional
    <ep>/title.txt  description.txt  tags.txt    tags are comma separated; optional if metadata.json has them
    <ep>/captions.srt                            optional
    <ep>/metadata.json                           optional: {"title", "description", "tags": [..] or "a, b",
                                                 "needs_review": ["things a person must check", ...]}

When both exist, a text file wins over the same field in metadata.json.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.config import ConfigError
from vlp.util import log, sha256_json

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm")
THUMB_NAMES = ("thumbnail.png", "thumbnail.jpg", "thumbnail.jpeg")
EP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class ImportDataError(ConfigError):
    pass


@dataclass
class Found:
    ep_id: str
    folder: Path
    video: Path
    thumbnail: Path | None
    captions: Path | None
    title: str
    description: str
    tags: list[str]
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def metadata(self) -> dict[str, Any]:
        from vlp.util import utf8_len

        return {"title": self.title, "description": self.description, "tags": self.tags,
                "thumbnail": self.thumbnail.name if self.thumbnail else None,
                "captions": self.captions.name if self.captions else None,
                "chapters": [], "description_bytes": utf8_len(self.description), "imported": True}


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").strip()


def split_tags(value: Any) -> list[str]:
    raw = [str(v) for v in value] if isinstance(value, list) else re.split(r"[,\n]", str(value or ""))
    return [t.strip() for t in raw if t.strip()]


def _pick_video(folder: Path, ep_id: str) -> Path:
    for name in (f"{ep_id}.mp4", "final.mp4"):
        if (folder / name).is_file():
            return folder / name
    videos = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT)
    if len(videos) == 1:
        return videos[0]
    if not videos:
        raise ImportDataError(f"{folder}: no video file (expected {ep_id}.mp4 or final.mp4)")
    raise ImportDataError(f"{folder}: several video files ({', '.join(v.name for v in videos)}); "
                       f"name the one to import {ep_id}.mp4 or final.mp4")


def read_folder(folder: Path, ep_id: str | None = None) -> Found:
    folder = Path(folder)
    ep_id = ep_id or folder.name
    if not EP_ID.match(ep_id):
        raise ImportDataError(f"'{ep_id}' is not a usable episode id (letters, digits, . _ - only); use --id")
    video = _pick_video(folder, ep_id)
    meta: dict[str, Any] = {}
    if (folder / "metadata.json").is_file():
        try:
            meta = json.loads(_text(folder / "metadata.json"))
        except ValueError as exc:
            raise ImportDataError(f"{folder / 'metadata.json'}: invalid JSON ({exc})") from exc
    warnings: list[str] = []

    def field_(name: str, file: str, default: Any = "") -> Any:
        from_file = _text(folder / file) if (folder / file).is_file() else None
        from_json = meta.get(name)
        if from_file is not None and from_json not in (None, "") and from_json != from_file:
            warnings.append(f"{name}: {file} and metadata.json differ; using {file}")
        return from_file if from_file is not None else (from_json if from_json is not None else default)

    title = str(field_("title", "title.txt"))
    description = str(field_("description", "description.txt"))
    tags = split_tags(field_("tags", "tags.txt", []))
    if not title:
        raise ImportDataError(f"{folder}: no title (add title.txt or a \"title\" in metadata.json)")
    thumb = next((folder / n for n in THUMB_NAMES if (folder / n).is_file()), None)
    captions = folder / "captions.srt" if (folder / "captions.srt").is_file() else None
    notes = [str(n) for n in meta.get("needs_review", []) if str(n).strip()]
    return Found(ep_id, folder, video, thumb, captions, title, description, tags, notes, warnings)


def discover(path: Path, ep_id: str | None = None) -> list[Found]:
    """A folder with a video in it is one episode; otherwise every subfolder with a video is one, in sorted order."""
    path = Path(path)
    if path.is_file():
        raise ImportDataError(f"{path} is a file; give the episode folder (or its parent folder)")
    if not path.is_dir():
        raise ImportDataError(f"{path} does not exist")
    if any(p.is_file() and p.suffix.lower() in VIDEO_EXT for p in path.iterdir()):
        return [read_folder(path, ep_id)]
    subs = sorted(p for p in path.iterdir() if p.is_dir())
    found = []
    for sub in subs:
        if any(p.is_file() and p.suffix.lower() in VIDEO_EXT for p in sub.iterdir()):
            found.append(read_folder(sub))
        else:
            log.warning("skipping %s: no video inside", sub)
    if not found:
        raise ImportDataError(f"no episode folders with a video found under {path}")
    if ep_id and len(found) > 1:
        raise ImportDataError("--id only works with a single episode folder")
    ids = [f.ep_id for f in found]
    if len(set(ids)) != len(ids):
        raise ImportDataError("duplicate episode ids: " + ", ".join(sorted({i for i in ids if ids.count(i) > 1})))
    return found


def content_fingerprint(meta: dict[str, Any], thumb_sha: str | None, captions_sha: str | None) -> str:
    """Hash of everything but the video that is published with it: a change needs re-approval."""
    return sha256_json({"title": meta["title"], "description": meta["description"], "tags": meta["tags"],
                        "thumbnail": thumb_sha, "captions": captions_sha})


YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_video_id(value: str) -> str:
    """Accept a bare video id or a youtu.be / youtube.com URL."""
    v = value.strip()
    m = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/embed/)([A-Za-z0-9_-]{11})", v)
    v = m.group(1) if m else v
    if not YOUTUBE_ID.match(v):
        raise ImportDataError(f"'{value}' is not a YouTube video id (11 letters, digits, - or _) or video URL")
    return v
