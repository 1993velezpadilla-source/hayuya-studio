from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--source", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--texture", required=True)
    p.add_argument("--texture-size", type=int, default=4096)
    return p.parse_args(argv)


def import_mesh(path: Path) -> list[bpy.types.Object]:
    before = {obj.name for obj in bpy.context.scene.objects}
    suffix = path.suffix.lower()
    if suffix in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif suffix == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=str(path))
        else:
            bpy.ops.import_scene.obj(filepath=str(path))
    else:
        raise RuntimeError(f"unsupported mesh format: {suffix}")
    return [
        obj
        for obj in bpy.context.scene.objects
        if obj.name not in before and obj.type == "MESH"
    ]


def join_objects(objects: list[bpy.types.Object]) -> bpy.types.Object:
    if not objects:
        raise RuntimeError("no target mesh objects")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    if len(objects) > 1:
        bpy.ops.object.join()
    return bpy.context.view_layer.objects.active


def bounds(objects: list[bpy.types.Object]):
    corners = []
    for obj in objects:
        corners.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    if not corners:
        raise RuntimeError("cannot calculate mesh bounds")
    xs = [p.x for p in corners]
    ys = [p.y for p in corners]
    zs = [p.z for p in corners]
    lo = Vector((min(xs), min(ys), min(zs)))
    hi = Vector((max(xs), max(ys), max(zs)))
    return lo, hi


def ensure_uv(target: bpy.types.Object) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=1.15192, island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")


def build_target_material(target: bpy.types.Object, image: bpy.types.Image):
    material = bpy.data.materials.new("3DH_Appearance")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    for node in list(nodes):
        nodes.remove(node)

    output = nodes.new("ShaderNodeOutputMaterial")
    principled = nodes.new("ShaderNodeBsdfPrincipled")
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Linear"

    links.new(texture.outputs["Color"], principled.inputs["Base Color"])
    links.new(texture.outputs["Alpha"], principled.inputs["Alpha"])
    links.new(principled.outputs["BSDF"], output.inputs["Surface"])
    target.data.materials.clear()
    target.data.materials.append(material)
    nodes.active = texture
    return texture


def main():
    args = parse_args()
    source_path = Path(args.source)
    target_path = Path(args.target)
    output_path = Path(args.output)
    texture_path = Path(args.texture)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    texture_path.parent.mkdir(parents=True, exist_ok=True)

    source_objects = import_mesh(source_path)
    if not source_objects:
        raise RuntimeError("source contains no mesh objects")
    target_objects = import_mesh(target_path)
    target = join_objects(target_objects)

    lo, hi = bounds([*source_objects, target])
    radius = max((hi - lo).x, (hi - lo).y, (hi - lo).z) * 0.5
    radius = max(radius, 1e-4)

    ensure_uv(target)
    image = bpy.data.images.new(
        "3DH_BaseColor",
        width=args.texture_size,
        height=args.texture_size,
        alpha=True,
    )
    image.generated_color = (0.5, 0.5, 0.5, 1.0)
    build_target_material(target, image)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 16
    scene.render.bake.use_selected_to_active = True
    scene.render.bake.use_pass_direct = False
    scene.render.bake.use_pass_indirect = False
    scene.render.bake.use_pass_color = True
    scene.render.bake.margin = max(8, args.texture_size // 256)
    scene.render.bake.cage_extrusion = radius * 0.025
    scene.render.bake.max_ray_distance = radius * 0.12

    bpy.ops.object.select_all(action="DESELECT")
    for obj in source_objects:
        obj.hide_render = False
        obj.select_set(True)
    target.select_set(True)
    bpy.context.view_layer.objects.active = target

    bpy.ops.object.bake(type="DIFFUSE")

    image.filepath_raw = str(texture_path)
    image.file_format = "PNG"
    image.save()

    bpy.ops.object.select_all(action="DESELECT")
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    bpy.ops.export_scene.gltf(
        filepath=str(output_path),
        export_format="GLB",
        use_selection=True,
    )
    print(
        f"3DH_APPEARANCE_OK source={source_path} target={target_path} "
        f"output={output_path} texture={texture_path}"
    )


if __name__ == "__main__":
    main()
