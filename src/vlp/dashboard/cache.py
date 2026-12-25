"""Lightweight thread-safe in-process TTL cache for read-only Dashboard views.

Eliminates repeated full `sources/` PDF/syllabus scans on every GET request while
guaranteeing instant invalidation on any mutation or explicit `?refresh=1`.
Zero external dependencies.
"""

from __future__ import annotations

import copy
import threading
import time
from collections.abc import Callable
from typing import Any

DEFAULT_TTL_S = 60.0

_lock = threading.RLock()
_entries: dict[str, tuple[float, Any]] = {}


def get_cached(
    key: str,
    loader: Callable[[], dict[str, Any]],
    *,
    ttl: float = DEFAULT_TTL_S,
    force: bool = False,
) -> dict[str, Any]:
    """Return a deep copy of a cached dict payload, recomputing on miss, expiry, or force."""
    now = time.monotonic()
    if not force:
        with _lock:
            hit = _entries.get(key)
            if hit is not None and (now - hit[0]) < ttl:
                return copy.deepcopy(hit[1])
    value = loader()
    with _lock:
        _entries[key] = (time.monotonic(), copy.deepcopy(value))
    return value


def invalidate_cache(prefix: str = "") -> int:
    """Drop all cached entries, or only those whose key starts with `prefix`."""
    with _lock:
        if not prefix:
            removed = len(_entries)
            _entries.clear()
            return removed
        to_drop = [k for k in _entries if k.startswith(prefix)]
        for k in to_drop:
            del _entries[k]
        return len(to_drop)
