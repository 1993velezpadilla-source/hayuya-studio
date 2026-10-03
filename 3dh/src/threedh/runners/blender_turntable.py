from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--mesh", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--views", type=int, default=24)
    p.add_argument("--size", type=int, default=384)
    return p.parse_args(argv)


def import_mesh(path: Path):
    suffix = path.suffix.lower()
    if suffix in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif suffix == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=str(path))
        else:
            bpy.ops.import_scene.obj(filepath=str(path))
    else:
        raise RuntimeError(f"unsupported mesh format for visual judge: {suffix}")


def mesh_objects():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def world_bounds(objects):
    corners = []
    for obj in objects:
        corners.extend(obj.matrix_world @ Vector(c) for c in obj.bound_box)
    xs, ys, zs = [p.x for p in corners], [p.y for p in corners], [p.z for p in corners]
    lo = Vector((min(xs), min(ys), min(zs)))
    hi = Vector((max(xs), max(ys), max(zs)))
    return lo, hi


def point_camera(camera, target: Vector):
    direction = target - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def main():
    args = parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    import_mesh(Path(args.mesh))
    objects = mesh_objects()
    if not objects:
        raise RuntimeError("no mesh objects imported")

    lo, hi = world_bounds(objects)
    center = (lo + hi) * 0.5
    ext = hi - lo
    radius = max(ext.x, ext.y, ext.z) * 0.5
    radius = max(radius, 1e-3)

    scene = bpy.context.scene
    scene.render.resolution_x = args.size
    scene.render.resolution_y = args.size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = True
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except Exception:
        try:
            scene.render.engine = "BLENDER_EEVEE"
        except Exception:
            pass

    camera_data = bpy.data.cameras.new("3DH_Camera")
    camera = bpy.data.objects.new("3DH_Camera", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = 55

    key_data = bpy.data.lights.new("3DH_Key", type="AREA")
    key_data.energy = 900
    key_data.shape = "DISK"
    key_data.size = radius * 4
    key = bpy.data.objects.new("3DH_Key", key_data)
    scene.collection.objects.link(key)
    key.location = center + Vector((radius * 2.2, -radius * 2.2, radius * 3.0))

    fill_data = bpy.data.lights.new("3DH_Fill", type="AREA")
    fill_data.energy = 450
    fill_data.size = radius * 5
    fill = bpy.data.objects.new("3DH_Fill", fill_data)
    scene.collection.objects.link(fill)
    fill.location = center + Vector((-radius * 2.2, radius * 1.8, radius * 1.4))

    distance = radius * 3.4
    z = center.z + radius * 0.14
    for i in range(args.views):
        angle = 2.0 * math.pi * i / args.views
        camera.location = Vector(
            (center.x + math.cos(angle) * distance, center.y + math.sin(angle) * distance, z)
        )
        point_camera(camera, center)
        scene.render.filepath = str(out / f"view-{i:03d}.png")
        bpy.ops.render.render(write_still=True)
    print(f"3DH_RENDER_OK views={args.views} out={out}")


if __name__ == "__main__":
    main()
