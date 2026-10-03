from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from threedh.backends.process import python_for_backend
from threedh.provenance import audit_all


def _command_version(command: str, args: list[str]) -> str | None:
    path = shutil.which(command) if os.path.sep not in command else command
    if not path:
        return None
    try:
        result = subprocess.run(
            [path, *args],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=20,
            check=False,
        )
        line = result.stdout.strip().splitlines()
        return line[0][:300] if line else path
    except Exception:
        return None


def _cuda_status() -> dict:
    status = {
        "nvidia_smi": _command_version(
            "nvidia-smi",
            [
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader",
            ],
        ),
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


def _backend_python_status(name: str) -> dict:
    executable = python_for_backend(name)
    script = (
        "import json,sys;"
        "d={'python':sys.version.split()[0],'executable':sys.executable};"
        "\ntry:\n import torch;"
        "\n d.update(torch_installed=True,cuda=bool(torch.cuda.is_available()),"
        "torch_cuda=torch.version.cuda);"
        "\nexcept Exception as e:\n d.update(torch_installed=False,cuda=False,error=str(e));"
        "\nprint(json.dumps(d))"
    )
    try:
        proc = subprocess.run(
            [executable, "-c", script],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=30,
            check=False,
        )
        lines = [line for line in proc.stdout.splitlines() if line.strip()]
        payload = json.loads(lines[-1]) if lines else {}
        return {
            "name": name,
            "configured_executable": executable,
            "ok": proc.returncode == 0,
            **payload,
        }
    except Exception as exc:
        return {
            "name": name,
            "configured_executable": executable,
            "ok": False,
            "error": str(exc),
        }


def doctor(vendor_root: Path, lock_path: Path) -> tuple[dict, bool]:
    source_status = audit_all(lock_path, vendor_root)
    cuda = _cuda_status()
    backend_envs = {
        name: _backend_python_status(name)
        for name in ("triposg", "trellis", "triposf")
    }
    report = {
        "python": sys.version.split()[0],
        "git": _command_version("git", ["--version"]),
        "blender": _command_version("blender", ["--version"]),
        "cuda": cuda,
        "backend_envs": backend_envs,
        "sources": [asdict(x) for x in source_status],
    }

    source_ok = all(x.ok for x in source_status)
    tools_ok = report["git"] is not None and report["blender"] is not None
    env_ok = all(
        env.get("ok") and env.get("torch_installed") and env.get("cuda")
        for env in backend_envs.values()
    )
    gpu_ok = bool(cuda["torch_cuda_available"]) or env_ok
    ready = source_ok and tools_ok and gpu_ok and env_ok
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
            "core_cuda="
            + ("OK" if cuda["torch_cuda_available"] else "MISSING")
            + f" gpu={cuda.get('gpu_name') or '-'}"
        )
        for name, env in report["backend_envs"].items():
            print(
                f"backend_env={name} ok={int(bool(env.get('ok')))} "
                f"cuda={int(bool(env.get('cuda')))} "
                f"python={env.get('configured_executable')}"
            )
        for source in report["sources"]:
            print(
                f"source={source['name']} ok={int(source['ok'])} "
                f"{source['message']}"
            )
    return 0 if ready else 2


if __name__ == "__main__":
    raise SystemExit(main())
