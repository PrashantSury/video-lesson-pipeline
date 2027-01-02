"""Foreground worker. A project lock spans effects, including long renders."""

import argparse
import sqlite3
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Event, Thread
from uuid import uuid4

from filelock import FileLock, Timeout

from vlp.access import Access
from vlp.config import ConfigError, Project
from vlp.orchestrator.checkpoints import Lease, WorkflowBusy, WorkflowError, WorkflowStore
from vlp.orchestrator.graph import State, build
from vlp.pipeline import Pipeline

# A lease must outlive any brief stall of the heartbeat thread (CPU saturation,
# antivirus scans, a PC pause). It is renewed well before it can expire.
LEASE_TTL = 120.0
HEARTBEAT_INTERVAL = 15.0


@contextmanager
def heartbeat(
    db: WorkflowStore, lease: Lease, *, ttl: float = LEASE_TTL, interval: float = HEARTBEAT_INTERVAL
) -> Iterator[None]:
    stop = Event()

    def renew() -> None:
        while not stop.wait(interval):
            try:
                db.renew(lease, ttl)
            except (WorkflowBusy, sqlite3.OperationalError):
                # Transient lock contention (for example "database is locked"):
                # keep the heartbeat alive and try again on the next tick.
                continue
            except WorkflowError:
                # The lease was genuinely lost (expired or taken over). The
                # foreground stage record or release reports it cleanly, so end
                # this thread without an unhandled-exception traceback.
                return

    thread = Thread(target=renew, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        db.release(lease)


def step(db: WorkflowStore, lease: Lease, pipe: Pipeline, name: str, saver: object) -> None:
    current = State(episode=name, stage="reconcile", digest="", status="queued", reason=None, retry_after=None)
    provider = None

    class Exhausted(Exception):
        pass

    def begin(state: State) -> None:
        nonlocal provider
        current.update(state)
        provider = {"script": "template", "validate": "manual", "render": pipe.tts_provider}.get(state["stage"])
        if db.record(lease, state["stage"], state["digest"], "running", None, provider) is False:
            raise Exhausted

    graph = build(pipe, saver, begin)
    try:
        result = graph.invoke(current.copy(), {"configurable": {"thread_id": lease.thread_id}})
    except Exhausted:
        result = {**current, "status": "needs_input", "reason": "RETRY_LIMIT"}
    except WorkflowError:
        raise
    except Exception:
        # Do not persist exception text, which may include source material.
        result = {**current, "status": "failed", "reason": "UNKNOWN"}
    reason = db.record(
        lease, result["stage"], result["digest"], result["status"], result["reason"], provider, result.get("retry_after")
    )
    if isinstance(reason, str):
        print(name, reason, remedy(reason), flush=True)


def remedy(code: str) -> str:
    if code == "RETRY_LIMIT":
        return "Retry budget exhausted. Check the dependency and correct the affected input before resuming."
    if code in {"KEY_MISSING", "KEY_CONFLICT"}:
        return "Check the official answer key and question reference before resuming."
    if code == "QA_FAILED":
        return "Inspect failed checks in qa.json and correct the affected files before resuming."
    if code == "FIGURE_PENDING":
        return "A human must check the crop and reuse terms."
    if code == "UNKNOWN":
        return "Check the local VLP log before starting another run."
    return "Check the stage input and review report, correct the problem and resume."


def work(db: WorkflowStore, run_id: str, pipe: Pipeline, saver: object, *, access: Access | None = None) -> None:
    owner = "foreground-" + uuid4().hex
    # Bound churn if inputs continually change while running.
    rounds = 0
    while rounds < 24:
        db.wake(run_id)
        jobs = db.jobs(run_id)
        active = [j for j in jobs if j["status"] in ("queued", "running")]
        if not active:
            deadlines = [j["next_utc"] for j in jobs if j["status"] == "retry_wait"]
            if deadlines and not db.run(run_id)["pause_requested"]:
                time.sleep(max(0, min(1, min(deadlines) - db.clock())))
                continue
            return
        rounds += 1
        for job in active:
            if access is not None and not access.can_continue(run_id):
                db.control(run_id, pause=True)
                return
            if db.run(run_id)["pause_requested"]:
                db.control(run_id, pause=True)
                return
            try:
                lease = db.claim(job["thread_id"], owner, ttl=LEASE_TTL)
            except WorkflowError:
                if db.run(run_id)["pause_requested"]:
                    return
                raise
            with heartbeat(db, lease):
                step(db, lease, pipe, job["episode"], saver)
    if any(j["status"] == "queued" for j in db.jobs(run_id)):
        db.control(run_id, pause=True)
        raise WorkflowError("inputs keep changing, inspect before resuming")


def report(db: WorkflowStore, run_id: str) -> None:
    run = db.run(run_id)
    jobs = db.jobs(run_id)
    print(run_id, run["series"], "pause requested" if run["pause_requested"] else "", dict(Counter(j["status"] for j in jobs)))
    for j in jobs:
        print(
            j["episode"],
            j["status"],
            j["stage"],
            j["error_code"] or "-",
            "retries",
            max(0, j["attempt"] - 1),
            "next_utc",
            j["next_utc"] or "-",
            "updated_utc",
            j["updated_utc"] or run["created_utc"],
        )


def redo_list(value: str | None) -> list[str] | None:
    """--redo a,b: only these lessons that need a person are tried again. None: all of them."""
    if value is None:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def dispatch(project: Project, args: argparse.Namespace) -> int:
    if args.dry_run:
        raise ConfigError("use autopilot status to inspect a run")
    if args.action == "dashboard":
        from zoneinfo import ZoneInfoNotFoundError

        from vlp.dashboard.app import serve

        try:
            return serve(project, args.run, args.port, args.timezone,
                         enable_publish=bool(getattr(args, "enable_publish", False)))
        except (OSError, ZoneInfoNotFoundError) as exc:
            raise ConfigError("cannot start dashboard; check port and timezone") from exc
    if args.action == "schedule-export":
        from vlp.dashboard.scheduler import definition

        try:
            xml = definition(project.root, args.run, args.at)
            with args.out.open("xb") as stream:
                stream.write(xml)
        except (OSError, ValueError) as exc:
            raise ConfigError(f"cannot export schedule: {exc}") from exc
        return 0
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run_id: str = getattr(args, "run", "")
    try:
        if args.action=="telegram":
            from vlp.notifications.telegram import monitor

            monitor(project,db,run_id,args.interval_minutes,args.test)
            return 0
        if args.action == "pause":
            db.control(run_id, pause=True)
        elif args.action in ("run", "resume", "scheduled-resume"):
            from langgraph.checkpoint.sqlite import SqliteSaver

            with (
                FileLock(str(db.path) + ".lock", timeout=0),
                SqliteSaver.from_conn_string(str(project.output_dir / "checkpoints.db")) as saver,
            ):
                if args.action == "run":
                    if args.limit < 1:
                        raise ConfigError("limit must be positive")
                    pipe = Pipeline(project.series(args.series), tts_provider=args.tts)
                    series_path = pipe.series.path.resolve().relative_to(project.root.resolve())
                    run_id = db.start(series_path.as_posix(), pipe.episode_ids()[: args.limit], config={"tts": args.tts})
                else:
                    run = db.run(run_id)
                    pipe = Pipeline(project.series(run["series"]), tts_provider=run["tts"] or "silent")
                    if args.action == "scheduled-resume":
                        if run["pause_requested"] or run["tts"] not in (None, "silent"):
                            return 0
                    elif not db.control(run_id, pause=False, remote=getattr(args, "remote", False),
                                        redo=redo_list(getattr(args, "redo", None))):
                        return 0
                print("Run", run_id, flush=True)
                accounts = Access(project.root)
                if accounts.enabled():
                    work(db, run_id, pipe, saver, access=accounts)
                else:
                    work(db, run_id, pipe, saver)
        report(db, run_id)
    except ImportError as exc:
        raise ConfigError("install the orchestration extra") from exc
    except Timeout as exc:
        raise ConfigError("worker busy or lease pending, retry after 30 seconds") from exc
    except (WorkflowError, ValueError) as exc:
        raise ConfigError(str(exc)) from exc
    return 0
