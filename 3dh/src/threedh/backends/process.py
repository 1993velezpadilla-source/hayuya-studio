from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .base import BackendError


def python_for_backend(name: str) -> str:
    key = "3DH_PYTHON_" + "".join(
        c if c.isalnum() else "_" for c in name.upper()
    )
    return os.environ.get(key) or sys.executable


def run_checked(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: int = 60 * 60,
) -> str:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=merged,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        tail = proc.stdout[-6000:]
        raise BackendError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n{tail}"
        )
    return proc.stdout
