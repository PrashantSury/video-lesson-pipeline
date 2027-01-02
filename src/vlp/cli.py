"""Command line: vlp doctor | themes | sources | plan | research | script | review | render | qa | signoff |
approve | upload | status | chunks | auth. The same commands work on Windows, macOS and Linux."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vlp import __version__
from vlp.config import ConfigError, Project
from vlp.lessons.lesson import LessonError
from vlp.manifest import StateError
from vlp.util import log, setup_logging, sha256_file

if TYPE_CHECKING:
    from vlp.pipeline import Pipeline


def _confirm_approval_action(pipe: Pipeline, action: str, episode_id: str) -> None:
    interactive = sys.stdin.isatty()
    if not interactive and os.environ.get("VLP_ALLOW_NONINTERACTIVE_APPROVAL") != "1":
        raise StateError(f"{action} requires an interactive terminal. Run it yourself in a terminal.")
    with pipe.store.open() as state:
        episode = state.episode(episode_id)
        pipe.sync(episode)
        status = episode.state
        items = episode.open_review_items()
    video = pipe.ep_dir(episode_id) / "final.mp4"
    digest = sha256_file(video)[:12] if video.is_file() else "(no rendered video)"
    print(f"{action} {episode_id}: state={status}, video SHA-256={digest}, open review items={len(items)}")
    for item in items:
        print(f"  {item['id']}: {item['detail']}")
    if interactive:
        try:
            confirmed = input(f"Type '{episode_id}' to confirm {action}: ").strip()
        except EOFError:
            confirmed = ""
        if confirmed != episode_id:
            raise StateError(f"{action} aborted: confirmation did not match '{episode_id}'")


def _load_env(root: Path) -> None:
    env = root / ".env"
    if not env.is_file():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


TTS_CHOICES = ["edge", "google", "gemini", "grok", "elevenlabs", "silent"]
THEME_HELP = "render with this theme (overrides the episode JSON and series theme; see `vlp themes`)"


def _chunks_parser(sub: Any) -> None:
    ch = sub.add_parser("chunks", help="inspect and edit one slide (chunk) of a rendered episode without redoing the rest")
    cs = ch.add_subparsers(dest="chunks_cmd", required=True)

    def cmd(name: str, help_: str, render_opts: bool = False) -> argparse.ArgumentParser:
        c = cs.add_parser(name, help=help_)
        c.add_argument("--series", required=True, help="series name (content/series/<name>.yaml) or path")
        c.add_argument("episode", help="episode id")
        if render_opts:
            c.add_argument("--tts", choices=TTS_CHOICES, help="override the TTS provider")
            c.add_argument("--theme", metavar="NAME", help=THEME_HELP)
        return c

    cmd("list", "index, id, type, time range, status (cached/dirty/custom) and MP4 path of every chunk", True)
    ex = cmd("export", "write chunk(s) as standalone JSON files to edit")
    ex.add_argument("--chunk", action="append", metavar="ID_OR_INDEX", help="only this chunk (repeatable); default all")
    ex.add_argument("--out", type=Path, help="folder for the JSON files (default: <episode output>/chunks/json)")
    ap = cmd("apply", "validate edited chunk JSON file(s), write them into the lesson, re-render and re-stitch", True)
    ap.add_argument("files", nargs="+", type=Path, help="chunk JSON file(s) from `vlp chunks export`")
    up = cmd("update", "apply one chunk JSON file to the chunk named by id or index", True)
    up.add_argument("chunk", metavar="ID_OR_INDEX")
    up.add_argument("--from-file", required=True, type=Path, dest="files_one", help="the edited chunk (or bare slide) JSON")
    for c in (ap, up):
        c.add_argument("--no-render", action="store_true", help="only write the lesson; render later with `vlp render`")
        c.add_argument("--no-stitch", action="store_true", help="re-render the chunk but do not rebuild final.mp4")
        c.add_argument("--force", action="store_true", help="apply even if the chunk changed since it was exported")
    rp = cmd("replace", "replace a chunk with your own video clip (normalised to the episode's format)", True)
    rp.add_argument("chunk", metavar="ID_OR_INDEX")
    rp.add_argument("clip", type=Path, help="video file (any format ffmpeg reads); its own sound is used")
    rs = cmd("restore", "put the generated slide back in place of a replaced chunk", True)
    rs.add_argument("chunk", metavar="ID_OR_INDEX")
    for c in (rp, rs):
        c.add_argument("--no-stitch", action="store_true", help="do not rebuild final.mp4")


def sources_folders() -> list[str]:
    from vlp.sources.ingest import ALL_KINDS

    return list(ALL_KINDS)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vlp", description=__doc__)
    p.add_argument("--version", action="version", version=f"vlp {__version__}")
    p.add_argument("--root", type=Path, help="project folder (default: search upwards for config/ and content/)")
    p.add_argument("--dry-run", action="store_true", help="show what would happen; write nothing, upload nothing")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    access = sub.add_parser("access", help="enable workspace login on this project")
    access.add_argument("email")
    access.add_argument("--recover", action="store_true", help="reset credentials and revoke sessions")
    access.add_argument("--plan", choices=["founder", "free", "individual", "professional", "institute", "enterprise"])
    access.add_argument("--set-plan", action="store_true", help="apply a new plan to an existing workspace")
    access.add_argument("--limits", nargs=5, type=int, metavar=("TEAM", "VIEWERS", "MONTH", "DAY", "BATCH"))
    sub.add_parser("doctor", help="check Python, FFmpeg, text shaping, fonts, config and OAuth files")
    auto = sub.add_parser("autopilot", help="run a finite batch through QA")
    controls = auto.add_subparsers(dest="action", required=True)
    start = controls.add_parser("run")
    start.add_argument("--series", required=True)
    start.add_argument("--limit", type=int, default=10)
    start.add_argument("--tts", choices=["silent", "edge"], default="silent",
                       help="silent preview by default. edge authorizes sending narration to Edge TTS")
    for action in ("pause", "resume", "status"):
        control = controls.add_parser(action)
        control.add_argument("--run", required=True)
        if action == "resume":
            control.add_argument("--redo", default=None, metavar="EPISODES",
                                 help="comma-separated lessons that need a person to try again; "
                                      "others stay waiting (paused lessons always continue)")
    dashboard = controls.add_parser("dashboard", help="view a batch on this machine")
    dashboard.add_argument("--run", default="", help="open a batch instead of the lesson planner")
    dashboard.add_argument("--port", type=int, default=8765)
    dashboard.add_argument("--timezone", default="Asia/Kolkata", help="time zone for dashboard times (IST by default)")
    dashboard.add_argument("--enable-publish", action="store_true",
                           help="allow private/unlisted uploads of terminal-approved videos from the Planner "
                                "(off by default; approval, signoff and sign-in stay terminal-only)")
    schedule = controls.add_parser("schedule-export", help="export a Windows task without installing it")
    schedule.add_argument("--run", required=True)
    schedule.add_argument("--at", required=True, metavar="HH:MM")
    schedule.add_argument("--out", required=True, type=Path)
    controls.add_parser("scheduled-resume", help="resume interrupted silent work without overriding pause").add_argument(
        "--run", required=True
    )
    monitor = controls.add_parser("telegram", help="opt-in private monitor for one existing batch")
    monitor.add_argument("--run", required=True)
    monitor.add_argument("--interval-minutes",type=int,default=30)
    monitor.add_argument("--test",action="store_true",help="send a single private test message and exit")

    providers = sub.add_parser("providers", help="check configured model adapters without generating content")
    providers.add_argument("action", choices=["status"])
    th = sub.add_parser("themes", help="list the slide themes; --preview renders a contact sheet of all of them")
    th.add_argument("--preview", type=Path, metavar="OUT.png", help="write a labelled grid of every theme to this PNG")
    th.add_argument("--scene", default="hook", choices=["hook", "steps", "flow", "mcq", "practice", "recap", "text"],
                    help="which slide type the preview shows (default: hook)")

    src = sub.add_parser("sources", help="manage the sources/ reference tree")
    ss = src.add_subparsers(dest="sources_cmd", required=True)
    crop = ss.add_parser("crop", help="prepare one textbook PNG without editing the lesson")
    preview = ss.add_parser("page-image", help="preview a PDF page with a point grid")
    preview.add_argument("--grid", type=int, default=50)
    preview.add_argument("--find")
    for command in (preview, crop):
        command.add_argument("--series", required=True)
        command.add_argument("episode")
        command.add_argument("--pdf", required=command is preview)
        command.add_argument("--page", type=int, required=command is preview)
        command.add_argument("--dpi", type=int, default=100 if command is preview else 300)
        command.add_argument("--ocr-lang")
    selection = crop.add_mutually_exclusive_group()
    selection.add_argument("--directive")
    for flag in ("all", "pending-only", "retry-failed"):
        selection.add_argument("--" + flag, dest="batch", action="store_const", const=flag)
    figures = ss.add_parser("figures", help="manage proposed textbook figures")
    actions = figures.add_subparsers(dest="figure_action", required=True)
    listing = actions.add_parser("list", help="show preparation status")
    sheet = actions.add_parser("preview", help="build contact sheet of proposed figures")
    sheet.add_argument("--lines", action="store_true")
    from vlp.figures.verification import RIGHTS

    verify = actions.add_parser("verify", help="human-only crop and rights verification")
    reject = actions.add_parser("reject", help="human-only rejection of a crop")
    for decision in (verify, reject):
        decision.add_argument("--directive", required=True)
        decision.add_argument("--by", required=decision is verify)
    verify.add_argument("--rights-basis", choices=RIGHTS, required=True)
    verify.add_argument("--rights-note", required=True)
    reject.add_argument("--reason", required=True)
    for action in (listing, sheet, verify, reject):
        action.add_argument("--series", required=True)
        action.add_argument("episode")
    crop.add_argument("--name")
    crop.add_argument("--bbox")
    crop.add_argument("--from", dest="anchor_from")
    crop.add_argument("--to")
    crop.add_argument("--occurrence", type=int)
    crop.add_argument("--pad", type=int, default=12)
    crop.add_argument("--no-trim", action="store_true")
    crop.add_argument("--force", action="store_true")
    i = ss.add_parser("init", help="create sources/<exam>/<class>/<paper>/<subject>/... folders")
    i.add_argument("--exam", required=True)
    i.add_argument("--class", dest="klass", required=True)
    i.add_argument("--papers", required=True, help="comma list, e.g. paper-1,paper-2 (or single)")
    i.add_argument("--subjects", required=True, help="comma list, e.g. marathi,maths,english,intelligence")
    i.add_argument("--name", default="", help="human-readable exam name")
    i.add_argument("--medium", default="")
    x = ss.add_parser("index", help="extract text from PDFs into <subject>/index.json")
    x.add_argument("ref", help="exam/class/paper, exam/class/paper/subject, or boards/board/class/medium/subject")
    x.add_argument("--ocr", action="store_true", help="OCR pages with no usable text (needs Tesseract)")
    x.add_argument("--ocr-lang", default="eng", help="Tesseract language(s), e.g. mar or mar+eng")
    from vlp.sources.boards import add_fetch_books_parser

    add_fetch_books_parser(ss)
    links = ss.add_parser("answers", help="list sources, associate documents or review catalog answers")
    links.add_argument("action", choices=("list", "link", "verify", "dispute"))
    links.add_argument("--paper-id")
    links.add_argument("--document-id")
    links.add_argument("--subject")
    links.add_argument("--by")
    links.add_argument("--answers")
    links.add_argument("--dispute", type=int, nargs="+")
    links.add_argument("--replaces", help="expected active document ID for a replacement")
    k = ss.add_parser("key", help="record an official answer key as JSON")
    k.add_argument("ref", help="exam/class/paper/subject")
    k.add_argument("--year", type=int, required=True)
    k.add_argument("--set", dest="set_", required=True)
    k.add_argument("--answers", required=True, help='"1:1 2:3 70:2/4" (a/b = both accepted)')
    k.add_argument("--source", default="", help="name of the official key PDF")
    g = ss.add_parser("ingest", help="file PDFs/notes dropped in sources/inbox/ into the right exam/class/paper/subject/kind")
    g.add_argument("--inbox", type=Path, help="drop folder (default: sources/inbox)")
    for flag, what in (("--exam", "exam"), ("--class", "class"), ("--paper", "paper"), ("--subject", "subject")):
        g.add_argument(flag, dest="ov_" + what.replace("-", "_"), help=f"use this {what} for every file in this run")
    g.add_argument("--kind", dest="ov_kind", choices=list(sources_folders()),
                   help="destination subfolder for every file in this run")
    g.add_argument("--copy", action="store_true", help="copy instead of moving (originals stay in the inbox)")
    g.add_argument("--force", action="store_true", help="replace a different file with the same name at the destination")
    g.add_argument("--no-index", action="store_true", help="do not rebuild index.json for the touched subjects")
    g.add_argument("--ocr", action="store_true", help="OCR scanned pages with no usable text (needs Tesseract)")
    g.add_argument("--ocr-lang", default="eng", help="Tesseract language(s), e.g. mar or mar+eng")

    f = ss.add_parser("fetch", help="find missing material on the OFFICIAL sources in exam.yaml; stage, file and index it")
    f.add_argument("--exam")
    f.add_argument("--class", dest="klass")
    f.add_argument("--medium", help="e.g. marathi, english, hindi")
    f.add_argument("--paper", action="append", help="limit to this paper (repeatable or comma list)")
    f.add_argument("--subject", action="append", help="limit to this subject (repeatable or comma list)")
    f.add_argument("--year", action="append", type=int, help="past-paper/answer-key year (repeatable)")
    f.add_argument("--set", dest="set_", action="append", help="question paper/key set identifier (repeatable or comma list)")
    f.add_argument("--kind", action="append", help="document type(s)")
    f.add_argument("--all", dest="fetch_all", action="store_true",
                   help="discover all matching targets even when local files already exist")
    f.add_argument("--index", dest="index", action="store_true", default=True,
                   help="rebuild index.json for subjects that received files (default)")
    f.add_argument("--no-index", dest="index", action="store_false",
                   help="skip rebuilding index.json after filing")
    f.add_argument("--resume", metavar="RUN_ID", help="continue an interrupted run from sources/inbox/fetch-<RUN_ID>/run.json")
    f.add_argument("--force", action="store_true", help="replace a different file with the same name at the destination")
    f.add_argument("--ocr", action="store_true", help="OCR scanned pages when classifying/indexing (needs Tesseract)")
    f.add_argument("--ocr-lang", default="eng", help="Tesseract language(s), e.g. mar or mar+eng")
    f.add_argument("--delay", type=float, default=1.0, help="seconds between requests to a site (default 1)")

    m = ss.add_parser("migrate", help="inventory and register legacy sources/ in place into SourceCatalog")
    m.add_argument("--catalog", type=Path, help="SQLite catalog path (default: output/source-catalog.sqlite)")
    m.add_argument("--backup-dir", type=Path, help="directory for pre-migration SQLite backups")
    m.add_argument("--json", action="store_true", help="print machine-readable JSON report")
    m.add_argument("--rollback", type=Path, metavar="BACKUP", help="restore catalog from a saved SQLite backup")

    def series_cmd(name: str, help_: str, episodes: bool = True) -> argparse.ArgumentParser:
        c = sub.add_parser(name, help=help_)
        c.add_argument("--series", required=True, help="series name (content/series/<name>.yaml) or path")
        if episodes:
            c.add_argument("episodes", nargs="*", help="episode ids (default: all in the series)")
        return c

    pl = series_cmd("plan", "order the episode queue and register episodes as planned", episodes=False)
    pl.add_argument("--research", action="store_true", help="research topics your sources don't cover")
    pl.add_argument("--offline", action="store_true")
    r = series_cmd("research", "research topics: your sources first, then the web")
    r.add_argument("--offline", action="store_true", help="never search the web")
    r.add_argument("--web", action="store_true", help="search the web even if sources cover the topic")
    r.add_argument("--agent", action="store_true", help="write a request for an AI agent's own web tool instead")
    r.add_argument("--import", dest="import_md", type=Path, help="import an agent-written research note (.md)")
    s = series_cmd("script", "write (or validate) lesson JSON")
    s.add_argument("--provider", choices=["manual", "template", "hybrid", "codex", "ollama", "openai", "gemini"])
    s.add_argument("--offline", action="store_true", help="skip web research only; configured model calls still run")
    s.add_argument("--audience", help="who the video is for and what they know")
    design = s.add_mutually_exclusive_group()
    design.add_argument("--plan-only", action="store_true", help="write a source-based slide plan for review")
    design.add_argument("--use-plan", action="store_true", help="generate lesson JSON from the saved slide plan")
    rv = series_cmd("review", "automated review; lists needs_review items")
    rv.add_argument("--theme", metavar="NAME", help="check text fit with this theme's fonts (see `vlp themes`)")
    rd = series_cmd("render", "TTS, music, slides, video, thumbnail, captions, contact sheet")
    rd.add_argument("--theme", metavar="NAME", help=THEME_HELP)
    rd.add_argument("--force", action="store_true", help="re-render even if inputs are unchanged")
    rd.add_argument("--tts", choices=TTS_CHOICES, help="override the TTS provider")
    rd.add_argument("--chunk", action="append", metavar="ID_OR_INDEX",
                    help="re-render just this chunk (slide id or 1-based index; repeatable); others are reused")
    rd.add_argument("--no-stitch", action="store_true", help="render chunk MP4s only; do not rebuild final.mp4")
    _chunks_parser(sub)
    series_cmd("qa", "quality gate (writes qa.json)")
    so = series_cmd("signoff", "a human signs off needs_review items")
    so.add_argument("--by", required=True, help="your name")
    so.add_argument("--item", action="append", help="item id (repeatable); omit with --all")
    so.add_argument("--all", action="store_true", help="sign off every open item (you checked them all)")
    a = series_cmd("approve", "approve qa_passed episodes for upload (required before upload)")
    a.add_argument("--by", required=True, help="your name")
    u = series_cmd("upload", "upload approved episodes (never anything else)")
    u.add_argument("--limit", type=int, help="upload at most N approved episodes")
    u.add_argument("--privacy", choices=["private", "unlisted", "public"])
    u.add_argument("--allow-public", action="store_true")
    u.add_argument("--abandon", action="store_true", help="forget an unfinished upload after checking YouTube Studio")
    series_cmd("status", "show the state of every episode", episodes=False)
    im = sub.add_parser("import", help="import already-made videos (a folder per episode) without re-rendering")
    im.add_argument("--series", required=True, help="series name (content/series/<name>.yaml) or path")
    im.add_argument("path", type=Path, help="an episode folder, or a parent folder whose subfolders are episodes")
    im.add_argument("--id", dest="ep_id", help="episode id for a single folder (default: the folder name)")
    im.add_argument("--already-uploaded", action="append", metavar="[EP=]VIDEO_ID",
                    help="record a video you uploaded by hand: VIDEO_ID for a single folder, EP=VIDEO_ID (repeatable) "
                         "for many. Accepts a youtu.be URL too. The uploader then skips it.")
    mu = sub.add_parser("mark-uploaded", help="record videos you uploaded by hand so the uploader skips them")
    mu.add_argument("--series", required=True, help="series name (content/series/<name>.yaml) or path")
    mu.add_argument("items", nargs="+", metavar="EP VIDEO_ID | EP=VIDEO_ID",
                    help="e.g. `ep11 dQw4w9WgXcQ` or `ep11=dQw4w9WgXcQ ep12=...`")
    mu.add_argument("--by", default="", help="who uploaded it (optional, for the record)")
    au = sub.add_parser("auth", help="sign in to YouTube (stores the token in your user config folder)")
    au.add_argument("--reset", action="store_true")
    return p


def _safe_console() -> None:
    """Never crash printing Hindi/Marathi text on a legacy (e.g. Windows CP1252) console."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(errors="replace")


def _console_json(obj: object) -> str:
    """JSON for the console; \\u-escaped when the console cannot show a character, so it still parses."""
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    try:
        text.encode(sys.stdout.encoding or "utf-8")
    except (UnicodeEncodeError, LookupError):
        text = json.dumps(obj, ensure_ascii=True, indent=1)
    return text


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    args = build_parser().parse_args(argv)
    if args.cmd == "themes":  # works anywhere: needs no project, writes no log
        return _themes(args)
    project = Project.find(args.root) if args.root is None else Project(args.root.resolve())
    if args.cmd == "access":
        from vlp.access import Access

        if args.dry_run or not sys.stdout.isatty():
            print("Use an interactive terminal without --dry-run.")
            return 2
        try:
            accounts = Access(project.root)
            if args.set_plan:
                if args.recover or not args.plan:
                    raise ValueError("Choose a plan without --recover")
                accounts.set_plan(args.email, args.plan, args.limits)
                print("Plan changed. Team members must sign in again.")
                return 0
            if args.recover:
                if args.plan or args.limits:
                    raise ValueError("Recover credentials separately from plan changes")
                invitation, secret = accounts.recover(args.email)
            else:
                invitation, secret = accounts.initialize(args.email, args.plan or "founder", args.limits)
        except (ValueError, OSError, sqlite3.Error) as exc:
            print(str(exc))
            return 2
        print(f"Open /account on the local Dashboard. Invitation: {invitation}\nAuthenticator key: {secret}")
        return 0
    _load_env(project.root)
    setup_logging(project.output_dir / "vlp.log" if not args.dry_run else None, args.verbose)
    try:
        return dispatch(args, project)
    except (ConfigError, LessonError, StateError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted; state was saved at the last checkpoint", file=sys.stderr)
        return 130
    except Exception as exc:
        log.exception("unexpected error")
        print(f"error: {exc} (full traceback in output/vlp.log)", file=sys.stderr)
        return 1


def _board_subject_dir(root: Path, ref: str) -> Path | None:
    """`boards/<board>/<class>/<medium>/<subject>` (optionally prefixed `sources/`) -> that folder; None if `ref` is
    not under sources/boards/. Anything else under boards/ (too short, '..', missing folder) is a ConfigError."""
    parts = [p for p in ref.replace("\\", "/").split("/") if p not in ("", ".")]
    if parts[:1] == ["sources"] and parts[1:2] == ["boards"]:
        parts = parts[1:]
    if parts[:1] != ["boards"]:
        return None
    if len(parts) != 5 or any(p == ".." or p.startswith(".") for p in parts):
        raise ConfigError(f"shared textbook index needs boards/<board>/<class>/<medium>/<subject> (got {ref!r})")
    folder = root.joinpath(*parts)
    if not folder.is_dir():
        raise ConfigError(f"{folder} does not exist (fetch the books first with `vlp sources fetch-books`)")
    return folder


def dispatch(args: argparse.Namespace, project: Project) -> int:
    from vlp.pipeline import Pipeline, dump

    if args.cmd == "autopilot":
        from vlp.orchestrator.worker import dispatch as autopilot
        return autopilot(project, args)

    if args.cmd == "providers":
        from vlp.script.hybrid import Router

        for provider, state in Router(project.llm()).status().items():
            print(f"{provider}: {state}")
        return 0
    if args.cmd == "doctor":
        from vlp import doctor

        return doctor.run(project)
    if args.cmd == "auth":
        from vlp.delivery.upload import build_client

        build_client(project.channel(), reset=args.reset)
        print("YouTube sign-in OK")
        return 0
    if args.cmd == "sources":
        from vlp.sources import answer_keys, sources

        root = project.root / "sources"
        if args.sources_cmd == "answers":
            from vlp.sources import answer_links

            try:
                return answer_links.run(root, project.output_dir, args)
            except (ValueError, OSError, answer_keys.AnswerKeyError) as exc:
                raise ConfigError(str(exc)) from exc
        if args.sources_cmd == "figures" and args.figure_action in ("verify", "reject"):
            from vlp.figures.verification import decide

            decide(project.series(args.series), args)
            return 0
        if args.sources_cmd == "figures" and args.figure_action == "preview":
            from vlp.figures.figure_preview import preview

            preview(project.series(args.series), args.episode, lines=args.lines, dry_run=args.dry_run)
            return 0
        if args.sources_cmd == "figures" or (args.sources_cmd == "crop" and args.batch):
            from vlp.figures.crop import batch

            return batch(project.series(args.series), args)
        if args.sources_cmd in ("crop", "page-image"):
            from vlp.figures.crop import page_image, prepare

            action = page_image if args.sources_cmd == "page-image" else prepare
            path = action(project.series(args.series), args)
            print("DRY RUN: would prepare" if args.dry_run else "Prepared", path)
            return 0
        if args.sources_cmd == "ingest":
            from vlp.sources import ingest
            from vlp.sources.source_catalog import SourceCatalog

            overrides = {f: getattr(args, "ov_" + f) for f in ingest.FIELDS}
            inbox = args.inbox.resolve() if args.inbox else None
            catalog = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=not args.dry_run)
            try:
                res = ingest.ingest(root, inbox=inbox, overrides=overrides, copy=args.copy, force=args.force,
                                    index=not args.no_index, ocr=args.ocr, ocr_lang=args.ocr_lang,
                                    dry_run=args.dry_run, catalog=catalog)
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
            ingest.report(res, root, dry_run=args.dry_run)
            return 1 if res.index_errors else 0
        if args.sources_cmd == "fetch":
            from vlp.sources import fetch
            from vlp.sources.source_catalog import SourceCatalog

            if not args.resume and not (args.exam and args.klass and args.medium):
                raise ConfigError("sources fetch needs --exam, --class and --medium (or --resume RUN_ID)")
            scope = fetch.Scope(args.exam or "", args.klass or "", (args.medium or "").lower(),
                                [x for v in args.paper or [] for x in _split(v)],
                                [x for v in args.subject or [] for x in _split(v)], args.year or [],
                                [x for v in args.kind or [] for x in _split(v)],
                                [x for v in args.set_ or [] for x in _split(v)],
                                fetch_all=bool(args.fetch_all))
            catalog = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=not args.dry_run)
            res = fetch.fetch(root, scope, client=fetch.default_client(args.delay), dry_run=args.dry_run, force=args.force,
                              index=args.index, ocr=args.ocr, ocr_lang=args.ocr_lang, resume=args.resume, catalog=catalog)
            fetch.report(res, root)
            return 1 if res.failed or res.index_errors else 0
        if args.sources_cmd == "migrate":
            from vlp.sources import source_migration

            catalog_path = args.catalog.resolve() if args.catalog else (project.output_dir / "source-catalog.sqlite")
            if args.rollback:
                source_migration.rollback_migration(catalog_path, args.rollback.resolve())
                print(f"restored {catalog_path} from {args.rollback}")
                return 0
            backup_dir = args.backup_dir.resolve() if args.backup_dir else None
            rep = source_migration.apply_migration(
                root, catalog_path, dry_run=args.dry_run, backup_dir=backup_dir,
            )
            print(source_migration.dump_report_json(rep) if args.json else source_migration.format_report(rep))
            return 1 if rep.conflicts else 0
        if args.sources_cmd == "init":
            made = sources.init_tree(root, args.exam, args.klass, _split(args.papers), _split(args.subjects),
                                     exam_name=args.name, medium=args.medium, dry_run=args.dry_run)
            print(f"{'would create' if args.dry_run else 'created'} {len(made)} file(s) under {root}")
            return 0
        if args.sources_cmd == "fetch-books":
            from vlp.sources.boards import run_cli

            return run_cli(args, root, dry_run=args.dry_run)
        subject = root / args.ref
        if args.sources_cmd == "index":
            from vlp.sources.boards import build_board_index
            from vlp.sources.source_catalog import SourceCatalog
            from vlp.sources.source_destinations import validate_relative_path

            board_dir = _board_subject_dir(root, args.ref)
            owner = board_dir or subject
            try:
                validate_relative_path(root, owner.relative_to(root) / "index.json")
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
            if args.dry_run:
                print(f"DRY RUN: would index PDFs under {owner}")
                return 0
            builder = build_board_index if board_dir else sources.build_index
            index = builder(owner, ocr=args.ocr, ocr_lang=args.ocr_lang)
            catalog = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=False)
            review_pages = 0
            for doc in index["documents"]:
                review_pages += doc.get("review_pages", 0)
                row = catalog.get_by_path(owner.relative_to(root) / doc["path"])
                if row:
                    status = "indexed" if row["sha256"] == doc["sha256"] else "stale"
                    catalog.update_status(row["source_id"], indexing_status=status)
                    if status == "stale":
                        print(f"Changed source {doc['path']}. Reconcile catalog provenance before reuse.")
            label = "shared textbook(s)" if board_dir else "document(s)"
            print(f"indexed {len(index['documents'])} {label} -> {owner / 'index.json'}")
            if review_pages:
                print(f"{review_pages} page(s) need review. For scans, retry with --ocr --ocr-lang mar+eng.")
            return 0
        if args.sources_cmd == "key":
            import re

            if not re.fullmatch(r"[\w-]+(?:/[\w-]+){3}", args.ref) or not re.fullmatch(r"\w+", args.set_):
                raise ConfigError("Expected exam/class/paper/subject and a simple set ID")
            try:
                answers = answer_keys.parse_checked(args.answers)
            except answer_keys.AnswerKeyError as exc:
                raise ConfigError(str(exc)) from exc
            path = subject / "answer-keys" / f"{args.year}-{args.set_}.json"
            if not args.dry_run:
                answer_keys.write_key(path, exam=args.ref.split("/")[0], year=args.year, set_=args.set_,
                                      answers=answers, source=args.source)
            print(f"{len(answers)} answer(s) -> {path}")
            return 0
    series = project.series(args.series)
    pipe = Pipeline(series, dry_run=args.dry_run, tts_provider=getattr(args, "tts", None),
                    theme=getattr(args, "theme", None))
    if args.cmd == "import":
        return _import(args, pipe)
    if args.cmd == "mark-uploaded":
        return _mark_uploaded(args, pipe)
    if args.cmd == "chunks":
        return _chunks(args, pipe)
    eps = getattr(args, "episodes", None) or pipe.episode_ids()
    if args.cmd == "plan":
        from vlp.lessons.plan import plan

        rows = plan(series)
        if not args.dry_run:
            pipe.register([r["id"] for r in rows])
        for r in rows:
            print(f"{r['id']:<10} weight {r['weight']:<5g} paper mentions {r['paper_mentions']:<4} local hits "
                  f"{r['local_hits']:<3} {r['topic']}")
            if args.research and r["local_hits"] == 0:
                print("   -> " + str(pipe.research(r["id"], offline=args.offline)))
        return 0
    if args.cmd == "status":
        for r in pipe.status():
            extra = f" open review items: {r['open_review']}" if r["open_review"] else ""
            vid = f" https://youtu.be/{r['video_id']}" if r["video_id"] else ""
            print(f"{r['id']:<10} {r['state']:<10}{extra}{vid}  {r['topic']}")
        return 0
    if args.cmd == "research":
        from vlp.research.run import import_agent_md

        for e in eps:
            if args.import_md:
                res = import_agent_md(args.import_md, series.episode(e).get("topic", e))
                print(f"{e}: imported {len(res.web)} web finding(s), all needs_review")
                continue
            print(pipe.research(e, offline=args.offline, force_web=args.web, agent=args.agent))
        return 0
    rc = 0
    for e in eps:
        try:
            if args.cmd == "script":
                print(pipe.script(e, args.provider, offline=args.offline, audience=args.audience,
                                  plan_only=args.plan_only, use_plan=args.use_plan))
            elif args.cmd == "review":
                res = pipe.review(e)
                print(f"{e}: {res['state']}; {len(res['errors'])} error(s), {len(res['needs_review'])} review item(s)")
                if res.get("sources_note"):
                    print(res["sources_note"])
                for warning in res.get("warnings", []):
                    print(f"   WARNING {warning}")
                for err in res["errors"]:
                    print(f"   ERROR {err}")
                for item in res["needs_review"]:
                    print(f"   {'signed' if item.get('signed_off') else 'OPEN  '} {item['id']}: {item['detail']}")
                rc = rc or (1 if res["errors"] else 0)
            elif args.cmd == "render":
                result = pipe.render(e, force=args.force, chunk=args.chunk, no_stitch=args.no_stitch)
                print(f"{e}: " + _console_json(result))
            elif args.cmd == "qa":
                res = pipe.qa(e)
                print(f"{e}: QA {'PASS' if res['_pass'] else 'FAIL'}")
                from vlp.figures.figure_quality import describe

                for row in res.get("_warnings", []):
                    if isinstance(row, dict) and "slide" in row and "figure" in row:
                        print("   WARNING", describe(row))
                    elif isinstance(row, dict) and row.get("detail"):
                        print(f"   WARNING {row.get('check', 'qa')}: {row['detail']}")
                    else:
                        print("   WARNING", row)
                for name, v in res.items():
                    if isinstance(v, dict) and "pass" in v and not v["pass"]:
                        print(f"   FAIL {name}: {v['value']}")
                rc = rc or (0 if res["_pass"] else 1)
            elif args.cmd == "signoff":
                if not args.item and not args.all:
                    raise StateError("give --item ID (repeatable) or --all")
                if args.dry_run:
                    print(f"DRY RUN: would sign off {e}")
                else:
                    _confirm_approval_action(pipe, args.cmd, e)
                    print(f"{e}: signed off {pipe.signoff(e, args.by, None if args.all else args.item)}")
            elif args.cmd == "approve":
                if args.dry_run:
                    print(f"DRY RUN: would approve {e}")
                else:
                    _confirm_approval_action(pipe, args.cmd, e)
                    pipe.approve(e, args.by)
                    print(f"{e}: approved by {args.by}")
            elif args.cmd == "upload":
                break
        except (LessonError, StateError) as exc:
            print(f"{e}: {exc}", file=sys.stderr)
            if args.cmd in ("signoff", "approve"):
                return 2
            rc = 2
    if args.cmd == "upload":
        if args.abandon:
            for e in getattr(args, "episodes", []) or []:
                print(f"{e}: abandoned upload state {dump(pipe.abandon_upload(e))}")
            return 0
        done = pipe.upload(getattr(args, "episodes", None) or None, limit=args.limit, privacy=args.privacy,
                           allow_public=args.allow_public)
        print(f"uploaded {len(done)} episode(s)")
    return rc


def _chunks(args: argparse.Namespace, pipe: Any) -> int:
    from vlp.pipeline import dump

    ep, sub = args.episode, args.chunks_cmd
    if sub == "list":
        rows = pipe.chunks_list(ep)
        print(f"{'#':>3}  {'id':<28} {'type':<9} {'start-end':<15} {'dur':>6}  {'status':<7} file")
        for r in rows:
            span = f"{r['start']:.1f}-{r['end']:.1f}s" if r["start"] is not None else "-"
            dur = f"{r['duration']:.1f}s" if r["duration"] is not None else "-"
            print(f"{r['index']:>3}  {r['id']:<28} {r['kind']:<9} {span:<15} {dur:>6}  {r['status']:<7} {r['path']}")
            if r["title"] and r["title"] != r["kind"]:
                print(f"     {r['title'][:90]}")
        info = pipe.chunks_summary(ep)
        print(info)
        return 0
    if sub == "export":
        for path in pipe.chunks_export(ep, args.chunk, args.out):
            print(path)
        return 0
    if sub in ("apply", "update"):
        files = args.files if sub == "apply" else [args.files_one]
        sel = None if sub == "apply" else args.chunk
        res = pipe.chunks_apply(ep, files, select=sel, render=not args.no_render, stitch=not args.no_stitch,
                                force=args.force)
        print(f"{ep}: " + dump(res))
        return 0
    if sub == "replace":
        print(f"{ep}: " + dump(pipe.chunks_replace(ep, args.chunk, args.clip, stitch=not args.no_stitch)))
        return 0
    if sub == "restore":
        print(f"{ep}: " + dump(pipe.chunks_restore(ep, args.chunk, stitch=not args.no_stitch)))
        return 0
    return 1


def _themes(args: argparse.Namespace) -> int:
    from vlp.render.gallery import contact_sheet, table

    for line in table():
        print(line)
    if args.preview:
        if args.dry_run:
            print(f"DRY RUN: would write a {args.scene} contact sheet of every theme to {args.preview}")
            return 0
        try:
            out = contact_sheet(args.preview, args.scene)
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"preview ({args.scene}) -> {out}")
    return 0


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def _import(args: argparse.Namespace, pipe: Any) -> int:
    uploaded: dict[str | None, str] = {}
    for item in args.already_uploaded or []:
        ep, sep, vid = item.partition("=")
        uploaded[ep if sep else None] = vid if sep else ep
    rows = pipe.import_episodes(args.path, ep_id=args.ep_id, already_uploaded=uploaded)
    for r in rows:
        print(f"{r['id']:<28} {r['action']}  ({r['video']})")
        for w in r["warnings"]:
            print(f"   warning: {w}")
        for p in r["limit_problems"]:
            print(f"   PROBLEM: {p}")
    if args.dry_run:
        print(f"DRY RUN: {len(rows)} episode(s) found; nothing was copied or recorded")
    else:
        print(f"{len(rows)} episode(s) processed. Next: vlp qa, vlp signoff, vlp approve, then vlp upload")
    return 0


def _mark_uploaded(args: argparse.Namespace, pipe: Any) -> int:
    items = args.items
    pairs = [i.partition("=")[::2] for i in items] if all("=" in i for i in items) else None
    if pairs is None:
        if len(items) != 2 or "=" in items[0]:
            raise ConfigError("use `mark-uploaded EP VIDEO_ID` or `mark-uploaded EP=VIDEO_ID EP=VIDEO_ID ...`")
        pairs = [(items[0], items[1])]
    for ep, vid in pairs:
        print(pipe.mark_uploaded(ep, vid, args.by))
    return 0
