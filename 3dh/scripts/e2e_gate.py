from __future__ import annotations

import argparse
import json
from pathlib import Path

from threedh.doctor import doctor
from threedh.e2e import evaluate_aaa_gate
from threedh.models import GenerationRequest
from threedh.pipeline import ThreeDHEngine


def main() -> int:
    p = argparse.ArgumentParser(description="Run the 3DH CUDA AAA E2E gate")
    p.add_argument("images", nargs="+", type=Path)
    p.add_argument("--out", type=Path, default=Path("3dh-e2e-output"))
    p.add_argument("--vendor-root", type=Path, default=Path(".3dh/vendor"))
    p.add_argument(
        "--lock",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "sources.lock.json",
    )
    p.add_argument("--min-score", type=float, default=62.0)
    p.add_argument("--min-visual-score", type=float, default=45.0)
    p.add_argument("--min-geometry-score", type=float, default=55.0)
    p.add_argument(
        "--require-pbr-channel",
        action="append",
        dest="pbr",
        default=None,
    )
    p.add_argument("--skip-doctor", action="store_true")
    p.add_argument("--no-resume", action="store_true")
    args = p.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    report_path = args.out / "3dh-e2e-report.json"

    if not args.skip_doctor:
        doctor_report, ready = doctor(args.vendor_root, args.lock)
        if not ready:
            report = {
                "passed": False,
                "stage": "doctor",
                "reasons": ["3dh-doctor is not ready for GPU E2E"],
                "doctor": doctor_report,
            }
            report_path.write_text(
                json.dumps(report, indent=2),
                encoding="utf-8",
            )
            print(json.dumps(report, indent=2))
            return 2

    request = GenerationRequest(
        images=args.images,
        output_dir=args.out,
        mode="quality",
        target_faces=-1,
        texture_size=4096,
        refine_resolution=1024,
        enable_refine=True,
        resume=not args.no_resume,
    )
    result = ThreeDHEngine(args.vendor_root).generate(request)
    required = tuple(
        args.pbr
        or ("base_color", "normal", "metallic_roughness")
    )
    gate = evaluate_aaa_gate(
        result.selected,
        min_score=args.min_score,
        min_visual_score=args.min_visual_score,
        min_geometry_score=args.min_geometry_score,
        require_texture=True,
        require_gaussian_oracle=True,
        required_pbr_channels=required,
    )
    gate.update(
        {
            "stage": "final",
            "final_mesh": str(result.final_mesh),
            "manifest": str(result.manifest),
            "required_pbr_channels": list(required),
        }
    )
    report_path.write_text(json.dumps(gate, indent=2), encoding="utf-8")
    print(json.dumps(gate, indent=2))
    return 0 if gate["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
