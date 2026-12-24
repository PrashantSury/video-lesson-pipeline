"""Reuse parsed YAML while the file on disk is unchanged.

The Planner reads the same exam, board and profile YAML files hundreds of times per load.
Each caller gets its own deep copy, so changing the returned data never changes the cache.
"""

from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

_MISSING = object()
_LOCK = threading.Lock()
_CACHE: dict[str, tuple[tuple[int, int], Any]] = {}
_MAX_ENTRIES = 512


def load_yaml_cached(path: Path) -> Any:
    """yaml.safe_load of the file's UTF-8 text, cached by path, size and modification time.

    Raises OSError or yaml.YAMLError exactly like the uncached read.
    """
    path = Path(path)
    stat = path.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    key = str(path.resolve())
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None and hit[0] == stamp:
            return copy.deepcopy(hit[1])
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    with _LOCK:
        if len(_CACHE) >= _MAX_ENTRIES:
            _CACHE.clear()
        _CACHE[key] = (stamp, data)
    return copy.deepcopy(data)
