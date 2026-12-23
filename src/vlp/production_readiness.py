"""VLP 2.0 Sprint 18 / Package F3 - production hardening (R-11.7-9).

Four pillars, all deterministic and local-only (pure stdlib plus existing ``vlp.util`` helpers):

1. Security & boundary audit: workspace path containment, secret redaction/hygiene, provider policy
   (no paid cloud AI), provenance SHA-256 integrity and human-gate enforcement.
2. Backup, restore & recovery: deterministic ``.tar.gz`` or directory backups with a SHA-256 manifest,
   tamper/corruption/unsafe-member detection and dry-run restore.
3. Mock-publish idempotency & retry guardrails: human gates enforced even in mock mode, duplicate
   detection, bounded retries and an atomically persisted ledger.
4. Workload & resource measurement: real wall-clock and peak-RSS measurements against budgets.

Nothing here approves, signs off, verifies or uploads anything: ``episode_verification``, ``signoff``,
``approve`` and ``upload`` stay separate, human-controlled actions.
"""

from __future__ import annotations

import fnmatch
import gzip
import hashlib
import io
import json
import os
import re
import resource
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from vlp.util import atomic_write_json, read_json, replace_with_retry, sha256_file, sha256_json

REDACTED = "[REDACTED]"


def _canonical_digest(value: Any) -> str:
    return sha256_json(value)


def _is_within(child: Path, root: Path) -> bool:
    try:
        child.relative_to(root)
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------------------------------------------
# 1. Security & boundary audit
# ---------------------------------------------------------------------------------------------------

SEVERITIES = ("INFO", "WARN", "FAIL")


@dataclass
class SecurityFinding:
    finding_id: str
    category: str
    severity: str
    message: str
    target: str = ""
    remediation: str = ""

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"invalid severity {self.severity!r}; expected one of {SEVERITIES}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "category": self.category,
            "severity": self.severity,
            "message": self.message,
            "target": self.target,
            "remediation": self.remediation,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SecurityFinding:
        return cls(
            finding_id=str(data["finding_id"]),
            category=str(data["category"]),
            severity=str(data["severity"]),
            message=str(data["message"]),
            target=str(data.get("target", "")),
            remediation=str(data.get("remediation", "")),
        )


@dataclass
class SecurityAuditReport:
    status: str
    findings: list[SecurityFinding] = field(default_factory=list)
    checks_passed: int = 0
    checks_failed: int = 0
    provenance_digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "findings": [f.to_dict() for f in self.findings],
            "checks_passed": self.checks_passed,
            "checks_failed": self.checks_failed,
            "provenance_digest": self.provenance_digest,
        }


_PEM_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)
_PEM_OPEN_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*\Z", re.DOTALL)
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)([A-Za-z0-9\-._~+/=]{6,})")
_BASIC_RE = re.compile(r"(?i)\b(basic\s+)([A-Za-z0-9+/=]{8,})")
_KV_RE = re.compile(
    r"(?i)(\b(?:api[_-]?key|apikey|access[_-]?token|refresh[_-]?token|id[_-]?token|auth[_-]?token|"
    r"client[_-]?secret|password|passwd|pwd|secret|token)\b[\"']?\s*[:=]\s*)"
    r"(\"[^\"]*\"|'[^']*'|[^\s,;&\"'}]+)"
)
_PREFIX_RES = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxai-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bya29\.[A-Za-z0-9_\-\.]{8,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)


def _quote_redacted(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return f"{value[0]}{REDACTED}{value[0]}"
    return REDACTED


def redact_secrets(text: str) -> str:
    """Deterministically replace credential values with ``[REDACTED]``; ordinary text is preserved."""
    if not isinstance(text, str):
        raise TypeError("redact_secrets expects a string")
    out = _PEM_RE.sub(REDACTED, text)
    out = _PEM_OPEN_RE.sub(REDACTED, out)  # truncated block without END marker
    out = _BEARER_RE.sub(lambda m: m.group(1) + REDACTED, out)
    out = _BASIC_RE.sub(lambda m: m.group(1) + REDACTED, out)
    out = _KV_RE.sub(lambda m: m.group(1) + _quote_redacted(m.group(2)), out)
    for pattern in _PREFIX_RES:
        out = pattern.sub(REDACTED, out)
    return out


def contains_unredacted_secret(text: str) -> bool:
    """True when redaction changes the text (already-redacted markers are stable, so not re-flagged)."""
    return redact_secrets(text) != text


def check_workspace_path_containment(workspace_root: Path | str, candidate_path: Path | str) -> tuple[bool, str]:
    """Return ``(ok, reason)``; rejects ``..`` components, out-of-root absolute paths and symlink escapes."""
    root = Path(workspace_root)
    cand = Path(candidate_path)
    raw = str(candidate_path)
    if ".." in PurePosixPath(raw.replace("\\", "/")).parts or ".." in cand.parts:
        return False, "path contains '..' traversal component"
    root_abs = Path(os.path.abspath(str(root)))
    root_resolved = root.resolve()
    lexical = cand if cand.is_absolute() else root_abs / cand
    lex_abs = Path(os.path.abspath(str(lexical)))
    lexically_inside = _is_within(lex_abs, root_abs) or _is_within(lex_abs, root_resolved)
    resolved = lex_abs.resolve()
    if not lexically_inside:
        if cand.is_absolute() and _is_within(resolved, root_resolved) and _is_within(lex_abs.resolve(), root_resolved):
            # absolute path spelled through a symlinked workspace root
            lexically_inside = True
        else:
            return False, "path is outside the workspace root"
    if not _is_within(resolved, root_resolved):
        return False, "path escapes the workspace root through a symlink"
    probe = lex_abs
    while True:
        if probe.is_symlink() and not _is_within(probe.resolve(), root_resolved):
            return False, "path escapes the workspace root through a symlink"
        if probe.parent == probe or probe in (root_abs, root_resolved):
            break
        probe = probe.parent
    return True, "path is contained in the workspace root"


def find_escaping_symlinks(workspace_root: Path | str) -> list[str]:
    """Relative POSIX paths of symlinks under the workspace that resolve outside it."""
    root = Path(workspace_root)
    root_resolved = root.resolve()
    bad: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in sorted(dirnames + filenames):
            p = Path(dirpath) / name
            if p.is_symlink() and not _is_within(p.resolve(), root_resolved):
                bad.append(p.relative_to(root).as_posix())
    return sorted(bad)


PAID_CLOUD_PROVIDERS = frozenset({
    "openai", "anthropic", "claude", "google", "gemini", "google_gemini", "vertex", "vertex_ai",
    "azure", "azure_openai", "xai", "grok", "bedrock", "aws_bedrock", "cohere", "mistral", "mistral_api",
    "elevenlabs", "eleven_labs", "deepgram", "assemblyai", "replicate", "together", "groq", "perplexity",
    "paid_cloud", "paid_cloud_ai", "cloud",
})
_PAID_FLAGS = ("paid_cloud_ai", "allow_paid_cloud", "allow_paid_cloud_ai", "use_paid_cloud", "paid_api")
_PROVIDER_KEYS = ("provider", "providers", "llm_provider", "tts_provider", "asr_provider", "voice_provider",
                  "ai_provider", "backend", "engine")

HUMAN_GATES = ("episode_verification", "signoff", "approve", "upload")
_GATE_ALIASES = {
    "episode_verification": "episode_verification", "verification": "episode_verification",
    "verify": "episode_verification", "verified": "episode_verification",
    "signoff": "signoff", "sign_off": "signoff", "approve": "approve", "approval": "approve",
    "approved": "approve", "upload": "upload",
}
_AUTO_FLAGS = {
    "auto_verify": "episode_verification", "auto_verification": "episode_verification",
    "auto_signoff": "signoff", "auto_sign_off": "signoff", "auto_approve": "approve",
    "auto_approval": "approve", "auto_upload": "upload", "auto_publish": "upload",
}
_COLLAPSE_FLAGS = ("collapse_gates", "merge_gates", "merged_gates", "combined_gate", "single_gate",
                   "skip_human_gates", "bypass_human_gates")


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _norm_provider(name: Any) -> str:
    return re.sub(r"[\s\-]+", "_", str(name).strip().lower())


def _check_provider_policy(config: Mapping[str, Any]) -> list[tuple[str, str]]:
    violations: list[tuple[str, str]] = []

    def visit(node: Any, path: str) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                k = str(key).lower()
                here = f"{path}.{key}" if path else str(key)
                if k in _PAID_FLAGS and _truthy(value):
                    violations.append((here, f"{key} is enabled"))
                if k in _PROVIDER_KEYS:
                    names = list(value) if isinstance(value, (list, tuple, set)) else [value]
                    for n in names:
                        if isinstance(n, Mapping):
                            visit(n, here)
                        elif isinstance(n, str) and _norm_provider(n) in PAID_CLOUD_PROVIDERS:
                            violations.append((here, f"paid cloud AI provider {n!r} configured"))
                if isinstance(value, (Mapping, list, tuple)):
                    visit(value, here)
        elif isinstance(node, (list, tuple)):
            for i, item in enumerate(node):
                visit(item, f"{path}[{i}]")

    visit(config, "")
    seen: set[tuple[str, str]] = set()
    unique: list[tuple[str, str]] = []
    for v in violations:
        if v not in seen:
            seen.add(v)
            unique.append(v)
    return unique


def _check_human_gates(config: Mapping[str, Any]) -> list[tuple[str, str]]:
    violations: list[tuple[str, str]] = []

    def scan_flags(node: Any, path: str) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                k = str(key).lower()
                here = f"{path}.{key}" if path else str(key)
                if k in _AUTO_FLAGS and _truthy(value):
                    violations.append((here, f"automated bypass {key} is enabled for gate {_AUTO_FLAGS[k]}"))
                if k in _COLLAPSE_FLAGS and _truthy(value):
                    violations.append((here, f"{key} collapses or bypasses separate human gates"))
                scan_flags(value, here)

    scan_flags(config, "")
    gates = config.get("gates", config.get("human_gates"))
    if isinstance(gates, Mapping):
        seen: set[str] = set()
        for name, spec in gates.items():
            canon = _GATE_ALIASES.get(str(name).lower())
            if canon is None:
                violations.append((f"gates.{name}", f"unknown gate {name!r}"))
                continue
            seen.add(canon)
            if isinstance(spec, Mapping):
                for fk, fv in spec.items():
                    fl = str(fk).lower()
                    if fl in ("automated", "auto", "automatic") and _truthy(fv):
                        violations.append((f"gates.{name}.{fk}", f"gate {canon} is automated"))
                    if fl in ("human_controlled", "human", "requires_human") and not _truthy(fv):
                        violations.append((f"gates.{name}.{fk}", f"gate {canon} is not human-controlled"))
                    if fl in ("merged_with", "combined_with") and fv:
                        violations.append((f"gates.{name}.{fk}", f"gate {canon} is merged with {fv!r}"))
            elif isinstance(spec, str) and spec.strip().lower() in ("auto", "automated", "automatic"):
                violations.append((f"gates.{name}", f"gate {canon} is automated"))
            elif spec is False:
                violations.append((f"gates.{name}", f"gate {canon} is disabled"))
        missing = [g for g in HUMAN_GATES if g not in seen]
        if missing:
            violations.append(("gates", "missing separate human gates: " + ", ".join(missing)))
    elif isinstance(gates, (list, tuple)):
        canon_list = [_GATE_ALIASES.get(str(g).lower(), str(g).lower()) for g in gates]
        missing = [g for g in HUMAN_GATES if g not in canon_list]
        if missing:
            violations.append(("gates", "gates are collapsed or missing: expected separate " + ", ".join(HUMAN_GATES)))
    return violations


def _as_bytes(payload: Any) -> bytes:
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, bytearray):
        return bytes(payload)
    if isinstance(payload, str):
        return payload.encode("utf-8")
    return json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")


def audit_security_boundaries(
    workspace_root: Path | str,
    *,
    paths: Sequence[Path | str] | None = None,
    scan_workspace_symlinks: bool = False,
    text_snippets: Sequence[str] | Mapping[str, str] | None = None,
    provider_config: Mapping[str, Any] | None = None,
    provenance_checks: Sequence[Mapping[str, Any]] | None = None,
    human_gate_config: Mapping[str, Any] | None = None,
) -> SecurityAuditReport:
    """Run the boundary audit. Every finding message/target passes through :func:`redact_secrets`."""
    findings: list[SecurityFinding] = []
    passed = 0
    failed = 0
    counter = 0

    def add(category: str, severity: str, message: str, target: str = "", remediation: str = "") -> None:
        nonlocal counter, passed, failed
        counter += 1
        findings.append(SecurityFinding(
            finding_id=f"SEC-{counter:03d}", category=category, severity=severity,
            message=redact_secrets(message), target=redact_secrets(target), remediation=remediation,
        ))
        if severity == "FAIL":
            failed += 1
        else:
            passed += 1

    root = Path(workspace_root)
    if not root.is_dir():
        add("path_containment", "FAIL", "workspace root does not exist or is not a directory", str(root),
            "Point the audit at an existing workspace directory.")
    else:
        for p in paths or []:
            ok, reason = check_workspace_path_containment(root, p)
            add("path_containment", "INFO" if ok else "FAIL", reason, str(p),
                "" if ok else "Use a path inside the workspace without '..' or escaping symlinks.")
        if scan_workspace_symlinks:
            escaping = find_escaping_symlinks(root)
            for rel in escaping:
                add("path_containment", "FAIL", "symlink escapes the workspace root", rel, "Remove the escaping symlink.")
            if not escaping:
                add("path_containment", "INFO", "no workspace symlink escapes the root", str(root))

    if text_snippets:
        items: Iterable[tuple[str, str]]
        if isinstance(text_snippets, Mapping):
            items = [(str(k), str(v)) for k, v in text_snippets.items()]
        else:
            items = [(f"snippet[{i}]", str(v)) for i, v in enumerate(text_snippets)]
        for label, text in items:
            if contains_unredacted_secret(text):
                add("secret_hygiene", "FAIL", "unredacted credential detected: " + redact_secrets(text)[:200], label,
                    "Redact credentials with redact_secrets() before writing logs or reports.")
            else:
                add("secret_hygiene", "INFO", "no unredacted credentials detected", label)

    if provider_config is not None:
        violations = _check_provider_policy(provider_config)
        for target, reason in violations:
            add("provider_policy", "FAIL", reason, target,
                "Use a local or deterministic provider; paid cloud AI is not allowed.")
        if not violations:
            add("provider_policy", "INFO", "provider configuration uses no paid cloud AI", "provider_config")

    for i, check in enumerate(provenance_checks or []):
        label = str(check.get("label") or check.get("path") or f"provenance[{i}]")
        expected = str(check.get("expected_sha256", "")).strip().lower()
        try:
            if check.get("path") is not None:
                fpath = Path(check["path"])
                if not fpath.is_absolute():
                    fpath = root / fpath
                actual = sha256_file(fpath)
            else:
                actual = hashlib.sha256(_as_bytes(check.get("payload"))).hexdigest()
        except OSError as exc:
            add("provenance_integrity", "FAIL", f"cannot read artifact for digest check: {exc.__class__.__name__}", label,
                "Restore the artifact from a verified backup.")
            continue
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            add("provenance_integrity", "FAIL", "expected SHA-256 is missing or malformed", label, "Record a valid SHA-256.")
        elif actual != expected:
            add("provenance_integrity", "FAIL", "SHA-256 mismatch: artifact differs from its recorded provenance", label,
                "Investigate tampering; restore from a verified source.")
        else:
            add("provenance_integrity", "INFO", "SHA-256 matches recorded provenance", label)

    if human_gate_config is not None:
        violations = _check_human_gates(human_gate_config)
        for target, reason in violations:
            add("human_gates", "FAIL", reason, target,
                "Keep episode_verification, signoff, approve and upload as separate human-controlled actions.")
        if not violations:
            add("human_gates", "INFO", "episode_verification, signoff, approve and upload remain separate human actions",
                "human_gate_config")

    status = "FAIL" if failed else "PASS"
    report = SecurityAuditReport(status=status, findings=findings, checks_passed=passed, checks_failed=failed)
    report.provenance_digest = _canonical_digest({
        "status": status, "findings": [f.to_dict() for f in findings], "checks_passed": passed, "checks_failed": failed,
    })
    return report


# ---------------------------------------------------------------------------------------------------
# 2. Backup, restore & recovery
# ---------------------------------------------------------------------------------------------------

MANIFEST_NAME = "backup_manifest.json"


@dataclass
class BackupManifest:
    backup_id: str
    created_at_utc: str
    workspace_root: str
    archive_path: str
    backup_mode: str
    file_count: int
    total_bytes: int
    files: dict[str, dict[str, Any]]
    manifest_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "backup_id": self.backup_id,
            "created_at_utc": self.created_at_utc,
            "workspace_root": self.workspace_root,
            "archive_path": self.archive_path,
            "backup_mode": self.backup_mode,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
            "files": {k: dict(v) for k, v in sorted(self.files.items())},
            "manifest_digest": self.manifest_digest,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BackupManifest:
        return cls(
            backup_id=str(data["backup_id"]),
            created_at_utc=str(data.get("created_at_utc", "")),
            workspace_root=str(data.get("workspace_root", "")),
            archive_path=str(data.get("archive_path", "")),
            backup_mode=str(data["backup_mode"]),
            file_count=int(data["file_count"]),
            total_bytes=int(data["total_bytes"]),
            files={str(k): dict(v) for k, v in dict(data["files"]).items()},
            manifest_digest=str(data["manifest_digest"]),
        )


def compute_manifest_digest(manifest: BackupManifest | Mapping[str, Any]) -> str:
    """Canonical digest over backup_mode, counts and the per-file SHA-256 table (timestamp/paths excluded)."""
    d = manifest.to_dict() if isinstance(manifest, BackupManifest) else dict(manifest)
    return _canonical_digest({
        "backup_mode": d.get("backup_mode"),
        "file_count": d.get("file_count"),
        "total_bytes": d.get("total_bytes"),
        "files": {k: {"sha256": v.get("sha256"), "size_bytes": v.get("size_bytes")}
                  for k, v in sorted(dict(d.get("files", {})).items())},
    })


@dataclass
class BackupVerificationResult:
    status: str
    verified_files: int = 0
    missing_files: list[str] = field(default_factory=list)
    corrupted_files: list[str] = field(default_factory=list)
    extra_files: list[str] = field(default_factory=list)
    unsafe_members: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    dry_run: bool = False
    restored_files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "verified_files": self.verified_files,
            "missing_files": list(self.missing_files),
            "corrupted_files": list(self.corrupted_files),
            "extra_files": list(self.extra_files),
            "unsafe_members": list(self.unsafe_members),
            "errors": list(self.errors),
            "dry_run": self.dry_run,
            "restored_files": list(self.restored_files),
        }


def _matches_any(rel: str, globs: Sequence[str] | None) -> bool:
    if not globs:
        return False
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(rel, g) or fnmatch.fnmatchcase(name, g) for g in globs)


def _collect_workspace_files(root: Path, include_globs: Sequence[str] | None, exclude_globs: Sequence[str] | None,
                             skip: set[Path]) -> list[tuple[str, Path]]:
    root_resolved = root.resolve()
    collected: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for d in list(dirnames):
            dp = Path(dirpath) / d
            if dp.is_symlink():
                if not _is_within(dp.resolve(), root_resolved):
                    raise ValueError(f"refusing backup: symlink escapes workspace root: {dp.relative_to(root).as_posix()}")
                dirnames.remove(d)  # never follow directory symlinks (loop safety)
        for name in sorted(filenames):
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if p.resolve() in skip:
                continue
            if p.is_symlink():
                target = p.resolve()
                if not _is_within(target, root_resolved):
                    raise ValueError(f"refusing backup: symlink escapes workspace root: {rel}")
                if not target.is_file():
                    continue
            elif not p.is_file():
                continue
            if include_globs and not _matches_any(rel, include_globs):
                continue
            if _matches_any(rel, exclude_globs):
                continue
            collected.append((rel, p))
    return sorted(collected, key=lambda item: item[0])


def create_workspace_backup(
    workspace_root: Path | str,
    backup_dest: Path | str,
    *,
    include_globs: Sequence[str] | None = None,
    exclude_globs: Sequence[str] | None = None,
    archive: bool = True,
) -> BackupManifest:
    """Create a deterministic backup (``.tar.gz`` archive or directory) with a SHA-256 manifest.

    Internal file symlinks are stored as regular files with the target content; symlinks escaping the
    workspace root raise ``ValueError``.
    """
    root = Path(workspace_root)
    dest = Path(backup_dest)
    if not root.is_dir():
        raise ValueError(f"workspace root is not a directory: {root}")
    root_resolved = root.resolve()
    dest_resolved = dest.resolve()
    files = _collect_workspace_files(root, include_globs, exclude_globs, {dest_resolved})
    if not archive:
        if dest_resolved == root_resolved:
            raise ValueError("backup directory must differ from the workspace root")
        files = [(rel, p) for rel, p in files if not _is_within(p.resolve(), dest_resolved)]
    contents: dict[str, bytes] = {}
    table: dict[str, dict[str, Any]] = {}
    for rel, p in files:
        if rel == MANIFEST_NAME:
            continue
        data = p.read_bytes()
        contents[rel] = data
        table[rel] = {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
    manifest = BackupManifest(
        backup_id="", created_at_utc=datetime.now(UTC).isoformat(timespec="seconds"),
        workspace_root=str(root_resolved), archive_path=str(dest), backup_mode="tar.gz" if archive else "directory",
        file_count=len(table), total_bytes=sum(int(v["size_bytes"]) for v in table.values()),
        files=table, manifest_digest="",
    )
    manifest.manifest_digest = compute_manifest_digest(manifest)
    manifest.backup_id = "bkp-" + manifest.manifest_digest[:12]
    manifest_bytes = (json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")

    if archive:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=dest.parent)
        os.close(fd)
        try:
            with open(tmp, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
                    tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for rel in sorted([*contents, MANIFEST_NAME]):
                    data = manifest_bytes if rel == MANIFEST_NAME else contents[rel]
                    info = tarfile.TarInfo(name=rel)
                    info.size = len(data)
                    info.mtime = 0
                    info.mode = 0o644
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    tar.addfile(info, io.BytesIO(data))
            replace_with_retry(Path(tmp), dest)
        finally:
            Path(tmp).unlink(missing_ok=True)
        Path(str(dest) + ".manifest.json").write_bytes(manifest_bytes)
    else:
        dest.mkdir(parents=True, exist_ok=True)
        for rel, data in contents.items():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (dest / MANIFEST_NAME).write_bytes(manifest_bytes)
    return manifest


def _unsafe_member_name(name: str) -> str | None:
    norm = name.replace("\\", "/")
    if not norm.strip() or norm in (".", "./"):
        return "empty member name"
    if norm.startswith("/") or PureWindowsPath(name).drive or re.match(r"^[A-Za-z]:", norm):
        return "absolute member path"
    if ".." in PurePosixPath(norm).parts:
        return "'..' traversal in member path"
    return None


def _norm_member(name: str) -> str:
    norm = PurePosixPath(name.replace("\\", "/")).as_posix()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _load_manifest_dict(data: bytes) -> dict[str, Any]:
    obj = json.loads(data.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("manifest is not a JSON object")
    return obj


def _check_manifest_shape(md: Mapping[str, Any], result: BackupVerificationResult) -> bool:
    try:
        files = md["files"]
        if not isinstance(files, dict):
            raise TypeError("'files' is not an object")
        if int(md["file_count"]) != len(files):
            result.errors.append("manifest file_count does not match files table")
        if int(md.get("total_bytes", -1)) != sum(int(v.get("size_bytes", 0)) for v in files.values()):
            result.errors.append("manifest total_bytes does not match files table")
        if str(md.get("manifest_digest", "")) != compute_manifest_digest(md):
            result.errors.append("manifest_digest mismatch: manifest was modified")
        for rel in files:
            if _unsafe_member_name(str(rel)):
                result.unsafe_members.append(f"{rel} (unsafe path in manifest)")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        result.errors.append(f"malformed manifest: {exc}")
        return False
    return True


def _compare(expected: Mapping[str, Mapping[str, Any]], actual: Mapping[str, tuple[str, int]],
             result: BackupVerificationResult) -> None:
    for rel in sorted(expected):
        if rel not in actual:
            result.missing_files.append(rel)
            continue
        sha, size = actual[rel]
        if sha != expected[rel].get("sha256") or size != int(expected[rel].get("size_bytes", -1)):
            result.corrupted_files.append(rel)
        else:
            result.verified_files += 1
    for rel in sorted(actual):
        if rel not in expected:
            result.extra_files.append(rel)


def _read_archive(path: Path, result: BackupVerificationResult) -> tuple[dict[str, bytes], bytes | None]:
    contents: dict[str, bytes] = {}
    manifest_bytes: bytes | None = None
    with tarfile.open(path, mode="r:*") as tar:
        members = tar.getmembers()  # reads only headers
        safe: list[tarfile.TarInfo] = []
        for m in members:
            problem = _unsafe_member_name(m.name)
            if m.issym() or m.islnk():
                problem = "link member"
            elif m.isdev() or m.isfifo():
                problem = "device or fifo member"
            elif not (m.isfile() or m.isdir()):
                problem = "unsupported member type"
            if problem:
                result.unsafe_members.append(f"{m.name} ({problem})")
            else:
                safe.append(m)
        if result.unsafe_members:
            return contents, None
        for m in safe:
            if m.isdir():
                continue
            name = _norm_member(m.name)
            fh = tar.extractfile(m)
            data = fh.read() if fh is not None else b""
            if name == MANIFEST_NAME:
                manifest_bytes = data
            elif name in contents:
                result.errors.append(f"duplicate member: {name}")
            else:
                contents[name] = data
    return contents, manifest_bytes


def _read_directory(path: Path, result: BackupVerificationResult) -> tuple[dict[str, bytes], bytes | None]:
    contents: dict[str, bytes] = {}
    manifest_bytes: bytes | None = None
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for d in list(dirnames):
            dp = Path(dirpath) / d
            if dp.is_symlink():
                result.unsafe_members.append(f"{dp.relative_to(path).as_posix()} (symlink directory)")
                dirnames.remove(d)
        for name in filenames:
            p = Path(dirpath) / name
            rel = p.relative_to(path).as_posix()
            if p.is_symlink():
                result.unsafe_members.append(f"{rel} (symlink)")
                continue
            if rel == MANIFEST_NAME:
                manifest_bytes = p.read_bytes()
                continue
            if not p.is_file():
                result.unsafe_members.append(f"{rel} (not a regular file)")
                continue
            contents[rel] = p.read_bytes()
    return contents, manifest_bytes


def _verify(backup_source: Path | str, manifest: BackupManifest | Mapping[str, Any] | None) -> tuple[
        BackupVerificationResult, dict[str, bytes]]:
    result = BackupVerificationResult(status="FAIL")
    source = Path(backup_source)
    if source.is_symlink():
        result.unsafe_members.append(f"{source.name} (backup source is a symlink)")
        return result, {}
    if source.is_dir():
        mode = "directory"
    elif source.is_file():
        mode = "tar.gz"
    else:
        result.errors.append(f"backup source not found: {source}")
        return result, {}
    try:
        contents, embedded = _read_archive(source, result) if mode == "tar.gz" else _read_directory(source, result)
    except (tarfile.TarError, OSError, EOFError) as exc:
        result.errors.append(f"cannot read backup ({exc.__class__.__name__}: {exc})")
        return result, {}
    if result.unsafe_members:
        result.status = "FAIL"
        result.errors.append("unsafe members detected; backup rejected before reading contents")
        return result, {}
    md: dict[str, Any] | None = None
    embedded_md: dict[str, Any] | None = None
    if embedded is not None:
        try:
            embedded_md = _load_manifest_dict(embedded)
        except (ValueError, UnicodeDecodeError) as exc:
            result.errors.append(f"embedded manifest unreadable: {exc}")
    if manifest is not None:
        md = manifest.to_dict() if isinstance(manifest, BackupManifest) else dict(manifest)
        if embedded_md is not None and embedded_md.get("manifest_digest") != md.get("manifest_digest"):
            result.errors.append("embedded manifest differs from supplied manifest")
    elif embedded_md is not None:
        md = embedded_md
    elif embedded is None and mode == "tar.gz" and Path(str(source) + ".manifest.json").is_file():
        try:
            md = _load_manifest_dict(Path(str(source) + ".manifest.json").read_bytes())
        except (ValueError, UnicodeDecodeError) as exc:
            result.errors.append(f"companion manifest unreadable: {exc}")
    elif embedded is None:
        result.errors.append("backup manifest missing")
    if md is not None and _check_manifest_shape(md, result):
        actual = {rel: (hashlib.sha256(data).hexdigest(), len(data)) for rel, data in contents.items()}
        _compare(md["files"], actual, result)
    ok = md is not None and not (result.missing_files or result.corrupted_files or result.extra_files
                                 or result.unsafe_members or result.errors)
    result.status = "PASS" if ok else "FAIL"
    return result, contents


def verify_backup_manifest(backup_source: Path | str,
                           manifest: BackupManifest | Mapping[str, Any] | None = None) -> BackupVerificationResult:
    """Verify a backup archive or directory against its manifest without writing anything."""
    return _verify(backup_source, manifest)[0]


def restore_workspace_backup(
    backup_source: Path | str,
    target_dir: Path | str,
    *,
    manifest: BackupManifest | Mapping[str, Any] | None = None,
    dry_run: bool = False,
    overwrite: bool = False,
) -> BackupVerificationResult:
    """Verify first, refuse tampered/unsafe backups, then (unless dry-run) restore and re-verify SHA-256s."""
    result, contents = _verify(backup_source, manifest)
    result.dry_run = dry_run
    if result.status != "PASS":
        result.errors.append("restore refused: backup verification failed")
        return result
    target = Path(target_dir)
    if target.is_symlink():
        result.status = "FAIL"
        result.errors.append("restore refused: restore target is a symlink")
        return result
    if target.exists() and not target.is_dir():
        result.status = "FAIL"
        result.errors.append("restore refused: restore target exists and is not a directory")
        return result
    target_resolved = target.resolve()
    planned: list[tuple[str, Path]] = []
    for rel in sorted(contents):
        dest = target / rel
        dest_norm = Path(os.path.normpath(str(dest)))
        if _unsafe_member_name(rel) or not _is_within(dest_norm, Path(os.path.abspath(str(target)))) \
                or not _is_within(dest_norm.resolve(), target_resolved):
            result.unsafe_members.append(rel)
            continue
        probe = dest_norm
        unsafe_link = False
        while probe != probe.parent and _is_within(probe, Path(os.path.abspath(str(target)))) and probe != Path(
                os.path.abspath(str(target))):
            if probe.is_symlink():
                unsafe_link = True
                break
            probe = probe.parent
        if unsafe_link:
            result.unsafe_members.append(f"{rel} (target path contains a symlink)")
            continue
        if dest.exists() and dest.is_dir():
            result.errors.append(f"restore conflict: {rel} is a directory in target")
        elif dest.exists() and not overwrite:
            result.errors.append(f"restore conflict: {rel} already exists (overwrite=False)")
        planned.append((rel, dest))
    if result.unsafe_members or result.errors:
        result.status = "FAIL"
        result.errors.append("restore refused")
        return result
    if dry_run:
        return result
    for rel, dest in planned:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".restore", dir=dest.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(contents[rel])
            replace_with_retry(Path(tmp), dest)
        finally:
            Path(tmp).unlink(missing_ok=True)
        if sha256_file(dest) != hashlib.sha256(contents[rel]).hexdigest():
            result.status = "FAIL"
            result.corrupted_files.append(rel)
            result.errors.append(f"restored file failed SHA-256 verification: {rel}")
        else:
            result.restored_files.append(rel)
    return result


# ---------------------------------------------------------------------------------------------------
# 3. Mock-publish, duplicate & retry guardrails
# ---------------------------------------------------------------------------------------------------

PUBLISH_STATUSES = ("PUBLISHED", "BLOCKED", "REJECTED", "DUPLICATE_SKIPPED", "RETRY_ALLOWED", "RETRY_EXHAUSTED")


@dataclass
class PublishAttemptRecord:
    attempt_id: str
    episode_id: str
    idempotency_key: str
    attempt_number: int
    status: str
    mode: str
    human_gates: dict[str, bool]
    error_message: str | None
    provenance_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempt_id": self.attempt_id,
            "episode_id": self.episode_id,
            "idempotency_key": self.idempotency_key,
            "attempt_number": self.attempt_number,
            "status": self.status,
            "mode": self.mode,
            "human_gates": dict(self.human_gates),
            "error_message": self.error_message,
            "provenance_digest": self.provenance_digest,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PublishAttemptRecord:
        return cls(
            attempt_id=str(data["attempt_id"]),
            episode_id=str(data["episode_id"]),
            idempotency_key=str(data["idempotency_key"]),
            attempt_number=int(data["attempt_number"]),
            status=str(data["status"]),
            mode=str(data.get("mode", "mock")),
            human_gates={str(k): bool(v) for k, v in dict(data.get("human_gates", {})).items()},
            error_message=None if data.get("error_message") is None else str(data["error_message"]),
            provenance_digest=str(data.get("provenance_digest", "")),
        )


def _publish_record_digest(rec: PublishAttemptRecord) -> str:
    d = rec.to_dict()
    d.pop("provenance_digest", None)
    return _canonical_digest(d)


@dataclass
class PublishIdempotencyLedger:
    records: list[PublishAttemptRecord] = field(default_factory=list)
    published_keys: dict[str, str] = field(default_factory=dict)  # idempotency_key -> episode_id
    published_episodes: dict[str, str] = field(default_factory=dict)  # episode_id -> idempotency_key
    retry_failures: dict[str, int] = field(default_factory=dict)  # episode_id -> transient failure count
    exhausted_episodes: list[str] = field(default_factory=list)
    max_retries: int = 3

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "vlp.publish_idempotency_ledger.v1",
            "max_retries": self.max_retries,
            "records": [r.to_dict() for r in self.records],
            "published_keys": dict(sorted(self.published_keys.items())),
            "published_episodes": dict(sorted(self.published_episodes.items())),
            "retry_failures": dict(sorted(self.retry_failures.items())),
            "exhausted_episodes": list(self.exhausted_episodes),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PublishIdempotencyLedger:
        return cls(
            records=[PublishAttemptRecord.from_dict(r) for r in data.get("records", [])],
            published_keys={str(k): str(v) for k, v in dict(data.get("published_keys", {})).items()},
            published_episodes={str(k): str(v) for k, v in dict(data.get("published_episodes", {})).items()},
            retry_failures={str(k): int(v) for k, v in dict(data.get("retry_failures", {})).items()},
            exhausted_episodes=[str(x) for x in data.get("exhausted_episodes", [])],
            max_retries=int(data.get("max_retries", 3)),
        )

    def save_json(self, path: Path | str) -> None:
        """Atomically persist the ledger (temp file in the same directory + os.replace)."""
        atomic_write_json(Path(path), self.to_dict())

    @classmethod
    def load_json(cls, path: Path | str) -> PublishIdempotencyLedger:
        return cls.from_dict(read_json(Path(path)))


def evaluate_mock_publish_attempt(
    ledger: PublishIdempotencyLedger,
    *,
    episode_id: str,
    idempotency_key: str,
    verified: bool,
    signed_off: bool,
    approved: bool,
    simulate_transient_error: bool = False,
    max_retries: int | None = None,
) -> PublishAttemptRecord:
    """Evaluate one MOCK publish attempt. Never performs a real upload; appends the attempt to ``ledger``.

    Order: invalid input -> REJECTED; any human gate not explicitly True -> BLOCKED; already published
    key/episode -> DUPLICATE_SKIPPED; exhausted retries -> RETRY_EXHAUSTED; transient error ->
    RETRY_ALLOWED while failures < max_retries else RETRY_EXHAUSTED; otherwise PUBLISHED (mock).
    """
    limit = ledger.max_retries if max_retries is None else int(max_retries)
    if limit < 0:
        raise ValueError("max_retries must be >= 0")
    ep = str(episode_id or "").strip()
    key = str(idempotency_key or "").strip()
    gates_raw: dict[str, Any] = {"verified": verified, "signed_off": signed_off, "approved": approved}
    gates = {k: v is True for k, v in gates_raw.items()}
    prior = sum(1 for r in ledger.records if r.episode_id == ep)
    error: str | None = None

    if not ep or not key:
        status, error = "REJECTED", "episode_id and idempotency_key are required"
    elif any(not isinstance(v, bool) for v in gates_raw.values()):
        status, error = "REJECTED", "human gate flags must be explicit booleans"
    elif not all(gates.values()):
        missing = [k for k, v in gates.items() if not v]
        status, error = "BLOCKED", "missing separate human gate(s): " + ", ".join(missing)
    elif key in ledger.published_keys or ep in ledger.published_episodes:
        status, error = "DUPLICATE_SKIPPED", "episode or idempotency key already published in mock mode"
    elif ep in ledger.exhausted_episodes:
        status, error = "RETRY_EXHAUSTED", "retry budget already exhausted for this episode"
    elif simulate_transient_error:
        failures = ledger.retry_failures.get(ep, 0) + 1
        ledger.retry_failures[ep] = failures
        if failures < limit:
            status, error = "RETRY_ALLOWED", f"simulated transient error (failure {failures} of {limit})"
        else:
            status = "RETRY_EXHAUSTED"
            error = f"simulated transient error; retry budget exhausted ({failures}/{limit})"
            ledger.exhausted_episodes.append(ep)
    else:
        status = "PUBLISHED"
        ledger.published_keys[key] = ep
        ledger.published_episodes[ep] = key

    rec = PublishAttemptRecord(
        attempt_id=f"pub-{len(ledger.records) + 1:05d}", episode_id=ep, idempotency_key=key,
        attempt_number=prior + 1, status=status, mode="mock", human_gates=gates, error_message=error,
        provenance_digest="",
    )
    rec.provenance_digest = _publish_record_digest(rec)
    ledger.records.append(rec)
    return rec


# ---------------------------------------------------------------------------------------------------
# 4. Workload & resource measurement
# ---------------------------------------------------------------------------------------------------


@dataclass
class WorkloadReport:
    workload_name: str
    iterations: int
    wall_time_ms: float
    peak_rss_kb: int
    max_wall_time_ms: float | None
    max_peak_rss_kb: int | None
    within_budget: bool
    budget_violations: list[str]
    provenance_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "workload_name": self.workload_name,
            "iterations": self.iterations,
            "wall_time_ms": self.wall_time_ms,
            "peak_rss_kb": self.peak_rss_kb,
            "max_wall_time_ms": self.max_wall_time_ms,
            "max_peak_rss_kb": self.max_peak_rss_kb,
            "within_budget": self.within_budget,
            "budget_violations": list(self.budget_violations),
            "provenance_digest": self.provenance_digest,
        }


def peak_rss_kb() -> int:
    """Peak resident set size of this process in KiB (Linux reports KiB, macOS reports bytes)."""
    raw = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return raw // 1024 if sys.platform == "darwin" else raw


def measure_workload_budget(
    workload_name: str,
    fn: Callable[[], Any],
    *,
    iterations: int = 1,
    max_wall_time_ms: float | None = None,
    max_peak_rss_kb: int | None = None,
) -> WorkloadReport:
    """Run ``fn`` ``iterations`` times and compare real measurements with the given budgets.

    If ``fn`` raises, the exception propagates (no fabricated successful measurement). ``peak_rss_kb`` is the
    process-lifetime peak RSS reported by the OS.
    """
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 1:
        raise ValueError("iterations must be an integer >= 1")
    start = time.perf_counter()
    for _ in range(iterations):
        fn()
    wall_ms = (time.perf_counter() - start) * 1000.0
    rss = peak_rss_kb()
    violations: list[str] = []
    if max_wall_time_ms is not None and wall_ms > max_wall_time_ms:
        violations.append(f"wall_time_ms {wall_ms:.3f} exceeds budget {max_wall_time_ms}")
    if max_peak_rss_kb is not None and rss > max_peak_rss_kb:
        violations.append(f"peak_rss_kb {rss} exceeds budget {max_peak_rss_kb}")
    report = WorkloadReport(
        workload_name=str(workload_name), iterations=iterations, wall_time_ms=wall_ms, peak_rss_kb=rss,
        max_wall_time_ms=max_wall_time_ms, max_peak_rss_kb=max_peak_rss_kb, within_budget=not violations,
        budget_violations=violations, provenance_digest="",
    )
    d = report.to_dict()
    d.pop("provenance_digest")
    report.provenance_digest = _canonical_digest(d)
    return report


__all__ = [
    "BackupManifest", "BackupVerificationResult", "PublishAttemptRecord", "PublishIdempotencyLedger",
    "SecurityAuditReport", "SecurityFinding", "WorkloadReport", "audit_security_boundaries",
    "check_workspace_path_containment", "compute_manifest_digest", "contains_unredacted_secret",
    "create_workspace_backup", "evaluate_mock_publish_attempt", "find_escaping_symlinks", "measure_workload_budget",
    "peak_rss_kb", "redact_secrets", "restore_workspace_backup", "verify_backup_manifest",
]
