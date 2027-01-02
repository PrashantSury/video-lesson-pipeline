"""Small shared helpers: atomic writes, hashing, retries, time and logging."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import tempfile
import time
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")
log = logging.getLogger("vlp")


def now_iso() -> str:
    """Local time with its UTC offset, e.g. 2026-12-09T18:40:00+05:30."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def replace_with_retry(src: Path, dst: Path, attempts: int = 10) -> None:
    """os.replace that retries briefly: on Windows, antivirus or an open editor can lock the target for a moment."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


_replace_with_retry = replace_with_retry  # backwards-compatible private name

WINDOWS_RESERVED = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                              *(f"LPT{i}" for i in range(1, 10))})
MAX_FILENAME_CHARS = 150


def is_windows_reserved(name: str) -> bool:
    """CON, nul.pdf, Com1.tar.gz, 'LPT9 .txt' ... (Windows ignores the extension and trailing spaces/dots)."""
    return name.split(".", 1)[0].rstrip(" .").upper() in WINDOWS_RESERVED


def windows_safe_name(name: str, max_chars: int = MAX_FILENAME_CHARS) -> str:
    """A file/folder name Windows accepts: no reserved device name (prefixed with '_'), no trailing dot/space,
    and at most ``max_chars`` characters (the stem is cut and tagged with a short hash so names stay unique)."""
    name = name.rstrip(" .") or "_"
    if is_windows_reserved(name):
        name = "_" + name
    if len(name) > max_chars:
        stem, dot, ext = name.rpartition(".")
        if not dot or len(ext) > 10:
            stem, ext = name, ""
        tag = "-" + sha256_bytes(name.encode("utf-8"))[:8]
        keep = max(1, max_chars - len(tag) - (len(ext) + 1 if ext else 0))
        name = stem[:keep].rstrip(" .") + tag + (f".{ext}" if ext else "")
    return name


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    if os.name == "nt":
        absolute = os.path.abspath(path)
        if len(absolute) >= 260 and not absolute.startswith(("\\\\?\\", "\\\\.\\")):
            # Keep the complete history digest even on hosts with MAX_PATH enabled.
            path = Path("\\\\?\\UNC\\" + absolute[2:] if absolute.startswith("\\\\") else "\\\\?\\" + absolute)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A hash-named review file may already be near the Windows path limit.
    # mkstemp supplies uniqueness and the same directory keeps replacement atomic.
    fd, tmp = tempfile.mkstemp(prefix=".vlp-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        replace_with_retry(Path(tmp), path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def retry(
    func: Callable[[], T],
    *,
    attempts: int = 4,
    base_delay: float = 1.5,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
    give_up: Callable[[BaseException], bool] | None = None,
    what: str = "operation",
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call func with exponential backoff and jitter. give_up(exc) -> True stops at once."""
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except retry_on as exc:
            if (give_up and give_up(exc)) or attempt == attempts:
                raise
            delay = base_delay * (2 ** (attempt - 1)) * (0.8 + 0.4 * random.random())
            log.warning("%s failed (%s); retry %d/%d in %.1fs", what, exc, attempt, attempts - 1, delay)
            sleep(delay)
    raise AssertionError("unreachable")


def setup_logging(log_file: Path | None = None, verbose: bool = False) -> None:
    root = logging.getLogger("vlp")
    if root.handlers:
        return
    root.setLevel(logging.DEBUG)
    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    root.addHandler(console)
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(log_file, encoding="utf-8")
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(handler)


def utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def chunks(items: Iterable[T], size: int) -> Iterable[list[T]]:
    batch: list[T] = []
    for item in items:
        batch.append(item)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch
