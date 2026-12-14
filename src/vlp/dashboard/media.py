"""Read-only media for rendered dashboard episodes."""

import os
import re
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from vlp.config import ConfigError, Project, Series
from vlp.manifest import EpisodeState, StateStore

IDENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")
TYPES = {"final.mp4": "video/mp4", "thumbnail.png": "image/png", "thumbnail.jpg": "image/jpeg", "contact-sheet.png": "image/png"}
PLAYABLE = {"rendered", "qa_passed", "approved", "uploaded"}


def asset_path(series: Series, episode: str, asset: str) -> Path | None:
    if asset not in TYPES or not IDENT.fullmatch(episode) or not IDENT.fullmatch(series.name):
        return None
    path = series.episode_dir(episode) / asset
    try:
        expected = series.project.root.resolve() / "output" / series.name / episode / asset
        if path.resolve(strict=True) == expected and path.is_file() and path.stat().st_size:
            return path
    except (OSError, RuntimeError):
        pass
    return None


def media_info(series: Series, episode: str, state: str) -> tuple[bool, str | None]:
    if state not in PLAYABLE or not asset_path(series, episode, "final.mp4"):
        return False, None
    return True, next((name for name in ("thumbnail.png", "thumbnail.jpg") if asset_path(series, episode, name)), None)


def registered_episode(project: Project, key: str, episode: str, asset: str) -> tuple[Path, EpisodeState] | None:
    if not IDENT.fullmatch(key) or not IDENT.fullmatch(episode) or asset not in TYPES:
        return None
    config = project.root / "content" / "series" / f"{key}.yaml"
    if config.resolve(strict=True) != project.root.resolve() / "content" / "series" / config.name:
        return None
    series = project.series(key)
    path = asset_path(series, episode, asset)
    if path is None:
        return None
    store = StateStore(series.out_dir)
    if store.path.resolve(strict=True) != series.out_dir.resolve() / "state.json":
        return None
    with store.open(read_only=True):
        for ep in store.all():
            if ep.id == episode and ep.state in PLAYABLE:
                return path, ep
    return None


def byte_range(value: str, size: int) -> tuple[int, int]:
    """Return inclusive bounds for a single byte range."""
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", value.strip(), re.I)
    if not match or not any(match.groups()):
        raise ValueError
    first, last = match.groups()
    if not first:
        start = max(0, size - int(last))
        end = size - 1
    else:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    if start > end:
        raise ValueError
    return start, end


def serve_media(handler: BaseHTTPRequestHandler, project: Project, path: str) -> None:
    match = re.fullmatch(r"/api/preview/([^/]+)/([^/]+)/([^/]+)", path)
    try:
        if not match:
            raise ValueError
        key, episode, asset = match.groups()
        entry = registered_episode(project, key, episode, asset)
        if not entry:
            raise ValueError
        stream = entry[0].open("rb")
    except (ConfigError, ValueError, OSError, RuntimeError, KeyError, TypeError):
        handler.send_error(404, "Preview unavailable")
        return
    with stream:
        size = os.fstat(stream.fileno()).st_size
        ranges = handler.headers.get_all("Range") if handler.command == "GET" else None
        start, end = 0, size - 1
        if ranges:
            try:
                start, end = byte_range(",".join(ranges), size)
            except ValueError:
                handler.send_response(416)
                handler.send_header("Content-Range", f"bytes */{size}")
                handler.send_header("Content-Length", "0")
                handler.end_headers()
                return
        handler.send_response(206 if ranges else 200)
        if ranges:
            handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        remaining = end - start + 1
        handler.send_header("Content-Type", TYPES[asset])
        handler.send_header("Accept-Ranges", "bytes")
        handler.send_header("Content-Length", str(remaining))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Cross-Origin-Resource-Policy", "same-origin")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.end_headers()
        if handler.command == "HEAD":
            return
        stream.seek(start)
        while remaining:
            chunk = stream.read(min(remaining, 128 * 1024))
            if not chunk:
                break
            handler.wfile.write(chunk)
            remaining -= len(chunk)
