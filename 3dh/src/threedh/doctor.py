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
from threedh.model_bootstrap import status as model_status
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
        lines = result.stdout.strip().splitlines()
        return lines[0][:300] if lines else path
    except Exception:
        return None


def _blender_python_status() -> dict:
    blender = shutil.which("blender")
    if not blender:
        return {"ok": False, "error": "blender not found"}
    expr = (
        "import bpy,numpy;"
        "print('3DH_BLENDER_PY_OK', bpy.app.version_string, numpy.__version__)"
    )
    try:
        proc = subprocess.run(
            [
                blender,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python-expr",
                expr,
            ],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=45,
            check=False,
        )
        return {
            "ok": proc.returncode == 0 and "3DH_BLENDER_PY_OK" in proc.stdout,
            "log_tail": proc.stdout[-1800:],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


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
    script = """import json, sys
result = {"python": sys.version.split()[0], "executable": sys.executable}
try:
    import torch
    result.update(
        torch_installed=True,
        cuda=bool(torch.cuda.is_available()),
        torch_cuda=torch.version.cuda,
    )
except Exception as exc:
    result.update(torch_installed=False, cuda=False, error=str(exc))
print(json.dumps(result))
"""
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


def _backend_import_probe(name: str, roots: dict[str, Path]) -> dict:
    executable = python_for_backend(name)
    setup = ""
    imports = ""

    if name == "triposg":
        setup = (
            f"sys.path.insert(0, {str(roots['triposg'])!r});"
            f"sys.path.insert(0, {str(roots['triposplat'])!r});"
        )
        imports = (
            "import torch,pymeshlab,diffusers,transformers,huggingface_hub;"
            "import triposg;"
            "from model import BiRefNet;"
        )
    elif name == "trellis":
        setup = f"sys.path.insert(0, {str(roots['trellis'])!r});"
        imports = (
            "import torch;"
            "import trellis;"
            "from trellis.pipelines import TrellisImageTo3DPipeline;"
        )
    elif name == "triposf":
        setup = f"sys.path.insert(0, {str(roots['triposf'])!r});"
        imports = (
            "import torch,open3d,safetensors,omegaconf;"
            "import triposf;"
        )
    elif name == "triposplat":
        setup = f"sys.path.insert(0, {str(roots['triposplat'])!r});"
        imports = (
            "import torch,torchvision,numpy,safetensors;"
            "from model import BiRefNet;"
            "from triposplat import TripoSplatPipeline;"
        )
    else:
        return {"imports_ok": False, "import_log_tail": "unknown backend"}

    script = f"import sys;{setup}{imports}print('3DH_IMPORT_OK')"
    try:
        proc = subprocess.run(
            [executable, "-c", script],
            cwd=str(roots[name]),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=120,
            check=False,
        )
        return {
            "imports_ok": (
                proc.returncode == 0 and "3DH_IMPORT_OK" in proc.stdout
            ),
            "import_log_tail": proc.stdout[-2000:],
        }
    except Exception as exc:
        return {"imports_ok": False, "import_log_tail": str(exc)}


def doctor(vendor_root: Path, lock_path: Path) -> tuple[dict, bool]:
    vendor_root = Path(vendor_root)
    source_status = audit_all(lock_path, vendor_root)
    weights = model_status(vendor_root)
    cuda = _cuda_status()

    roots = {
        "triposg": vendor_root / "TripoSG",
        "trellis": vendor_root / "TRELLIS",
        "triposf": vendor_root / "TripoSF",
        "triposplat": vendor_root / "TripoSplat",
    }

    backend_envs = {}
    for name in ("triposg", "trellis", "triposf", "triposplat"):
        env = _backend_python_status(name)
        env.update(_backend_import_probe(name, roots))
        if name in weights:
            env["weights_ok"] = bool(weights[name]["ok"])
            env["weight_paths"] = weights[name]["paths"]
        elif name == "trellis":
            env["weights_ok"] = True
            env["weight_paths"] = [
                "microsoft/TRELLIS-image-large (upstream cache/from_pretrained)"
            ]
        backend_envs[name] = env

    blender_python = _blender_python_status()
    report = {
        "python": sys.version.split()[0],
        "git": _command_version("git", ["--version"]),
        "blender": _command_version("blender", ["--version"]),
        "blender_python": blender_python,
        "cuda": cuda,
        "model_weights": weights,
        "backend_envs": backend_envs,
        "sources": [asdict(item) for item in source_status],
    }

    source_ok = all(item.ok for item in source_status)
    tools_ok = (
        report["git"] is not None
        and report["blender"] is not None
        and bool(blender_python.get("ok"))
    )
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
        print(
            f"blender={report['blender'] or 'MISSING'} "
            f"python_stack={int(bool(report['blender_python'].get('ok')))}"
        )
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
