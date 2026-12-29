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
from weakref import WeakValueDictionary

DEFAULT_TTL_S = 60.0

_lock = threading.RLock()
_epoch = 0
_loaders: WeakValueDictionary[str, threading.RLock] = WeakValueDictionary()
_entries: dict[str, tuple[float, Any]] = {}


def get_cached(
    key: str,
    loader: Callable[[], dict[str, Any]],
    *,
    ttl: float = DEFAULT_TTL_S,
    force: bool = False,
) -> dict[str, Any]:
    """Return a deep copy of a cached dict payload, recomputing on miss, expiry, or force."""
    # Serialize misses for the same view without holding the global lock during I/O.
    # Studio loads the prep catalog recursively. Distinct keys need independent locks.
    with _lock:
        loading = _loaders.setdefault(key, threading.RLock())
    with loading:
        with _lock:
            epoch = _epoch
            hit = _entries.get(key)
        if not force and hit is not None and time.monotonic() - hit[0] < ttl:
            return copy.deepcopy(hit[1])
        value = loader()
        snapshot = copy.deepcopy(value)
        with _lock:
            if epoch == _epoch:
                if len(_entries) >= 128 and key not in _entries:
                    del _entries[next(iter(_entries))]
                _entries[key] = (time.monotonic(), snapshot)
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
