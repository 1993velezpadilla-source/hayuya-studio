from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


@dataclass(slots=True)
class SourceStatus:
    name: str
    expected_commit: str
    actual_commit: str | None
    expected_repo: str
    actual_repo: str | None
    license_file_present: bool
    ok: bool
    message: str


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", *args],
        cwd=root,
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def _normalize_repo(url: str) -> str:
    value = url.strip().removesuffix(".git")
    if value.startswith("git@github.com:"):
        value = "https://github.com/" + value.split(":", 1)[1]
    parsed = urlparse(value)
    if parsed.scheme and parsed.netloc:
        value = f"{parsed.netloc.lower()}{parsed.path}".rstrip("/")
    return value.lower()


def audit_source(name: str, spec: dict, vendor_root: Path, dirname: str) -> SourceStatus:
    root = vendor_root / dirname
    if not root.is_dir():
        return SourceStatus(
            name=name,
            expected_commit=spec["commit"],
            actual_commit=None,
            expected_repo=spec["repo"],
            actual_repo=None,
            license_file_present=False,
            ok=False,
            message="not installed",
        )

    try:
        actual_commit = _git(root, "rev-parse", "HEAD")
        actual_repo = _git(root, "remote", "get-url", "origin")
    except Exception as exc:
        return SourceStatus(
            name=name,
            expected_commit=spec["commit"],
            actual_commit=None,
            expected_repo=spec["repo"],
            actual_repo=None,
            license_file_present=False,
            ok=False,
            message=f"git audit failed: {exc}",
        )

    license_candidates = spec.get("license_files", ["LICENSE", "LICENSE.md", "LICENSE.txt"])
    license_present = any((root / p).is_file() for p in license_candidates)
    commit_ok = actual_commit == spec["commit"]
    repo_ok = _normalize_repo(actual_repo) == _normalize_repo(spec["repo"])
    ok = commit_ok and repo_ok and license_present

    failures = []
    if not commit_ok:
        failures.append("commit mismatch")
    if not repo_ok:
        failures.append("origin mismatch")
    if not license_present:
        failures.append("license file missing")
    return SourceStatus(
        name=name,
        expected_commit=spec["commit"],
        actual_commit=actual_commit,
        expected_repo=spec["repo"],
        actual_repo=actual_repo,
        license_file_present=license_present,
        ok=ok,
        message="ok" if ok else ", ".join(failures),
    )


def audit_all(lock_path: Path, vendor_root: Path) -> list[SourceStatus]:
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    names = {
        "triposg": "TripoSG",
        "triposf": "TripoSF",
        "trellis": "TRELLIS",
        "triposplat": "TripoSplat",
    }
    return [
        audit_source(name, spec, vendor_root, names[name])
        for name, spec in lock["sources"].items()
    ]
