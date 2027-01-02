"""Project-local identities, revocable sessions and transactional production limits."""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from vlp.config import Project

HASHER = PasswordHasher()
ROLES = ("admin", "creator", "reviewer", "publisher", "viewer")
# Team seats, viewer seats, monthly videos, daily videos, maximum batch.
PLANS = {
    "free": (1, 0, 3, 1, 1),
    "individual": (1, 5, 30, 5, 5),
    "professional": (5, 25, 150, 20, 25),
    "institute": (25, 250, 750, 100, 100),
    "founder": (0, 0, 0, 0, 100),
}
SCHEMA = """
CREATE TABLE settings(plan TEXT NOT NULL, team INTEGER, viewers INTEGER, monthly INTEGER, daily INTEGER, batch INTEGER);
CREATE TABLE users(email TEXT PRIMARY KEY, role TEXT, scope TEXT, monthly INTEGER,
 daily INTEGER, password TEXT, secret TEXT, last_step INTEGER DEFAULT -1,
 invite TEXT UNIQUE, expires INTEGER, active INTEGER DEFAULT 1, failures INTEGER DEFAULT 0,
 locked INTEGER DEFAULT 0);
CREATE TABLE sessions(token TEXT PRIMARY KEY, email TEXT REFERENCES users, expires INTEGER);
CREATE TABLE audit(at INTEGER DEFAULT(unixepoch()), actor TEXT, event TEXT, detail TEXT);
CREATE TABLE jobs(id TEXT PRIMARY KEY, actor TEXT, series TEXT, episode TEXT,
 created INTEGER DEFAULT(unixepoch()), status TEXT, run TEXT, credits INTEGER DEFAULT 1);
CREATE UNIQUE INDEX pending ON jobs(series,episode) WHERE status='reserved';
"""


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def require(condition: object, message: str = "Access denied") -> None:
    if not condition:
        raise ValueError(message)


def event(db: sqlite3.Connection, actor: str, action: str, detail: str = "") -> None:
    db.execute("INSERT INTO audit(actor,event,detail) VALUES(?,?,?)", (actor, action, detail))


def validate_scope(scope: str) -> None:
    for grant in scope.split(","):
        parts = grant.split("/")
        require(
            len(parts) in (1, 5) and all(part == "*" or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", part) for part in parts),
            "Invalid series or curriculum scope",
        )
    require("*" not in scope.split(",") or scope == "*", "Invalid series or curriculum scope")


def allowed(user: sqlite3.Row, series: str, project: Project) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", series):
        return False
    grants = user["scope"].split(",")
    if user["scope"] == "*" or series in grants:
        return True
    if "/" not in user["scope"]:
        return False
    try:
        config = project.series(series)
    except (ValueError, OSError):
        return False
    sources = config.data.get("sources")
    if not isinstance(sources, dict):
        return False
    values = [sources.get(field) for field in ("exam", "class", "paper", "subject")] + [config.data.get("language")]
    return any(
        all(pattern == "*" or pattern == value for pattern, value in zip(grant.split("/"), values, strict=True))
        for grant in grants
        if grant.count("/") == 4
    )


class Access:
    def __init__(self, root: Path):
        self.project = Project(root.resolve())
        self.path = root.resolve() / ".vlp-access.sqlite"
        self.marker = self.path.with_suffix(".enabled")

    def enabled(self) -> bool:
        return self.marker.exists() or self.path.exists()

    def recover(self, email: str) -> tuple[str, str]:
        email = email.strip().lower()
        code, secret = secrets.token_urlsafe(32), pyotp.random_base32()
        with self.transaction() as db:
            require(db.execute("SELECT 1 FROM users WHERE email=? AND active=1", (email,)).fetchone(), "Active account required")
            db.execute(
                """UPDATE users SET password=NULL,secret=?,invite=?,expires=unixepoch()+86400,
                          last_step=-1,failures=0,locked=0 WHERE email=?""",
                (secret, digest(code), email),
            )
            db.execute("DELETE FROM sessions WHERE email=?", (email,))
            event(db, "local", "recovery", email)
        return code, secret

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def limits(plan: str, custom: list[int] | None) -> tuple[int, ...]:
        if plan == "enterprise" and custom is not None:
            require(
                len(custom) == 5
                and all(0 <= x <= 1000000 for x in custom)
                and min(custom[0], custom[2], custom[3], custom[4]) >= 1
                and custom[4] <= 100,
                "Use positive enterprise limits, up to 100 lessons per batch. Viewer seats may be zero.",
            )
            return tuple(custom)
        require(plan in PLANS and custom is None, "Choose a standard plan or specify five enterprise limits")
        return PLANS[plan]

    def set_plan(self, email: str, plan: str, custom: list[int] | None = None) -> None:
        limits = self.limits(plan, custom)
        with self.transaction() as db:
            require(
                db.execute("SELECT 1 FROM users WHERE role='owner' AND email=?", (email.strip().lower(),)).fetchone(),
                "Specify the workspace owner",
            )
            for viewer in (0, 1):
                used = db.execute("SELECT count(*) FROM users WHERE active=1 AND (role='viewer')=?", (viewer,)).fetchone()[0]
                require(plan == "founder" or used <= limits[viewer], "Suspend excess members before reducing seats")
            db.execute("UPDATE settings SET plan=?,team=?,viewers=?,monthly=?,daily=?,batch=?", (plan, *limits))
            db.execute("DELETE FROM sessions")
            event(db, "local", "plan changed", plan)

    def initialize(self, email: str, plan: str, custom: list[int] | None = None) -> tuple[str, str]:
        require(re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,180}", email.strip().lower()), "Enter a valid email")
        limits = self.limits(plan, custom)
        require(not self.enabled(), "This project is already initialized")
        self.path.touch(mode=0o600, exist_ok=False)
        self.marker.touch(mode=0o600, exist_ok=False)
        with self.transaction() as db:
            db.executescript("BEGIN IMMEDIATE;" + SCHEMA)
            db.execute("INSERT INTO settings VALUES(?,?,?,?,?,?)", (plan, *limits))
            return self.invite(db, None, email, "owner", "*", 0, 0)

    def check_seat(self, db: sqlite3.Connection, role: str) -> None:
        plan, team, viewers = db.execute("SELECT plan,team,viewers FROM settings").fetchone()
        viewer = role == "viewer"
        limit = viewers if viewer else team
        count = db.execute("SELECT count(*) FROM users WHERE active=1 AND (role='viewer')=?", (viewer,)).fetchone()[0]
        require(plan == "founder" or count < limit, "Seat limit reached")

    def invite(
        self, db: sqlite3.Connection, actor: sqlite3.Row | None, email: str, role: str, scope: str, monthly: int, daily: int
    ) -> tuple[str, str]:
        email = email.strip().lower()
        require(re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,180}", email), "Enter a valid email")
        require(0 <= monthly <= 1000000 and 0 <= daily <= 1000000, "Invalid quota")
        validate_scope(scope)
        if actor is None:
            require(role == "owner" and not db.execute("SELECT 1 FROM users").fetchone())
        else:
            require(actor["role"] in ("owner", "admin") and role in ROLES)
            require(actor["role"] == "owner" or role not in ("admin", "publisher"))
            require(actor["scope"] == "*" or set(scope.split(",")) <= set(actor["scope"].split(",")))
            self.check_seat(db, role)
        code, secret = secrets.token_urlsafe(32), pyotp.random_base32()
        db.execute(
            """INSERT INTO users(email,role,scope,monthly,daily,secret,invite,expires)
            VALUES(?,?,?,?,?,?,?,unixepoch()+86400)""",
            (email, role, scope, monthly, daily, secret, digest(code)),
        )
        event(db, actor["email"] if actor else "local", "invite", email)
        return code, secret

    def login(self, email: str, password: str, otp: str, code: str = "") -> str:
        email = email.strip().lower()
        now = int(time.time())
        with self.transaction() as db:
            user = db.execute("SELECT * FROM users WHERE email=? AND active=1", (email,)).fetchone()
            require(user and user["locked"] <= now, "Invalid credentials or locked account")
            step = now // 30
            valid = step > user["last_step"] and pyotp.TOTP(user["secret"]).verify(otp, for_time=now)
            if user["password"]:
                try:
                    valid = valid and HASHER.verify(user["password"], password)
                except VerificationError:
                    valid = False
            else:
                valid = valid and user["expires"] > now and secrets.compare_digest(user["invite"], digest(code))
                if valid:
                    require(15 <= len(password) <= 256, "Choose a password of 15–256 characters")
                    db.execute("UPDATE users SET password=?,invite=NULL WHERE email=?", (HASHER.hash(password), email))
            if valid:
                token = secrets.token_urlsafe(32)
                db.execute("UPDATE users SET last_step=?, failures=0, locked=0 WHERE email=?", (step, email))
                db.execute("DELETE FROM sessions WHERE expires<=unixepoch()")
                db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), email, now + 28800))
                event(db, email, "login")
                return token
            db.execute(
                """UPDATE users SET failures=(failures+1)%5,
                locked=CASE WHEN failures>=4 THEN unixepoch()+900 ELSE 0 END WHERE email=?""",
                (email,),
            )
            event(db, email, "failed login")
        raise ValueError("Invalid credentials or locked account")

    def change_password(self, db: sqlite3.Connection, user: sqlite3.Row, current: str, new: str) -> None:
        require(15 <= len(new) <= 256 and current != new)
        try:
            HASHER.verify(user["password"], current)
        except VerificationError as exc:
            raise ValueError("Invalid credentials or locked account") from exc
        db.execute("UPDATE users SET password=? WHERE email=?", (HASHER.hash(new), user["email"]))
        db.execute("DELETE FROM sessions WHERE email=?", (user["email"],))
        event(db, user["email"], "password changed")

    def identity(self, db: sqlite3.Connection, token: str) -> sqlite3.Row | None:
        return db.execute(
            """SELECT users.* FROM sessions JOIN users USING(email)
            WHERE token=? AND sessions.expires>unixepoch() AND active=1""",
            (digest(token),),
        ).fetchone()

    def can_continue(self, run: str) -> bool:
        """Local operator runs have no account rows. Check delegated runs before each episode."""
        with self.transaction() as db:
            rows = db.execute(
                """SELECT users.*,jobs.series FROM jobs JOIN users ON users.email=jobs.actor
                 WHERE jobs.run=? AND jobs.status='reserved'""",
                (run,),
            ).fetchall()
            for user in rows:
                if not (
                    user["active"]
                    and user["role"] in ("owner", "admin", "creator")
                    and allowed(user, user["series"], self.project)
                ):
                    event(db, user["email"], "paused after access change", run)
                    return False
        return True

    def reserve(self, db: sqlite3.Connection, user: sqlite3.Row, key: str, episodes: list[str], request: str) -> None:
        require(user["role"] in ("admin", "creator", "owner") and allowed(user, key, self.project))
        monthly, daily, batch = db.execute("SELECT monthly,daily,batch FROM settings").fetchone()
        require(0 < len(episodes) <= batch and len(set(episodes)) == len(episodes), "Invalid batch size or duplicate lesson")
        for actor, month, day in [(None, monthly, daily), (user["email"], user["monthly"], user["daily"])]:
            for period, limit in [("start of day", day), ("start of month", month)]:
                used = db.execute(
                    """SELECT coalesce(sum(credits),0) FROM jobs WHERE status IN ('reserved','completed')
                    AND (actor=? OR ? IS NULL) AND created>=unixepoch('now',?)""",
                    (actor, actor, period),
                ).fetchone()[0]
                require(not limit or used + len(episodes) <= limit, "Daily or monthly video limit reached")
        for episode in episodes:
            db.execute(
                """INSERT INTO jobs(id,actor,series,episode,status) VALUES(?,?,?,?,'reserved')""",
                (digest(user["email"] + ":" + request + ":" + episode), user["email"], key, episode),
            )
        event(db, user["email"], "reserved", key + ":" + ",".join(episodes))
