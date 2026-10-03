from __future__ import annotations

import argparse
import json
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
    p.add_argument("--azimuth-views", type=int, default=16)
    p.add_argument("--elevations", default="-25,5,30")
    p.add_argument("--size", type=int, default=384)
    p.add_argument("--analysis-passes", action="store_true")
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


def make_normal_material():
    material = bpy.data.materials.new("3DH_NormalPass")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    for node in list(nodes):
        nodes.remove(node)

    output = nodes.new("ShaderNodeOutputMaterial")
    emission = nodes.new("ShaderNodeEmission")
    geometry = nodes.new("ShaderNodeNewGeometry")
    separate = nodes.new("ShaderNodeSeparateXYZ")
    combine = nodes.new("ShaderNodeCombineXYZ")
    links.new(geometry.outputs["Normal"], separate.inputs["Vector"])

    for axis, source in zip(("X", "Y", "Z"), ("X", "Y", "Z")):
        mul = nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = 0.5
        add = nodes.new("ShaderNodeMath")
        add.operation = "ADD"
        add.inputs[1].default_value = 0.5
        links.new(separate.outputs[source], mul.inputs[0])
        links.new(mul.outputs[0], add.inputs[0])
        links.new(add.outputs[0], combine.inputs[axis])

    links.new(combine.outputs["Vector"], emission.inputs["Color"])
    links.new(emission.outputs["Emission"], output.inputs["Surface"])
    return material


def make_depth_material(near_distance: float, far_distance: float):
    material = bpy.data.materials.new("3DH_DepthPass")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    for node in list(nodes):
        nodes.remove(node)

    output = nodes.new("ShaderNodeOutputMaterial")
    emission = nodes.new("ShaderNodeEmission")
    camera_data = nodes.new("ShaderNodeCameraData")
    map_range = nodes.new("ShaderNodeMapRange")
    map_range.clamp = True
    map_range.inputs["From Min"].default_value = near_distance
    map_range.inputs["From Max"].default_value = far_distance
    map_range.inputs["To Min"].default_value = 1.0
    map_range.inputs["To Max"].default_value = 0.0
    links.new(camera_data.outputs["View Distance"], map_range.inputs["Value"])
    links.new(map_range.outputs["Result"], emission.inputs["Color"])
    links.new(emission.outputs["Emission"], output.inputs["Surface"])
    return material


def render(scene, path: Path, override=None):
    scene.view_layers[0].material_override = override
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def main():
    args = parse_args()
    elevations = [float(v) for v in args.elevations.split(",") if v.strip()]
    if not elevations:
        raise ValueError("at least one elevation is required")
    if args.azimuth_views < 4:
        raise ValueError("azimuth-views must be >= 4")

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

    try:
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
        scene.view_settings.exposure = 0.0
        scene.view_settings.gamma = 1.0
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
    normal_material = make_normal_material() if args.analysis_passes else None
    depth_material = (
        make_depth_material(
            max(1e-4, distance - radius * 1.6),
            distance + radius * 1.6,
        )
        if args.analysis_passes
        else None
    )

    view_meta = []
    index = 0
    for elevation_deg in elevations:
        el = math.radians(elevation_deg)
        horizontal = math.cos(el) * distance
        z_offset = math.sin(el) * distance
        for az_index in range(args.azimuth_views):
            azimuth_deg = 360.0 * az_index / args.azimuth_views
            az = math.radians(azimuth_deg)
            camera.location = Vector(
                (
                    center.x + math.cos(az) * horizontal,
                    center.y + math.sin(az) * horizontal,
                    center.z + z_offset,
                )
            )
            point_camera(camera, center)

            render(scene, out / f"view-{index:03d}.png", override=None)
            if args.analysis_passes:
                render(scene, out / f"normal-{index:03d}.png", override=normal_material)
                render(scene, out / f"depth-{index:03d}.png", override=depth_material)

            direction = camera.location - center
            direction.normalize()
            view_meta.append(
                {
                    "index": index,
                    "azimuth_deg": round(azimuth_deg, 6),
                    "elevation_deg": round(elevation_deg, 6),
                    "direction": [round(float(v), 8) for v in direction],
                }
            )
            index += 1

    scene.view_layers[0].material_override = None
    (out / "views.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "azimuth_views": args.azimuth_views,
                "elevations_deg": elevations,
                "total_views": len(view_meta),
                "views": view_meta,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"3DH_RENDER_OK views={len(view_meta)} azimuth={args.azimuth_views} "
        f"elevations={elevations} analysis={int(args.analysis_passes)} out={out}"
    )


if __name__ == "__main__":
    main()
