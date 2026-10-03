from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from threedh.provenance import audit_all


def _command_version(command: str, args: list[str]) -> str | None:
    path = shutil.which(command)
    if not path:
        return None
    try:
        result = subprocess.run(
            [path, *args],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
            check=False,
        )
        line = result.stdout.strip().splitlines()
        return line[0][:300] if line else path
    except Exception:
        return path


def _cuda_status() -> dict:
    status = {
        "nvidia_smi": _command_version("nvidia-smi", ["--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"]),
        "torch_installed": importlib.util.find_spec("torch") is not None,
        "torch_cuda_available": False,
        "torch_cuda_version": None,
        "gpu_name": None,
        "gpu_memory_bytes": None,
    }
    if not status["torch_installed"]:
        return status
    try:
        import torch

        status["torch_cuda_available"] = bool(torch.cuda.is_available())
        status["torch_cuda_version"] = torch.version.cuda
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            status["gpu_name"] = props.name
            status["gpu_memory_bytes"] = int(props.total_memory)
    except Exception as exc:
        status["torch_error"] = str(exc)
    return status


def doctor(vendor_root: Path, lock_path: Path) -> tuple[dict, bool]:
    source_status = audit_all(lock_path, vendor_root)
    cuda = _cuda_status()
    report = {
        "python": sys.version.split()[0],
        "git": _command_version("git", ["--version"]),
        "blender": _command_version("blender", ["--version"]),
        "cuda": cuda,
        "sources": [asdict(x) for x in source_status],
    }

    source_ok = all(x.ok for x in source_status)
    tools_ok = report["git"] is not None and report["blender"] is not None
    gpu_ok = bool(cuda["torch_cuda_available"])
    ready = source_ok and tools_ok and gpu_ok
    report["ready_for_gpu_e2e"] = ready
    return report, ready


def main() -> int:
    p = argparse.ArgumentParser(prog="3dh-doctor")
    p.add_argument("--vendor-root", type=Path, default=Path(".3dh/vendor"))
    p.add_argument(
        "--lock",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "sources.lock.json",
    )
    p.add_argument("--json", action="store_true")
    args = p.parse_args()

    report, ready = doctor(args.vendor_root, args.lock)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"3DH_DOCTOR ready_for_gpu_e2e={int(ready)}")
        print(f"python={report['python']} git={report['git'] or 'MISSING'}")
        print(f"blender={report['blender'] or 'MISSING'}")
        cuda = report["cuda"]
        print(
            "cuda="
            + ("OK" if cuda["torch_cuda_available"] else "MISSING")
            + f" gpu={cuda.get('gpu_name') or '-'}"
        )
        for source in report["sources"]:
            print(f"source={source['name']} ok={int(source['ok'])} {source['message']}")
    return 0 if ready else 2


if __name__ == "__main__":
    raise SystemExit(main())
