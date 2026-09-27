#!/usr/bin/env python3
import argparse
import json
from pathlib import Path

KEYS = [
    "file_bytes", "mesh_count", "primitive_count", "vertex_count_sum",
    "triangle_count_estimate", "material_count", "texture_count", "image_count",
    "skin_count", "joint_count_sum", "animation_count",
    "animation_channel_count", "morph_target_count"
]

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def pct(a, b):
    if not a:
        return None
    return (b - a) / a * 100.0

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("baseline")
    ap.add_argument("candidate")
    ap.add_argument("--out", default="comparison.json")
    args=ap.parse_args()

    a=load(args.baseline)
    b=load(args.candidate)
    rows={}
    for key in KEYS:
        av=a.get(key,0) or 0
        bv=b.get(key,0) or 0
        rows[key]={
            "hayuya": av,
            "tripo": bv,
            "delta": bv-av,
            "delta_percent": pct(av,bv)
        }

    a_pbr=a.get("pbr_texture_slots_used",{})
    b_pbr=b.get("pbr_texture_slots_used",{})
    pbr={}
    for key in sorted(set(a_pbr)|set(b_pbr)):
        pbr[key]={"hayuya":a_pbr.get(key,0),"tripo":b_pbr.get(key,0)}

    result={
        "baseline_file": a.get("file"),
        "candidate_file": b.get("file"),
        "metrics": rows,
        "pbr_slots": pbr,
        "hayuya_uv_sets": a.get("uv_sets",[]),
        "tripo_uv_sets": b.get("uv_sets",[]),
        "hayuya_extensions": a.get("extensions_used",[]),
        "tripo_extensions": b.get("extensions_used",[]),
        "hayuya_max_texture": a.get("max_texture_dimensions"),
        "tripo_max_texture": b.get("max_texture_dimensions")
    }

    Path(args.out).write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
