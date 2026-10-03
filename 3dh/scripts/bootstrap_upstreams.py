from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    subprocess.run(cmd, cwd=cwd, check=True)


def git_text(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def main() -> int:
    p = argparse.ArgumentParser(description="Install pinned, licensed 3DH upstream engines")
    p.add_argument("--vendor-root", type=Path, default=Path(".3dh/vendor"))
    p.add_argument(
        "--lock",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "sources.lock.json",
    )
    args = p.parse_args()

    lock = json.loads(args.lock.read_text(encoding="utf-8"))
    args.vendor_root.mkdir(parents=True, exist_ok=True)
    names = {
        "triposg": "TripoSG",
        "triposf": "TripoSF",
        "trellis": "TRELLIS",
        "triposplat": "TripoSplat",
    }

    for key, spec in lock["sources"].items():
        dst = args.vendor_root / names[key]
        if not dst.exists():
            run(["git", "clone", "--filter=blob:none", spec["repo"], str(dst)])
        run(["git", "fetch", "origin", spec["commit"]], cwd=dst)
        run(["git", "checkout", "--detach", spec["commit"]], cwd=dst)

        actual = git_text(dst, "rev-parse", "HEAD")
        if actual != spec["commit"]:
            raise RuntimeError(f"pin mismatch for {key}: {actual} != {spec['commit']}")

        license_files = spec.get("license_files", ["LICENSE", "LICENSE.md", "LICENSE.txt"])
        present = [name for name in license_files if (dst / name).is_file()]
        if not present:
            raise RuntimeError(
                f"license gate failed for {key}: none of {license_files} exists at pinned commit"
            )

        print(
            f"3DH_SOURCE_OK {key} {actual} "
            f"license={spec['license']} license_file={present[0]}"
        )

    print(
        "Code pins installed and license-file gate passed. "
        "Install each upstream's Python/CUDA dependencies and model weights separately."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
