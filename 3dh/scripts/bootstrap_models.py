from __future__ import annotations

import argparse
import json
from pathlib import Path

from threedh.model_bootstrap import (
    install_triposf,
    install_triposg,
    install_triposplat,
    status,
)


def main() -> int:
    p = argparse.ArgumentParser(description="Install official 3DH model weights")
    p.add_argument("--vendor-root", type=Path, default=Path(".3dh/vendor"))
    p.add_argument(
        "--only",
        action="append",
        choices=["triposg", "triposplat", "triposf"],
        help="install only selected model family; repeat as needed",
    )
    p.add_argument("--status", action="store_true")
    args = p.parse_args()

    if args.status:
        report = status(args.vendor_root)
        print(json.dumps(report, indent=2))
        return 0 if all(item["ok"] for item in report.values()) else 2

    selected = set(args.only or ("triposg", "triposplat", "triposf"))
    installers = {
        "triposg": install_triposg,
        "triposplat": install_triposplat,
        "triposf": install_triposf,
    }

    for name in ("triposg", "triposplat", "triposf"):
        if name not in selected:
            continue
        path = installers[name](args.vendor_root)
        print(f"3DH_MODEL_OK {name} {path}")

    report = status(args.vendor_root)
    print(json.dumps(report, indent=2))
    return 0 if all(report[name]["ok"] for name in selected) else 3


if __name__ == "__main__":
    raise SystemExit(main())
