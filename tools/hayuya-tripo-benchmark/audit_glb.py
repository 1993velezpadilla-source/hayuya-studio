#!/usr/bin/env python3
import argparse
import json
import pathlib
import struct
import sys

GLB_MAGIC = 0x46546C67
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942

COMPONENT_SIZE = {
    5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4
}
TYPE_COMPONENTS = {
    "SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4,
    "MAT2": 4, "MAT3": 9, "MAT4": 16
}


def read_glb(path):
    raw = pathlib.Path(path).read_bytes()
    if len(raw) < 12:
        raise ValueError("File too small to be GLB")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise ValueError("Not a GLB file")
    if total_len != len(raw):
        raise ValueError(f"GLB length mismatch: header={total_len} actual={len(raw)}")

    offset = 12
    chunks = []
    while offset + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        chunk = raw[offset:offset + chunk_len]
        chunks.append((chunk_type, chunk))
        offset += chunk_len

    json_chunks = [c for t, c in chunks if t == JSON_CHUNK]
    if not json_chunks:
        raise ValueError("GLB has no JSON chunk")
    doc = json.loads(json_chunks[0].rstrip(b"\x00 \t\r\n").decode("utf-8"))
    bin_chunks = [c for t, c in chunks if t == BIN_CHUNK]
    binary = bin_chunks[0] if bin_chunks else b""
    return doc, binary, len(raw)


def accessor_count(doc, idx):
    try:
        return int(doc.get("accessors", [])[idx].get("count", 0))
    except Exception:
        return 0


def primitive_triangles(doc, primitive):
    mode = primitive.get("mode", 4)
    if "indices" in primitive:
        count = accessor_count(doc, primitive["indices"])
    else:
        pos = primitive.get("attributes", {}).get("POSITION")
        count = accessor_count(doc, pos) if pos is not None else 0

    if mode == 4:
        return count // 3
    if mode in (5, 6):
        return max(0, count - 2)
    return 0


def image_info(doc, binary, image):
    out = {
        "name": image.get("name"),
        "mimeType": image.get("mimeType"),
        "uri": image.get("uri"),
        "bufferView": image.get("bufferView")
    }

    data = None
    if "bufferView" in image:
        try:
            bv = doc["bufferViews"][image["bufferView"]]
            start = int(bv.get("byteOffset", 0))
            length = int(bv.get("byteLength", 0))
            data = binary[start:start + length]
            out["bytes"] = len(data)
        except Exception:
            pass

    if data:
        if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            out.update({"format": "png", "width": w, "height": h})
        elif data.startswith(b"\xff\xd8"):
            out["format"] = "jpeg"
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                i += 2
                if marker in (0xD8, 0xD9):
                    continue
                if i + 2 > len(data):
                    break
                seglen = struct.unpack(">H", data[i:i+2])[0]
                if marker in range(0xC0, 0xC4) and i + 7 < len(data):
                    h, w = struct.unpack(">HH", data[i+3:i+7])
                    out.update({"width": w, "height": h})
                    break
                i += seglen
    return out


def texture_slot(material, key):
    slot = material.get(key)
    return slot.get("index") if isinstance(slot, dict) else None


def material_info(material):
    pbr = material.get("pbrMetallicRoughness", {})
    ext = material.get("extensions", {})
    return {
        "name": material.get("name"),
        "doubleSided": material.get("doubleSided", False),
        "alphaMode": material.get("alphaMode", "OPAQUE"),
        "baseColorTexture": texture_slot(pbr, "baseColorTexture"),
        "metallicRoughnessTexture": texture_slot(pbr, "metallicRoughnessTexture"),
        "normalTexture": texture_slot(material, "normalTexture"),
        "occlusionTexture": texture_slot(material, "occlusionTexture"),
        "emissiveTexture": texture_slot(material, "emissiveTexture"),
        "emissiveFactor": material.get("emissiveFactor"),
        "extensions": sorted(ext.keys()),
    }


def audit(path):
    doc, binary, file_bytes = read_glb(path)

    meshes = doc.get("meshes", [])
    nodes = doc.get("nodes", [])
    materials = doc.get("materials", [])
    textures = doc.get("textures", [])
    images = doc.get("images", [])
    accessors = doc.get("accessors", [])

    total_primitives = 0
    total_triangles = 0
    total_vertices = 0
    uv_sets = set()
    has_normals = False
    has_tangents = False
    has_colors = False
    morph_targets = 0
    primitive_rows = []

    for mi, mesh in enumerate(meshes):
        for pi, prim in enumerate(mesh.get("primitives", [])):
            total_primitives += 1
            attrs = prim.get("attributes", {})
            pos = attrs.get("POSITION")
            verts = accessor_count(doc, pos) if pos is not None else 0
            tris = primitive_triangles(doc, prim)
            total_vertices += verts
            total_triangles += tris
            has_normals |= "NORMAL" in attrs
            has_tangents |= "TANGENT" in attrs
            has_colors |= any(k.startswith("COLOR_") for k in attrs)
            uv_sets.update(k for k in attrs if k.startswith("TEXCOORD_"))
            morph_targets += len(prim.get("targets", []))
            primitive_rows.append({
                "mesh": mi,
                "mesh_name": mesh.get("name"),
                "primitive": pi,
                "mode": prim.get("mode", 4),
                "vertices": verts,
                "triangles": tris,
                "material": prim.get("material"),
                "attributes": sorted(attrs.keys()),
                "morph_targets": len(prim.get("targets", []))
            })

    skins = doc.get("skins", [])
    joint_total = sum(len(s.get("joints", [])) for s in skins)
    animations = doc.get("animations", [])
    animation_channels = sum(len(a.get("channels", [])) for a in animations)

    mat_rows = [material_info(m) for m in materials]
    image_rows = [image_info(doc, binary, img) for img in images]

    pbr_counts = {
        "baseColorTexture": sum(x["baseColorTexture"] is not None for x in mat_rows),
        "metallicRoughnessTexture": sum(x["metallicRoughnessTexture"] is not None for x in mat_rows),
        "normalTexture": sum(x["normalTexture"] is not None for x in mat_rows),
        "occlusionTexture": sum(x["occlusionTexture"] is not None for x in mat_rows),
        "emissiveTexture": sum(x["emissiveTexture"] is not None for x in mat_rows),
    }

    max_tex = None
    dims = [(x.get("width"), x.get("height")) for x in image_rows if x.get("width") and x.get("height")]
    if dims:
        max_tex = {
            "width": max(w for w, h in dims),
            "height": max(h for w, h in dims),
            "max_area": max(w*h for w, h in dims)
        }

    report = {
        "file": pathlib.Path(path).name,
        "file_bytes": file_bytes,
        "asset": doc.get("asset", {}),
        "scene_count": len(doc.get("scenes", [])),
        "node_count": len(nodes),
        "mesh_count": len(meshes),
        "primitive_count": total_primitives,
        "vertex_count_sum": total_vertices,
        "triangle_count_estimate": total_triangles,
        "material_count": len(materials),
        "texture_count": len(textures),
        "image_count": len(images),
        "max_texture_dimensions": max_tex,
        "uv_sets": sorted(uv_sets),
        "has_normals": has_normals,
        "has_tangents": has_tangents,
        "has_vertex_colors": has_colors,
        "morph_target_count": morph_targets,
        "skin_count": len(skins),
        "joint_count_sum": joint_total,
        "animation_count": len(animations),
        "animation_channel_count": animation_channels,
        "camera_count": len(doc.get("cameras", [])),
        "extensions_used": sorted(doc.get("extensionsUsed", [])),
        "extensions_required": sorted(doc.get("extensionsRequired", [])),
        "pbr_texture_slots_used": pbr_counts,
        "materials": mat_rows,
        "images": image_rows,
        "primitives": primitive_rows,
        "accessor_count": len(accessors),
        "buffer_bytes": len(binary),
    }
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("glb")
    ap.add_argument("--json", dest="json_out")
    args = ap.parse_args()

    report = audit(args.glb)
    text = json.dumps(report, indent=2)
    print(text)
    if args.json_out:
        pathlib.Path(args.json_out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"audit_glb: {exc}", file=sys.stderr)
        raise
