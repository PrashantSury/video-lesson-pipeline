"""`vlp doctor`: check everything a run needs and print the fix for each failure, per OS."""

from __future__ import annotations

import importlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from vlp.config import DEFAULT_THEME, ConfigError, Project, font_path, user_dir

WIN, MAC = sys.platform.startswith("win"), sys.platform == "darwin"


def fix(win: str, mac: str, linux: str) -> str:
    return win if WIN else mac if MAC else linux


def _say(text: str) -> None:
    """print() that never crashes on a console whose encoding (e.g. Windows cp1252) can't show a character."""
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    print(text.encode(enc, errors="replace").decode(enc, errors="replace"))


def run(project: Project) -> int:
    results: list[tuple[str, bool, str, str]] = []

    def check(name: str, ok: bool, detail: str, how: str = "") -> None:
        results.append((name, ok, detail, how))

    check("python >= 3.11", sys.version_info >= (3, 11), platform.python_version(),
          fix("winget install Python.Python.3.12", "brew install python@3.12", "sudo apt install python3.12-venv"))
    for tool in ("ffmpeg", "ffprobe"):
        path = shutil.which(tool)
        check(tool, bool(path), path or "not on PATH",
              fix("winget install Gyan.FFmpeg  (then open a new terminal)", "brew install ffmpeg", "sudo apt install ffmpeg"))
    from PIL import features

    raqm = bool(features.check("raqm"))
    try:
        import freetype  # noqa: F401
        import uharfbuzz  # noqa: F401
        hb = True
    except ImportError:
        hb = False
    check("text shaping (Devanagari etc.)", raqm or hb,
          f"raqm={'yes' if raqm else 'no'}, harfbuzz={'yes' if hb else 'no'} -> using "
          f"{'raqm' if raqm else 'harfbuzz' if hb else 'NOTHING'}",
          "pip install uharfbuzz freetype-py   (Windows needs no fribidi.dll with this backend)")
    try:
        from vlp.render.text import FontBook, RenderReport

        book = FontBook(project.style(), project.style().get("theme", DEFAULT_THEME), RenderReport())
        w = book.get(60).length("क्षत्रिय")
        check("shaping smoke test", w > 0, f"Devanagari sample width {w:.0f}px with {book.backend}")
    except Exception as exc:  # report, don't crash
        check("shaping smoke test", False, str(exc), "reinstall with `pip install -e .`")
    style = project.style()
    fonts = [*style["fonts"][DEFAULT_THEME].values(), *style["fonts"]["whiteboard"].values(),
             *style["fonts"]["cards"].values(), *style["fonts"]["fallbacks"]]
    missing = [f for f in fonts if not font_path(f).is_file()]
    check("bundled fonts", not missing, "all present" if not missing else f"missing: {missing}", "reinstall the package")
    for mod, extra in (("numpy", ""), ("yaml", ""), ("filelock", ""), ("edge_tts", ""),
                       ("googleapiclient", "[youtube]"), ("pymupdf", "[sources]")):
        try:
            importlib.import_module(mod)
            check(f"module {mod}", True, "ok")
        except ImportError:
            check(f"module {mod}", not extra, "not installed" + (" (optional)" if extra else ""),
                  f"pip install -e .{extra}" if extra else "pip install -e .")
    env = project.root / ".env"
    check(".env", True, "present" if env.is_file() else "absent (only needed for key-based providers)")
    try:
        ch = project.channel()
        check("config/channel.yaml", True, f"made_for_kids={ch['youtube']['made_for_kids']}, "
                                           f"default_privacy={ch['youtube']['default_privacy']}")
        secrets = Path(ch["youtube"].get("oauth_client_file") or user_dir() / "client_secret.json").expanduser()
        check("YouTube OAuth client", secrets.is_file(), str(secrets),
              "Google Cloud Console -> APIs & Services -> Credentials -> OAuth client ID (Desktop app) -> Download JSON")
    except ConfigError as exc:
        check("config/channel.yaml", False, str(exc).splitlines()[0], "copy config/channel.example.yaml and fill it in")
    from vlp.sources.textbook import tesseract_command, tesseract_env

    tess = tesseract_command()
    if not tess:
        check("tesseract (optional OCR)", True, "not installed (only for scanned/legacy-font PDFs)")
    else:
        langs: list[str] = []
        try:
            proc = subprocess.run(
                [tess, "--list-langs"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                env=tesseract_env(),
            )
            langs = [ln.strip() for ln in (proc.stdout or "").splitlines()[1:] if ln.strip()]
        except (OSError, subprocess.SubprocessError):
            langs = []
        lang_str = ", ".join(langs) if langs else "unknown"
        has_mar = "mar" in langs
        detail = f"{tess} (langs: {lang_str})"
        if langs and not has_mar:
            detail += " - missing 'mar' for Marathi OCR"
        check("tesseract (optional OCR)", True, detail)
    width = max(len(r[0]) for r in results)
    bad = 0
    for name, ok, detail, how in results:
        _say(f"{'OK  ' if ok else 'FAIL'} {name.ljust(width)}  {detail}")
        if not ok:
            bad += 1
            if how:
                _say(f"      fix: {how}")
    _say(f"\n{platform.system()} {platform.release()} | project {project.root} | user dir {user_dir()}")
    if os.environ.get("VLP_ROOT"):
        _say("VLP_ROOT is set")
    _say("All required checks passed." if not bad else f"{bad} check(s) failed.")
    return 1 if bad else 0
