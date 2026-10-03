from __future__ import annotations

import argparse
import json
from pathlib import Path

from threedh.quality import inspect_mesh


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    args = p.parse_args()

    root = args.root
    render_dir = root / "renders"
    rerender_dir = root / "rerenders"

    payload = json.loads((render_dir / "views.json").read_text(encoding="utf-8"))
    assert payload["total_views"] == 8
    assert len(payload["views"]) == 8
    assert len(list(render_dir.glob("view-*.png"))) == 8
    assert len(list(render_dir.glob("normal-*.png"))) == 8
    assert len(list(render_dir.glob("depth-*.png"))) == 8

    assert len(list(rerender_dir.glob("view-*.png"))) == 4
    assert (root / "baked.glb").is_file()
    for name in ("basecolor.png", "normal.png", "roughness.png", "metallic.png"):
        path = root / "pbr" / name
        assert path.is_file()
        assert path.stat().st_size > 64

    metrics = inspect_mesh(root / "baked.glb")
    assert metrics.vertices > 0
    assert metrics.faces > 0
    assert metrics.has_uv
    assert metrics.material_count >= 1

    print(
        "3DH_BLENDER_SMOKE_OK "
        f"faces={metrics.faces} uv={int(metrics.has_uv)} "
        f"materials={metrics.material_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
