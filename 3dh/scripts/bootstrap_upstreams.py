from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> int:
    p = argparse.ArgumentParser(description="Install pinned, licensed 3DH upstream engines")
    p.add_argument("--vendor-root", type=Path, default=Path(".3dh/vendor"))
    p.add_argument("--lock", type=Path, default=Path(__file__).resolve().parents[1] / "sources.lock.json")
    args = p.parse_args()

    lock = json.loads(args.lock.read_text(encoding="utf-8"))
    args.vendor_root.mkdir(parents=True, exist_ok=True)
    names = {"triposg": "TripoSG", "triposf": "TripoSF", "trellis": "TRELLIS"}

    for key, spec in lock["sources"].items():
        dst = args.vendor_root / names[key]
        if not dst.exists():
            run(["git", "clone", "--filter=blob:none", spec["repo"], str(dst)])
        run(["git", "fetch", "origin", spec["commit"]], cwd=dst)
        run(["git", "checkout", "--detach", spec["commit"]], cwd=dst)
        actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dst, text=True).strip()
        if actual != spec["commit"]:
            raise RuntimeError(f"pin mismatch for {key}: {actual} != {spec['commit']}")
        print(f"3DH_SOURCE_OK {key} {actual} license={spec['license']}")

    print("Code pins installed. Install each upstream's Python/CUDA dependencies and model weights separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
