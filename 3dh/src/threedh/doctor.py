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


def _backend_import_probe(name: str, root: Path) -> dict:
    executable = python_for_backend(name)
    imports = {
        "triposg": (
            "import torch,pymeshlab,diffusers,transformers,huggingface_hub;"
            "import triposg;"
            "print('3DH_IMPORT_OK')"
        ),
        "trellis": (
            "import torch;"
            "import trellis;"
            "from trellis.pipelines import TrellisImageTo3DPipeline;"
            "print('3DH_IMPORT_OK')"
        ),
        "triposf": (
            "import torch,open3d,safetensors,omegaconf;"
            "import triposf;"
            "print('3DH_IMPORT_OK')"
        ),
    }
    script = (
        "import sys;"
        f"sys.path.insert(0,{str(root)!r});"
        + imports[name]
    )
    try:
        proc = subprocess.run(
            [executable, "-c", script],
            cwd=str(root),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=90,
            check=False,
        )
        return {
            "imports_ok": proc.returncode == 0
            and "3DH_IMPORT_OK" in proc.stdout,
            "import_log_tail": proc.stdout[-1600:],
        }
    except Exception as exc:
        return {
            "imports_ok": False,
            "import_log_tail": str(exc),
        }


def _triposf_weight_status(root: Path) -> dict:
    config = root / "configs" / "TripoSFVAE_1024.yaml"
    if not config.is_file():
        return {
            "weights_ok": False,
            "weight_path": None,
            "weight_reason": "1024 config missing",
        }
    weight_rel = None
    for line in config.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("weight:"):
            weight_rel = line.split(":", 1)[1].strip()
            break
    if not weight_rel:
        return {
            "weights_ok": False,
            "weight_path": None,
            "weight_reason": "weight entry missing from 1024 config",
        }
    path = root / weight_rel
    return {
        "weights_ok": path.is_file(),
        "weight_path": str(path),
        "weight_reason": "ok" if path.is_file() else "checkpoint missing",
    }


def doctor(vendor_root: Path, lock_path: Path) -> tuple[dict, bool]:
    source_status = audit_all(lock_path, vendor_root)
    cuda = _cuda_status()
    roots = {
        "triposg": vendor_root / "TripoSG",
        "trellis": vendor_root / "TRELLIS",
        "triposf": vendor_root / "TripoSF",
    }
    backend_envs = {}
    for name, root in roots.items():
        env = _backend_python_status(name)
        env.update(_backend_import_probe(name, root))
        if name == "triposf":
            env.update(_triposf_weight_status(root))
        else:
            env["weights_ok"] = True
            env["weight_reason"] = "downloaded/cached by upstream runtime"
        backend_envs[name] = env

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
        env.get("ok")
        and env.get("torch_installed")
        and env.get("cuda")
        and env.get("imports_ok")
        and env.get("weights_ok")
        for env in backend_envs.values()
    )
    gpu_ok = bool(cuda["torch_cuda_available"]) or any(
        env.get("cuda") for env in backend_envs.values()
    )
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
                f"backend_env={name} "
                f"runtime={int(bool(env.get('ok')))} "
                f"cuda={int(bool(env.get('cuda')))} "
                f"imports={int(bool(env.get('imports_ok')))} "
                f"weights={int(bool(env.get('weights_ok')))} "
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
