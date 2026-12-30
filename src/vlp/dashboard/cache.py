"""Lightweight thread-safe in-process TTL cache for read-only Dashboard views.

Eliminates repeated full `sources/` PDF/syllabus scans on every GET request while
guaranteeing instant invalidation on any mutation or explicit `?refresh=1`.
Zero external dependencies.
"""

from __future__ import annotations

import copy
import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

DEFAULT_TTL_S = 60.0

_lock = threading.RLock()
_epoch = 0
_loaders: WeakValueDictionary[str, threading.RLock] = WeakValueDictionary()
_entries: dict[str, tuple[float, Any, object]] = {}


def _revision(root: Path) -> object:
    """Track external changes as well as Dashboard writes. Never follow links."""
    items = []

    def visit(folder: str, output_depth: int = -1) -> None:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    # Board and catalog use series state and episode-level artifacts.
                    # Nested render scratch directories can be huge or inaccessible.
                    if output_depth == 2:
                        continue
                    if output_depth == 0 and not (
                        entry.name == ".cache" or (root / "content/series" / (entry.name + ".yaml")).is_file()
                    ):
                        continue
                    if entry.name not in {".git", "__pycache__"}:
                        nested = output_depth >= 0 and entry.name != ".cache"
                        visit(entry.path, output_depth + 1 if nested else -1)
                elif not entry.name.endswith((".log", "-shm", ".lock")):
                    stat = entry.stat(follow_symlinks=False)
                    items.append((entry.path, stat.st_mtime_ns, stat.st_size))

    try:
        for name in ("config", "content", "sources", "output"):
            folder = root / name
            if folder.is_dir() and not folder.is_symlink():
                visit(str(folder), 0 if name == "output" else -1)
    except OSError:
        return object()  # Incomplete scan cannot establish freshness.
    return hash(tuple(sorted(items)))


def get_cached(
    key: str,
    loader: Callable[[], dict[str, Any]],
    *,
    ttl: float = DEFAULT_TTL_S,
    force: bool = False,
    root: Path | None = None,
) -> dict[str, Any]:
    """Return a deep copy of a cached dict payload, recomputing on miss, expiry, or force."""
    # Serialize misses for the same view without holding the global lock during I/O.
    # Studio loads the prep catalog recursively. Distinct keys need independent locks.
    start = time.perf_counter()
    log = logging.getLogger(__name__)
    with _lock:
        loading = _loaders.setdefault(key, threading.RLock())
    with loading:
        with _lock:
            epoch = _epoch
            hit = _entries.get(key)
        revision = _revision(root) if root else None
        if not force and hit is not None and time.monotonic() - hit[0] < ttl and revision == hit[2]:
            log.debug("%s hit %.1f ms", key.partition(":")[0], (time.perf_counter() - start) * 1000)
            return copy.deepcopy(hit[1])
        value = loader()
        snapshot = copy.deepcopy(value)
        stable = root is None or revision == _revision(root)
        log.debug("%s miss %.1f ms", key.partition(":")[0], (time.perf_counter() - start) * 1000)
        with _lock:
            if stable and epoch == _epoch:
                if len(_entries) >= 128 and key not in _entries:
                    del _entries[next(iter(_entries))]
                _entries[key] = (time.monotonic(), snapshot, revision)
        return value


def invalidate_cache(prefix: str = "") -> int:
    """Drop all cached entries, or only those whose key starts with `prefix`."""
    global _epoch
    with _lock:
        _epoch += 1
        if not prefix:
            removed = len(_entries)
            _entries.clear()
            return removed
        to_drop = [k for k in _entries if k.startswith(prefix)]
        for k in to_drop:
            del _entries[k]
        return len(to_drop)
