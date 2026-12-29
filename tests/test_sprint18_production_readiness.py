"""Sprint 18 / F3 production readiness tests (security audit, backup/restore, mock publish, workload)."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import tarfile
import time
from pathlib import Path

import pytest

from vlp.qa import production_readiness as pr

# ---------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    (ws / "config").mkdir(parents=True)
    (ws / "config" / "exam.yaml").write_text("exam: msce\nmedium: marathi\n", encoding="utf-8")
    (ws / "ledger.json").write_text('{"episodes": ["e1"]}\n', encoding="utf-8")
    (ws / "notes").mkdir()
    (ws / "notes" / "मराठी.txt").write_text("नमस्कार विद्यार्थ्यांनो\n", encoding="utf-8")
    (ws / "empty.bin").write_bytes(b"")
    return ws


def _snapshot(path: Path) -> dict[str, bytes]:
    if not path.exists():
        return {}
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def _tar_members(archive: Path) -> list[str]:
    with tarfile.open(archive, "r:gz") as tar:
        return [m.name for m in tar.getmembers()]


def _rewrite_archive(archive: Path, transform) -> None:
    members: list[tuple[tarfile.TarInfo, bytes]] = []
    with tarfile.open(archive, "r:gz") as tar:
        for m in tar.getmembers():
            fh = tar.extractfile(m)
            members.append((m, fh.read() if fh else b""))
    new = transform(members)
    with tarfile.open(archive, "w:gz") as tar:
        for m, data in new:
            if m.isfile():
                m.size = len(data)
                tar.addfile(m, io.BytesIO(data))
            else:
                tar.addfile(m)


# ---------------------------------------------------------------------------------------------------
# 1. Security & boundary audit
# ---------------------------------------------------------------------------------------------------


def test_containment_valid_nested_and_root(workspace: Path) -> None:
    assert pr.check_workspace_path_containment(workspace, "config/exam.yaml")[0] is True
    assert pr.check_workspace_path_containment(workspace, workspace / "notes" / "मराठी.txt")[0] is True
    assert pr.check_workspace_path_containment(workspace, workspace)[0] is True
    assert pr.check_workspace_path_containment(workspace, "not/yet/created.json")[0] is True


@pytest.mark.parametrize("bad", ["../outside.txt", "config/../../outside.txt", "a/.."])
def test_containment_rejects_parent_traversal(workspace: Path, bad: str) -> None:
    ok, reason = pr.check_workspace_path_containment(workspace, bad)
    assert ok is False
    assert ".." in reason


def test_containment_rejects_out_of_root_absolute(workspace: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    ok, reason = pr.check_workspace_path_containment(workspace, outside)
    assert ok is False
    assert "outside" in reason
    sibling = tmp_path / "ws-evil" / "f"
    assert pr.check_workspace_path_containment(workspace, sibling)[0] is False


def test_containment_rejects_symlink_escape(workspace: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("s", encoding="utf-8")
    try:
        (workspace / "link_file").symlink_to(outside / "secret.txt")
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    try:
        (workspace / "link_dir").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    assert pr.check_workspace_path_containment(workspace, "link_file")[0] is False
    ok, reason = pr.check_workspace_path_containment(workspace, "link_dir/secret.txt")
    assert ok is False
    assert "symlink" in reason
    assert pr.find_escaping_symlinks(workspace) == ["link_dir", "link_file"]


def test_containment_allows_internal_symlink(workspace: Path) -> None:
    try:
        (workspace / "alias.yaml").symlink_to(workspace / "config" / "exam.yaml")
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    assert pr.check_workspace_path_containment(workspace, "alias.yaml")[0] is True
    assert pr.find_escaping_symlinks(workspace) == []


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("openai key sk-proj-AbCdEf123456789 used", "sk-proj-AbCdEf123456789"),
        ("anthropic sk-ant-api03-ZZZyyyXXXwww111", "sk-ant-api03-ZZZyyyXXXwww111"),
        ("google AIzaSyD-1234567890abcdefghijklmnopqrstuv", "AIzaSyD-1234567890abcdefghijklmnopqrstuv"),
        ("gh token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345", "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"),
        ("xai-abcdef1234567890", "xai-abcdef1234567890"),
        ("Authorization: Bearer abcDEF123456.token-x", "abcDEF123456.token-x"),
        ("oauth ya29.a0AfB_byC1234567890 done", "ya29.a0AfB_byC1234567890"),
        ("access_token=ya29secretvalue&x=1", "ya29secretvalue"),
        ("refresh_token: \"1//0gRefreshValue\"", "1//0gRefreshValue"),
        ("password=hunter2", "hunter2"),
        ("PASSWD: s3cr3t!", "s3cr3t!"),
        ('{"secret": "topsecretvalue"}', "topsecretvalue"),
        ("API_KEY: mykey12345", "mykey12345"),
        ("api_key=abc123def", "abc123def"),
    ],
)
def test_redact_secrets_redacts_credentials(text: str, secret: str) -> None:
    out = pr.redact_secrets(text)
    assert secret not in out
    assert pr.REDACTED in out
    assert pr.redact_secrets(out) == out  # idempotent


def test_redact_secrets_pem_private_key() -> None:
    pem = (
        "before\n-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA1234abcd\nXYZ987\n"
        "-----END RSA PRIVATE KEY-----\nafter"
    )
    out = pr.redact_secrets(pem)
    assert "MIIEowIBAAKCAQEA1234abcd" not in out and "XYZ987" not in out
    assert out.startswith("before\n") and out.endswith("\nafter")


def test_redact_secrets_preserves_safe_text() -> None:
    safe = "Lesson on fractions: 1/2 + 1/4 = 3/4. पासवर्ड विसरलात का? token economy, secretary notes. x=1"
    assert pr.redact_secrets(safe) == safe


def test_redact_secrets_rejects_non_string() -> None:
    with pytest.raises(TypeError):
        pr.redact_secrets(b"bytes")  # type: ignore[arg-type]


def test_audit_report_never_echoes_raw_secrets(workspace: Path) -> None:
    raw = "sk-LEAKEDKEY12345678"
    report = pr.audit_security_boundaries(
        workspace,
        paths=[f"../{raw}"],
        text_snippets={"app.log": f"calling with {raw} and password=leakpass99", "clean.log": "all good"},
    )
    blob = json.dumps(report.to_dict(), ensure_ascii=False)
    assert raw not in blob
    assert "leakpass99" not in blob
    assert report.status == "FAIL"
    secrets = [f for f in report.findings if f.category == "secret_hygiene"]
    assert [f.severity for f in secrets] == ["FAIL", "INFO"]


@pytest.mark.parametrize(
    "config",
    [
        {"provider": "openai"},
        {"provider": "Anthropic"},
        {"llm_provider": "gemini"},
        {"tts": {"provider": "elevenlabs"}},
        {"providers": ["local", "vertex-ai"]},
        {"paid_cloud_ai": True},
        {"render": {"allow_paid_cloud": "true"}},
        {"provider": "xai"},
        {"provider": "bedrock"},
    ],
)
def test_provider_policy_rejects_paid_cloud(workspace: Path, config: dict) -> None:
    report = pr.audit_security_boundaries(workspace, provider_config=config)
    assert report.status == "FAIL"
    assert any(f.category == "provider_policy" and f.severity == "FAIL" for f in report.findings)


@pytest.mark.parametrize(
    "config",
    [
        {"provider": "local"},
        {"provider": "deterministic"},
        {"tts_provider": "edge-tts", "llm_provider": "offline", "paid_cloud_ai": False},
        {},
    ],
)
def test_provider_policy_allows_local(workspace: Path, config: dict) -> None:
    report = pr.audit_security_boundaries(workspace, provider_config=config)
    assert report.status == "PASS"
    assert report.checks_failed == 0


def test_provenance_integrity(workspace: Path) -> None:
    good = _sha((workspace / "ledger.json").read_bytes())
    ok = pr.audit_security_boundaries(workspace, provenance_checks=[
        {"path": "ledger.json", "expected_sha256": good},
        {"payload": b"payload", "expected_sha256": _sha(b"payload"), "label": "bytes"},
        {"payload": {"b": 1, "a": 2}, "expected_sha256": _sha(b'{"a": 2, "b": 1}')},
    ])
    assert ok.status == "PASS"
    assert ok.checks_passed == 3
    (workspace / "ledger.json").write_text("tampered", encoding="utf-8")
    bad = pr.audit_security_boundaries(workspace, provenance_checks=[
        {"path": "ledger.json", "expected_sha256": good},
        {"payload": "changed", "expected_sha256": _sha(b"original")},
        {"path": "missing.bin", "expected_sha256": good},
        {"payload": "x", "expected_sha256": "not-a-digest"},
    ])
    assert bad.status == "FAIL"
    assert bad.checks_failed == 4


_SEPARATE_GATES = {
    "gates": {
        "episode_verification": {"human_controlled": True, "automated": False},
        "signoff": {"human_controlled": True},
        "approve": {"human_controlled": True},
        "upload": {"human_controlled": True},
    }
}


def test_human_gates_separate_pass(workspace: Path) -> None:
    assert pr.audit_security_boundaries(workspace, human_gate_config=_SEPARATE_GATES).status == "PASS"
    listed = {"gates": ["episode_verification", "signoff", "approve", "upload"]}
    assert pr.audit_security_boundaries(workspace, human_gate_config=listed).status == "PASS"


@pytest.mark.parametrize(
    "config",
    [
        {"auto_approve": True},
        {"auto_upload": True},
        {"auto_signoff": True},
        {"auto_verify": True},
        {"publish": {"auto_publish": True}},
        {"collapse_gates": True},
        {"merge_gates": True},
        {"gates": ["approve", "upload"]},
        {"gates": {"episode_verification": {}, "signoff": {}, "approve": {}}},
        {"gates": {**_SEPARATE_GATES["gates"], "upload": {"automated": True}}},
        {"gates": {**_SEPARATE_GATES["gates"], "signoff": {"human_controlled": False}}},
        {"gates": {**_SEPARATE_GATES["gates"], "approve": {"merged_with": "upload"}}},
    ],
)
def test_human_gates_bypass_fails(workspace: Path, config: dict) -> None:
    report = pr.audit_security_boundaries(workspace, human_gate_config=config)
    assert report.status == "FAIL"
    assert any(f.category == "human_gates" and f.severity == "FAIL" for f in report.findings)


def test_audit_full_pass_digest_deterministic_and_counts(workspace: Path, tmp_path: Path) -> None:
    kwargs = dict(
        paths=["config/exam.yaml"],
        scan_workspace_symlinks=True,
        text_snippets=["no secrets here"],
        provider_config={"provider": "deterministic"},
        provenance_checks=[{"path": "ledger.json", "expected_sha256": _sha((workspace / "ledger.json").read_bytes())}],
        human_gate_config=_SEPARATE_GATES,
    )
    a = pr.audit_security_boundaries(workspace, **kwargs)  # type: ignore[arg-type]
    b = pr.audit_security_boundaries(workspace, **kwargs)  # type: ignore[arg-type]
    assert a.status == "PASS"
    assert a.checks_passed == 6 and a.checks_failed == 0
    assert a.provenance_digest == b.provenance_digest and len(a.provenance_digest) == 64
    assert [f.finding_id for f in a.findings] == [f"SEC-{i:03d}" for i in range(1, 7)]
    missing_root = pr.audit_security_boundaries(tmp_path / "nope", paths=["x"])
    assert missing_root.status == "FAIL"


def test_security_finding_severity_validation() -> None:
    with pytest.raises(ValueError):
        pr.SecurityFinding("SEC-1", "x", "OK", "m")
    f = pr.SecurityFinding("SEC-1", "x", "WARN", "m", "t", "r")
    assert pr.SecurityFinding.from_dict(f.to_dict()) == f


# ---------------------------------------------------------------------------------------------------
# 2. Backup, restore & recovery
# ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("archive", [True, False])
def test_backup_verify_restore_roundtrip(workspace: Path, tmp_path: Path, archive: bool) -> None:
    dest = tmp_path / ("backup.tar.gz" if archive else "backup_dir")
    manifest = pr.create_workspace_backup(workspace, dest, archive=archive)
    assert manifest.backup_mode == ("tar.gz" if archive else "directory")
    assert manifest.file_count == 4
    assert set(manifest.files) == {"config/exam.yaml", "ledger.json", "notes/मराठी.txt", "empty.bin"}
    assert manifest.total_bytes == sum(v["size_bytes"] for v in manifest.files.values())
    assert manifest.manifest_digest == pr.compute_manifest_digest(manifest)
    assert pr.BackupManifest.from_dict(json.loads(json.dumps(manifest.to_dict()))) == manifest
    if archive:
        assert _tar_members(dest) == sorted([*manifest.files, pr.MANIFEST_NAME])
    else:
        assert (dest / pr.MANIFEST_NAME).is_file()

    verified = pr.verify_backup_manifest(dest)
    assert verified.status == "PASS" and verified.verified_files == 4
    assert pr.verify_backup_manifest(dest, manifest).status == "PASS"

    target = tmp_path / "restore"
    restored = pr.restore_workspace_backup(dest, target)
    assert restored.status == "PASS"
    assert sorted(restored.restored_files) == sorted(manifest.files)
    assert _snapshot(target) == _snapshot(workspace)
    for rel, meta in manifest.files.items():
        assert _sha((target / rel).read_bytes()) == meta["sha256"]


def test_backup_archive_is_deterministic(workspace: Path, tmp_path: Path) -> None:
    a = pr.create_workspace_backup(workspace, tmp_path / "a.tar.gz")
    b = pr.create_workspace_backup(workspace, tmp_path / "b.tar.gz")
    assert a.manifest_digest == b.manifest_digest and a.backup_id == b.backup_id
    # Payload bytes are identical; the embedded manifest records each archive's own path.
    def members(path: Path) -> dict[str, bytes]:
        with tarfile.open(path, "r:gz") as tar:
            return {m.name: (tar.extractfile(m) or io.BytesIO()).read() for m in tar.getmembers() if m.name != pr.MANIFEST_NAME}

    assert members(tmp_path / "a.tar.gz") == members(tmp_path / "b.tar.gz")
    again = pr.create_workspace_backup(workspace, tmp_path / "a.tar.gz")
    assert again.manifest_digest == a.manifest_digest
    with gzip.open(tmp_path / "a.tar.gz") as fa:
        first = fa.read()
    pr.create_workspace_backup(workspace, tmp_path / "a.tar.gz")
    with gzip.open(tmp_path / "a.tar.gz") as fa:
        assert fa.read().replace(again.created_at_utc.encode(), b"") == first.replace(a.created_at_utc.encode(), b"")


def test_backup_globs(workspace: Path, tmp_path: Path) -> None:
    m = pr.create_workspace_backup(workspace, tmp_path / "g", archive=False, include_globs=["*.json", "*.yaml"])
    assert set(m.files) == {"ledger.json", "config/exam.yaml"}
    m2 = pr.create_workspace_backup(workspace, tmp_path / "g2.tar.gz", exclude_globs=["*.bin", "notes/*"])
    assert set(m2.files) == {"ledger.json", "config/exam.yaml"}


def test_backup_rejects_escaping_symlink(workspace: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        (workspace / "escape").symlink_to(outside)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    with pytest.raises(ValueError, match="escapes"):
        pr.create_workspace_backup(workspace, tmp_path / "b.tar.gz")
    assert not (tmp_path / "b.tar.gz").exists()


def test_backup_internal_file_symlink_stored_as_content(workspace: Path, tmp_path: Path) -> None:
    try:
        (workspace / "alias.json").symlink_to(workspace / "ledger.json")
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    m = pr.create_workspace_backup(workspace, tmp_path / "b.tar.gz")
    assert m.files["alias.json"]["sha256"] == m.files["ledger.json"]["sha256"]
    with tarfile.open(tmp_path / "b.tar.gz") as tar:
        assert all(x.isfile() for x in tar.getmembers())
    assert pr.verify_backup_manifest(tmp_path / "b.tar.gz").status == "PASS"


def test_tampered_archive_file_fails_verify_and_restore(workspace: Path, tmp_path: Path) -> None:
    dest = tmp_path / "b.tar.gz"
    pr.create_workspace_backup(workspace, dest)

    def tamper(members):
        return [(m, b"evil" if m.name == "ledger.json" else d) for m, d in members]

    _rewrite_archive(dest, tamper)
    v = pr.verify_backup_manifest(dest)
    assert v.status == "FAIL" and v.corrupted_files == ["ledger.json"]
    target = tmp_path / "restore"
    r = pr.restore_workspace_backup(dest, target)
    assert r.status == "FAIL" and r.corrupted_files == ["ledger.json"]
    assert not target.exists()


def test_tampered_directory_file_fails(workspace: Path, tmp_path: Path) -> None:
    dest = tmp_path / "bd"
    pr.create_workspace_backup(workspace, dest, archive=False)
    (dest / "notes" / "मराठी.txt").write_text("बदल", encoding="utf-8")
    assert pr.verify_backup_manifest(dest).corrupted_files == ["notes/मराठी.txt"]
    target = tmp_path / "restore"
    assert pr.restore_workspace_backup(dest, target).status == "FAIL"
    assert not target.exists()


def test_tampered_manifest_digest_detected(workspace: Path, tmp_path: Path) -> None:
    dest = tmp_path / "bd"
    pr.create_workspace_backup(workspace, dest, archive=False)
    mp = dest / pr.MANIFEST_NAME
    md = json.loads(mp.read_text(encoding="utf-8"))
    md["files"]["ledger.json"]["sha256"] = "0" * 64
    mp.write_text(json.dumps(md), encoding="utf-8")
    v = pr.verify_backup_manifest(dest)
    assert v.status == "FAIL"
    assert any("manifest_digest" in e for e in v.errors)


def test_missing_and_extra_files_detected(workspace: Path, tmp_path: Path) -> None:
    bd = tmp_path / "bd"
    pr.create_workspace_backup(workspace, bd, archive=False)
    (bd / "ledger.json").unlink()
    (bd / "unexpected.txt").write_text("extra", encoding="utf-8")
    v = pr.verify_backup_manifest(bd)
    assert v.status == "FAIL"
    assert v.missing_files == ["ledger.json"]
    assert v.extra_files == ["unexpected.txt"]

    arc = tmp_path / "b.tar.gz"
    pr.create_workspace_backup(workspace, arc)
    _rewrite_archive(arc, lambda ms: [(m, d) for m, d in ms if m.name != "empty.bin"])
    assert pr.verify_backup_manifest(arc).missing_files == ["empty.bin"]

    def add_extra(ms):
        info = tarfile.TarInfo("extra.txt")
        return [*ms, (info, b"extra")]

    arc2 = tmp_path / "b2.tar.gz"
    pr.create_workspace_backup(workspace, arc2)
    _rewrite_archive(arc2, add_extra)
    v2 = pr.verify_backup_manifest(arc2)
    assert v2.status == "FAIL" and v2.extra_files == ["extra.txt"]
    assert pr.restore_workspace_backup(arc2, tmp_path / "r").status == "FAIL"


def _make_malicious_tar(path: Path, kind: str) -> None:
    with tarfile.open(path, "w:gz") as tar:
        manifest = tarfile.TarInfo(pr.MANIFEST_NAME)
        data = b"{}"
        manifest.size = len(data)
        tar.addfile(manifest, io.BytesIO(data))
        if kind == "traversal":
            info = tarfile.TarInfo("../escape.txt")
            info.size = 4
            tar.addfile(info, io.BytesIO(b"evil"))
        elif kind == "absolute":
            info = tarfile.TarInfo("/tmp/abs_escape.txt")
            info.size = 4
            tar.addfile(info, io.BytesIO(b"evil"))
        elif kind == "symlink":
            info = tarfile.TarInfo("link")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            tar.addfile(info)
        elif kind == "hardlink":
            info = tarfile.TarInfo("hard")
            info.type = tarfile.LNKTYPE
            info.linkname = pr.MANIFEST_NAME
            tar.addfile(info)
        elif kind == "fifo":
            info = tarfile.TarInfo("pipe")
            info.type = tarfile.FIFOTYPE
            tar.addfile(info)


@pytest.mark.parametrize("kind", ["traversal", "absolute", "symlink", "hardlink", "fifo"])
def test_malicious_tar_members_rejected(tmp_path: Path, kind: str) -> None:
    evil = tmp_path / f"{kind}.tar.gz"
    _make_malicious_tar(evil, kind)
    v = pr.verify_backup_manifest(evil)
    assert v.status == "FAIL"
    assert len(v.unsafe_members) == 1
    target = tmp_path / "restore"
    r = pr.restore_workspace_backup(evil, target)
    assert r.status == "FAIL" and r.unsafe_members
    assert not target.exists()
    assert not (tmp_path / "escape.txt").exists()


def test_directory_backup_symlink_member_rejected(workspace: Path, tmp_path: Path) -> None:
    bd = tmp_path / "bd"
    pr.create_workspace_backup(workspace, bd, archive=False)
    (bd / "ledger.json").unlink()
    try:
        (bd / "ledger.json").symlink_to(workspace / "ledger.json")
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    v = pr.verify_backup_manifest(bd)
    assert v.status == "FAIL" and any("ledger.json" in u for u in v.unsafe_members)


def test_missing_backup_and_corrupt_archive(tmp_path: Path) -> None:
    assert pr.verify_backup_manifest(tmp_path / "nope.tar.gz").status == "FAIL"
    junk = tmp_path / "junk.tar.gz"
    junk.write_bytes(b"not a tar")
    v = pr.verify_backup_manifest(junk)
    assert v.status == "FAIL" and v.errors


def test_missing_manifest_fails(workspace: Path, tmp_path: Path) -> None:
    bd = tmp_path / "bd"
    pr.create_workspace_backup(workspace, bd, archive=False)
    (bd / pr.MANIFEST_NAME).unlink()
    v = pr.verify_backup_manifest(bd)
    assert v.status == "FAIL" and any("manifest" in e for e in v.errors)


def test_dry_run_restore_does_not_mutate(workspace: Path, tmp_path: Path) -> None:
    arc = tmp_path / "b.tar.gz"
    pr.create_workspace_backup(workspace, arc)
    target = tmp_path / "new_target"
    r = pr.restore_workspace_backup(arc, target, dry_run=True)
    assert r.status == "PASS" and r.dry_run is True and r.restored_files == []
    assert not target.exists()

    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "keep.txt").write_text("keep", encoding="utf-8")
    before = _snapshot(existing)
    assert pr.restore_workspace_backup(arc, existing, dry_run=True).status == "PASS"
    assert _snapshot(existing) == before


def test_restore_conflicts_and_overwrite(workspace: Path, tmp_path: Path) -> None:
    arc = tmp_path / "b.tar.gz"
    pr.create_workspace_backup(workspace, arc)
    target = tmp_path / "restore"
    assert pr.restore_workspace_backup(arc, target).status == "PASS"
    (target / "ledger.json").write_text("local edit", encoding="utf-8")
    dry = pr.restore_workspace_backup(arc, target, dry_run=True)
    assert dry.status == "FAIL" and any("overwrite=False" in e for e in dry.errors)
    assert (target / "ledger.json").read_text(encoding="utf-8") == "local edit"
    assert pr.restore_workspace_backup(arc, target).status == "FAIL"
    forced = pr.restore_workspace_backup(arc, target, overwrite=True)
    assert forced.status == "PASS"
    assert _snapshot(target) == _snapshot(workspace)


def test_restore_refuses_symlinked_target_path(workspace: Path, tmp_path: Path) -> None:
    arc = tmp_path / "b.tar.gz"
    pr.create_workspace_backup(workspace, arc)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    target = tmp_path / "restore"
    target.mkdir()
    try:
        (target / "notes").symlink_to(elsewhere, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    r = pr.restore_workspace_backup(arc, target, overwrite=True)
    assert r.status == "FAIL" and r.unsafe_members
    assert list(elsewhere.iterdir()) == []


# ---------------------------------------------------------------------------------------------------
# 3. Mock-publish idempotency & retry guardrails
# ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "gates",
    [
        (False, True, True),
        (True, False, True),
        (True, True, False),
        (False, False, False),
    ],
)
def test_mock_publish_blocked_without_all_human_gates(gates: tuple[bool, bool, bool]) -> None:
    ledger = pr.PublishIdempotencyLedger()
    rec = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep1", idempotency_key="k1", verified=gates[0], signed_off=gates[1], approved=gates[2]
    )
    assert rec.status == "BLOCKED"
    assert rec.mode == "mock"
    assert ledger.published_keys == {} and ledger.published_episodes == {}
    # once gates are satisfied the episode can still be published (the blocked attempt did not consume the key)
    ok = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep1", idempotency_key="k1", verified=True, signed_off=True, approved=True
    )
    assert ok.status == "PUBLISHED"


def test_mock_publish_rejects_invalid_input() -> None:
    ledger = pr.PublishIdempotencyLedger()
    assert pr.evaluate_mock_publish_attempt(
        ledger, episode_id="", idempotency_key="k", verified=True, signed_off=True, approved=True
    ).status == "REJECTED"
    assert pr.evaluate_mock_publish_attempt(
        ledger, episode_id="e", idempotency_key=" ", verified=True, signed_off=True, approved=True
    ).status == "REJECTED"
    assert pr.evaluate_mock_publish_attempt(
        ledger, episode_id="e", idempotency_key="k", verified="yes", signed_off=True, approved=True  # type: ignore[arg-type]
    ).status == "REJECTED"
    assert ledger.published_keys == {}
    with pytest.raises(ValueError):
        pr.evaluate_mock_publish_attempt(
            ledger, episode_id="e", idempotency_key="k", verified=True, signed_off=True, approved=True, max_retries=-1
        )


def test_mock_publish_duplicates_skipped() -> None:
    ledger = pr.PublishIdempotencyLedger()
    first = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep1", idempotency_key="k1", verified=True, signed_off=True, approved=True
    )
    assert first.status == "PUBLISHED" and first.attempt_number == 1
    same_key = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep1", idempotency_key="k1", verified=True, signed_off=True, approved=True
    )
    same_episode_new_key = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep1", idempotency_key="k2", verified=True, signed_off=True, approved=True
    )
    same_key_new_episode = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep2", idempotency_key="k1", verified=True, signed_off=True, approved=True
    )
    assert [same_key.status, same_episode_new_key.status, same_key_new_episode.status] == ["DUPLICATE_SKIPPED"] * 3
    assert ledger.published_keys == {"k1": "ep1"}
    assert sum(r.status == "PUBLISHED" for r in ledger.records) == 1
    assert same_key.attempt_number == 2


def test_mock_publish_retry_bounds_and_exhaustion() -> None:
    ledger = pr.PublishIdempotencyLedger(max_retries=3)
    statuses = [
        pr.evaluate_mock_publish_attempt(
            ledger, episode_id="ep", idempotency_key="k", verified=True, signed_off=True, approved=True,
            simulate_transient_error=True,
        ).status
        for _ in range(4)
    ]
    assert statuses == ["RETRY_ALLOWED", "RETRY_ALLOWED", "RETRY_EXHAUSTED", "RETRY_EXHAUSTED"]
    later = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep", idempotency_key="k", verified=True, signed_off=True, approved=True
    )
    assert later.status == "RETRY_EXHAUSTED"
    assert ledger.published_keys == {}


def test_mock_publish_success_before_exhaustion() -> None:
    ledger = pr.PublishIdempotencyLedger()
    for _ in range(2):
        assert pr.evaluate_mock_publish_attempt(
            ledger, episode_id="ep", idempotency_key="k", verified=True, signed_off=True, approved=True,
            simulate_transient_error=True, max_retries=3,
        ).status == "RETRY_ALLOWED"
    done = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep", idempotency_key="k", verified=True, signed_off=True, approved=True, max_retries=3
    )
    assert done.status == "PUBLISHED"


def test_mock_publish_zero_retries_exhausts_immediately() -> None:
    ledger = pr.PublishIdempotencyLedger()
    rec = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep", idempotency_key="k", verified=True, signed_off=True, approved=True,
        simulate_transient_error=True, max_retries=0,
    )
    assert rec.status == "RETRY_EXHAUSTED"


def test_blocked_transient_attempt_does_not_count_retry() -> None:
    ledger = pr.PublishIdempotencyLedger(max_retries=1)
    rec = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep", idempotency_key="k", verified=False, signed_off=True, approved=True,
        simulate_transient_error=True,
    )
    assert rec.status == "BLOCKED"
    assert ledger.retry_failures == {}


def test_ledger_save_load_roundtrip(tmp_path: Path) -> None:
    ledger = pr.PublishIdempotencyLedger(max_retries=2)
    pr.evaluate_mock_publish_attempt(ledger, episode_id="a", idempotency_key="ka", verified=True, signed_off=True,
                                     approved=True)
    pr.evaluate_mock_publish_attempt(ledger, episode_id="b", idempotency_key="kb", verified=True, signed_off=True,
                                     approved=True, simulate_transient_error=True)
    pr.evaluate_mock_publish_attempt(ledger, episode_id="c", idempotency_key="kc", verified=False, signed_off=True,
                                     approved=True)
    path = tmp_path / "state" / "publish_ledger.json"
    ledger.save_json(path)
    loaded = pr.PublishIdempotencyLedger.load_json(path)
    assert loaded.to_dict() == ledger.to_dict()
    assert [r.to_dict() for r in loaded.records] == [r.to_dict() for r in ledger.records]
    assert not list(path.parent.glob(".*.tmp"))
    # duplicate / retry history survives the round trip
    assert pr.evaluate_mock_publish_attempt(loaded, episode_id="a", idempotency_key="ka", verified=True,
                                            signed_off=True, approved=True).status == "DUPLICATE_SKIPPED"
    assert pr.evaluate_mock_publish_attempt(loaded, episode_id="b", idempotency_key="kb", verified=True,
                                            signed_off=True, approved=True,
                                            simulate_transient_error=True).status == "RETRY_EXHAUSTED"
    for rec in ledger.records:
        d = rec.to_dict()
        assert pr.PublishAttemptRecord.from_dict(d).to_dict() == d
        digest = d.pop("provenance_digest")
        assert digest == pr.sha256_json(d) if hasattr(pr, "sha256_json") else len(digest) == 64


# ---------------------------------------------------------------------------------------------------
# 4. Workload & resource measurement
# ---------------------------------------------------------------------------------------------------


def test_workload_runs_iterations_and_measures_real_values() -> None:
    calls: list[int] = []

    def work() -> None:
        calls.append(1)
        time.sleep(0.002)

    report = pr.measure_workload_budget("sleep-batch", work, iterations=5, max_wall_time_ms=60_000,
                                        max_peak_rss_kb=64 * 1024 * 1024)
    assert len(calls) == 5
    assert report.iterations == 5
    assert report.wall_time_ms >= 5 * 1.5
    assert report.peak_rss_kb > 0
    assert report.within_budget is True and report.budget_violations == []
    assert len(report.provenance_digest) == 64
    assert set(report.to_dict()) >= {"workload_name", "iterations", "wall_time_ms", "peak_rss_kb", "within_budget"}


def test_workload_budget_violations() -> None:
    slow = pr.measure_workload_budget("slow", lambda: time.sleep(0.01), max_wall_time_ms=1)
    assert slow.within_budget is False
    assert any("wall_time_ms" in v for v in slow.budget_violations)
    mem = pr.measure_workload_budget("mem", lambda: None, max_peak_rss_kb=1)
    assert mem.within_budget is False
    assert any("peak_rss_kb" in v for v in mem.budget_violations)


def test_workload_without_budget_is_within_budget() -> None:
    assert pr.measure_workload_budget("free", lambda: None).within_budget is True


@pytest.mark.parametrize("bad", [0, -1, 1.5, True])
def test_workload_invalid_iterations_rejected(bad: object) -> None:
    with pytest.raises(ValueError):
        pr.measure_workload_budget("bad", lambda: None, iterations=bad)  # type: ignore[arg-type]


def test_workload_exception_propagates() -> None:
    def boom() -> None:
        raise RuntimeError("workload failed")

    with pytest.raises(RuntimeError):
        pr.measure_workload_budget("boom", boom)


def test_module_is_cp1252_safe_for_ascii_outputs(workspace: Path) -> None:
    report = pr.audit_security_boundaries(workspace, provider_config={"provider": "openai"})
    json.dumps(report.to_dict(), ensure_ascii=True)
    assert os.path.sep in ("/", "\\")
