import sqlite3
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Thread
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pyotp
import pytest

from vlp.access import Access
from vlp.config import Project
from vlp.dashboard.accounts import manage, settle
from vlp.dashboard.app import create_server

EMAIL = "owner@example.test"
PASSWORD = "a long test passphrase"


def test_protected_dashboard(tmp_path):
    access = Access(tmp_path)
    code, key = access.initialize(EMAIL, "founder")
    with create_server(Project(tmp_path), "", 0, ZoneInfo("UTC")) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:

            def request(path="/", cookie="", data=None, origin=None, method="GET"):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                headers = {
                    "Cookie": cookie,
                    "Origin": origin or f"http://127.0.0.1:{server.server_port}",
                    "Content-Type": "application/x-www-form-urlencoded",
                }
                conn.request("POST" if data else method, path, urlencode(data) if data else None, headers)
                response = conn.getresponse()
                result = response.status, response.read(), response.getheader("Set-Cookie", "").split(";")[0]
                conn.close()
                return result

            assert b"Sign in" in request()[1]
            assert request("/ui/")[0] == 403
            assert request("/api/preview/x/y/final.mp4", method="HEAD")[0] == 403
            assert request("/api/publish/start", data={"action": "x"})[0] == 403
            login = dict(action="login", email=EMAIL, password=PASSWORD, otp=pyotp.TOTP(key).now(), code=code)
            assert request("/account", data=login, origin="https://example.test")[0] == 403
            status, _, cookie = request("/account", data=login)
            assert status == 303
            assert b"Team" in request("/", cookie)[1]
            assert b'id="workspace-account"' in request("/ui/", cookie)[1]
            assert request("/account", data=login)[0] == 403
            assert request("/account", cookie, {"action": "logout"})[0] == 200
            assert request("/ui/", cookie)[0] == 403
        finally:
            server.shutdown()
            thread.join()


def test_enterprise_and_plan_change(tmp_path):
    access = Access(tmp_path)
    with pytest.raises(ValueError):
        access.initialize(EMAIL, "enterprise", [1, 0, 0, 0, 0])
    code, secret = access.initialize(EMAIL, "enterprise", [2, 0, 12, 2, 1])
    token = access.login(EMAIL, PASSWORD, pyotp.TOTP(secret).now(), code)
    with access.transaction() as db:
        owner = access.identity(db, token)
        access.invite(db, owner, "teacher@example.test", "creator", "example", 0, 0)
        with pytest.raises(ValueError):
            access.invite(db, owner, "viewer@example.test", "viewer", "*", 0, 0)
        with pytest.raises(ValueError):
            access.reserve(db, owner, "example", ["ex01", "ex02"], "batch")
    with pytest.raises(ValueError):
        access.set_plan(EMAIL, "free")
    access.set_plan(EMAIL, "professional")
    with access.transaction() as db:
        assert access.identity(db, token) is None
        assert db.execute("SELECT monthly FROM settings").fetchone()[0] == 150


def test_curriculum_grants(project):
    from vlp.access import allowed

    access = Access(project.root)
    access.initialize(EMAIL, "professional")
    with access.transaction() as db:
        owner = db.execute("SELECT * FROM users").fetchone()
        access.invite(db, owner, "t@example.test", "creator", "demo-exam/class-5/*/reasoning/mr", 1, 1)
        teacher = db.execute("SELECT * FROM users WHERE role='creator'").fetchone()
        source = project.series_path("example").read_text(encoding="utf8")
        new = project.root / "content" / "series" / "new.yaml"
        new.write_text(source.replace("name: example", "name: new"), encoding="utf8")
        assert allowed(teacher, "new", project)
        new.write_text(source.replace("subject: reasoning", "subject: maths"), encoding="utf8")
        assert not allowed(teacher, "new", project)
        assert not allowed(teacher, "../example", project)


def test_creator_http_scope(project):
    access = Access(project.root)
    access.initialize(EMAIL, "professional")
    email = "teacher@example.test"
    with access.transaction() as db:
        owner = db.execute("SELECT * FROM users").fetchone()
        code, key = access.invite(db, owner, email, "creator", "example", 5, 1)
    token = access.login(email, PASSWORD, pyotp.TOTP(key).now(), code)
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:

            def request(path, **data):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=20)
                headers = {
                    "Cookie": f"vlp_session_{server.server_port}={token}",
                    "Origin": f"http://127.0.0.1:{server.server_port}",
                    "Content-Type": "application/x-www-form-urlencoded",
                }
                conn.request("POST" if data else "GET", path, urlencode(data) if data else None, headers)
                response = conn.getresponse()
                result = response.status, response.read()
                conn.close()
                return result

            status, html = request("/account")
            assert status == 200 and b"Generate lessons" in html and b"Team</h2>" not in html
            assert request("/ui/")[0] == 403
            assert request("/api/preview/other/ex01/final.mp4")[0] == 403
            assert request("/account", action="suspend", email=EMAIL)[0] == 403
            assert request("/account", action="generate", series="other", episodes="ex01", request="x")[0] == 403
            assert request("/account", action="topics", series="example")[0] == 200
            assert request("/account", action="preview", series="example", episodes="ex01", privacy="private")[0] == 403
        finally:
            server.shutdown()
            thread.join()


def test_recovery_and_missing_db(tmp_path):
    access = Access(tmp_path)
    code, secret = access.initialize(EMAIL, "free")
    old = access.login(EMAIL, PASSWORD, pyotp.TOTP(secret).now(), code)
    code, secret = access.recover(EMAIL)
    with access.transaction() as db:
        assert access.identity(db, old) is None
    assert access.login(EMAIL, PASSWORD, pyotp.TOTP(secret).now(), code)
    access.path.rename(tmp_path / "backup")
    assert access.enabled()
    with pytest.raises(ValueError):
        access.initialize(EMAIL, "founder")


def test_planner_integration(project, monkeypatch):
    from vlp.orchestrator.checkpoints import WorkflowStore

    access = Access(project.root)
    access.initialize(EMAIL, "professional")
    calls = []
    monkeypatch.setattr("vlp.dashboard.accounts.subprocess.Popen", lambda argv, **kw: calls.append(argv))
    with access.transaction() as db:
        owner = db.execute("SELECT * FROM users").fetchone()
        access.invite(db, owner, "teacher@example.test", "creator", "example", 10, 5)
        teacher = db.execute("SELECT * FROM users WHERE role='creator'").fetchone()
        manage(db, access, project, teacher, dict(action="generate", series="example", episodes="ex02", request="unique"))
        job = db.execute("SELECT * FROM jobs").fetchone()
        assert job["run"] in calls[0]
        assert job["status"] == "reserved"
        workflow = WorkflowStore(project.output_dir / "autopilot.db")
        assert [row["episode"] for row in workflow.jobs(job["run"])] == ["ex02"]
        workflow.control(job["run"], pause=True)
        with pytest.raises(ValueError):
            manage(db, access, project, owner, dict(action="resume", run=job["run"]))
        manage(db, access, project, teacher, dict(action="resume", run=job["run"]))
        assert len(calls) == 2
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1

    assert access.can_continue(job["run"])
    with access.transaction() as db:
        manage(db, access, project, owner, dict(action="suspend", email=teacher["email"]))
    assert not access.can_continue(job["run"])


def test_failed_launch_releases_credits(project, monkeypatch):
    access = Access(project.root)
    access.initialize(EMAIL, "free")

    def unavailable(*args, **kwargs):
        raise OSError("unavailable")

    monkeypatch.setattr("vlp.dashboard.accounts.subprocess.Popen", unavailable)
    with access.transaction() as db:
        owner = db.execute("SELECT * FROM users").fetchone()
        result = manage(db, access, project, owner, dict(action="generate", series="example", episodes="ex02", request="x"))
        assert "Credits released" in result
        assert db.execute("SELECT status FROM jobs").fetchone()[0] == "released"


def test_password_rotation_and_lockout(tmp_path):
    access = Access(tmp_path)
    code, key = access.initialize(EMAIL, "free")
    for _ in range(5):
        with pytest.raises(ValueError):
            access.login(EMAIL, PASSWORD, "bad", code)
    with pytest.raises(ValueError):
        access.login(EMAIL, PASSWORD, pyotp.TOTP(key).now(), code)
    code, key = access.recover(EMAIL)
    token = access.login(EMAIL, PASSWORD, pyotp.TOTP(key).now(), code)
    with access.transaction() as db:
        user = access.identity(db, token)
        access.change_password(db, user, PASSWORD, PASSWORD + " changed")
        assert access.identity(db, token) is None


def test_membership_and_quota(tmp_path):
    access = Access(tmp_path)
    access.initialize(EMAIL, "professional")
    email = "teacher@example.test"
    with access.transaction() as db:
        owner = db.execute("SELECT * FROM users").fetchone()
        code, key = access.invite(db, owner, email, "creator", "math", 1, 1)
    token = access.login(email, PASSWORD, pyotp.TOTP(key).now(), code)

    def reserve(ep):
        with access.transaction() as db:
            user = access.identity(db, token)
            try:
                access.reserve(db, user, "math", [ep], ep)
            except ValueError:
                return False
            return True

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(reserve, ["one", "two"])) == 1
    with access.transaction() as db:
        user = access.identity(db, token)
        with pytest.raises(ValueError):
            access.reserve(db, user, "english", ["x"], "x")
        with pytest.raises(ValueError):
            access.invite(db, user, "bad@example.test", "admin", "*", 0, 0)
        manage(db, access, Project(tmp_path), owner, dict(action="suspend", email=email))
        assert access.identity(db, token) is None


def test_seats_expiry_replay_and_settlement(tmp_path, monkeypatch):
    access = Access(tmp_path)
    access.initialize(EMAIL, "individual")
    with access.transaction() as db:
        owner = db.execute("SELECT * FROM users").fetchone()
        with pytest.raises(ValueError):
            access.invite(db, owner, "x@y.test", "creator", "*", 0, 0)
        code, key = access.invite(db, owner, "x@y.test", "viewer", "*", 0, 0)
        db.execute("UPDATE users SET expires=0")
        access.reserve(db, owner, "math", ["one", "two"], "a")
        db.execute("UPDATE jobs SET run='run'")
        monkeypatch.setattr(
            "vlp.dashboard.accounts.WorkflowStore.jobs",
            lambda self, run: [dict(episode="one", status="ready_for_review"), dict(episode="two", status="failed")],
        )
        monkeypatch.setattr("vlp.dashboard.accounts.registered_episode", lambda *args: (tmp_path / "final.mp4", None))
        monkeypatch.setattr("vlp.dashboard.accounts.media_duration", lambda path: 601)
        settle(db, Project(tmp_path))
        assert db.execute("SELECT credits FROM jobs WHERE episode='one'").fetchone()[0] == 2
        assert [r[0] for r in db.execute("SELECT status FROM jobs ORDER BY rowid")] == ["completed", "released"]
        with pytest.raises(sqlite3.IntegrityError):
            access.reserve(db, owner, "math", ["one"], "a")
    with pytest.raises(ValueError):
        access.login("x@y.test", PASSWORD, pyotp.TOTP(key).now(), code)
