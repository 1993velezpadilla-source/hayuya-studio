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
    p.add_argument("--texture-dir", required=True)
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
    bpy.ops.uv.smart_project(angle_limit=1.15192, island_margin=0.015)
    bpy.ops.object.mode_set(mode="OBJECT")


def new_image(name: str, size: int, *, non_color: bool = False):
    image = bpy.data.images.new(name, width=size, height=size, alpha=True)
    image.generated_color = (0.5, 0.5, 0.5, 1.0)
    if non_color:
        try:
            image.colorspace_settings.name = "Non-Color"
        except Exception:
            pass
    return image


def build_target_material(target: bpy.types.Object, size: int):
    material = bpy.data.materials.new("3DH_PBR")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    for node in list(nodes):
        nodes.remove(node)

    output = nodes.new("ShaderNodeOutputMaterial")
    principled = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(principled.outputs["BSDF"], output.inputs["Surface"])

    images = {
        "base_color": new_image("3DH_BaseColor", size),
        "normal": new_image("3DH_Normal", size, non_color=True),
        "roughness": new_image("3DH_Roughness", size, non_color=True),
        "metallic": new_image("3DH_Metallic", size, non_color=True),
    }
    image_nodes = {}
    for key, image in images.items():
        node = nodes.new("ShaderNodeTexImage")
        node.name = f"3DH_{key}"
        node.image = image
        node.interpolation = "Linear"
        image_nodes[key] = node

    links.new(image_nodes["base_color"].outputs["Color"], principled.inputs["Base Color"])
    links.new(image_nodes["base_color"].outputs["Alpha"], principled.inputs["Alpha"])
    links.new(image_nodes["roughness"].outputs["Color"], principled.inputs["Roughness"])
    links.new(image_nodes["metallic"].outputs["Color"], principled.inputs["Metallic"])

    normal_map = nodes.new("ShaderNodeNormalMap")
    normal_map.space = "TANGENT"
    links.new(image_nodes["normal"].outputs["Color"], normal_map.inputs["Color"])
    links.new(normal_map.outputs["Normal"], principled.inputs["Normal"])

    target.data.materials.clear()
    target.data.materials.append(material)
    return material, images, image_nodes


def select_bake_objects(source_objects, target):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in source_objects:
        obj.hide_render = False
        obj.select_set(True)
    target.select_set(True)
    bpy.context.view_layer.objects.active = target


def save_image(image, path: Path):
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()


def route_principled_input_to_emission(
    source_objects,
    input_name: str,
    default_value: float | tuple[float, float, float, float],
):
    restores = []
    material_cache = {}

    for obj in source_objects:
        for slot in obj.material_slots:
            original = slot.material
            if original is None:
                continue
            key = (original.name, input_name)
            routed = material_cache.get(key)
            if routed is None:
                routed = original.copy()
                routed.use_nodes = True
                nodes = routed.node_tree.nodes
                links = routed.node_tree.links

                principled = next(
                    (node for node in nodes if node.type == "BSDF_PRINCIPLED"),
                    None,
                )
                output = next(
                    (node for node in nodes if node.type == "OUTPUT_MATERIAL"),
                    None,
                )
                if output is None:
                    output = nodes.new("ShaderNodeOutputMaterial")

                emission = nodes.new("ShaderNodeEmission")
                socket = (
                    principled.inputs.get(input_name)
                    if principled is not None
                    else None
                )
                if socket is not None and socket.is_linked:
                    links.new(socket.links[0].from_socket, emission.inputs["Color"])
                else:
                    value = socket.default_value if socket is not None else default_value
                    if isinstance(value, (int, float)):
                        emission.inputs["Color"].default_value = (
                            float(value),
                            float(value),
                            float(value),
                            1.0,
                        )
                    else:
                        emission.inputs["Color"].default_value = tuple(value)

                for link in list(output.inputs["Surface"].links):
                    links.remove(link)
                links.new(emission.outputs["Emission"], output.inputs["Surface"])
                material_cache[key] = routed

            restores.append((slot, original))
            slot.material = routed

    return restores


def restore_materials(restores):
    for slot, original in restores:
        slot.material = original


def bake_emit_channel(
    scene,
    source_objects,
    target,
    target_material,
    image_node,
    image,
    path: Path,
    input_name: str,
    default_value,
):
    restores = route_principled_input_to_emission(
        source_objects,
        input_name,
        default_value,
    )
    try:
        target_material.node_tree.nodes.active = image_node
        select_bake_objects(source_objects, target)
        bpy.ops.object.bake(type="EMIT")
        save_image(image, path)
    finally:
        restore_materials(restores)


def bake_normal(
    source_objects,
    target,
    target_material,
    image_node,
    image,
    path: Path,
):
    target_material.node_tree.nodes.active = image_node
    select_bake_objects(source_objects, target)
    bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT")
    save_image(image, path)


def main():
    args = parse_args()
    source_path = Path(args.source)
    target_path = Path(args.target)
    output_path = Path(args.output)
    texture_dir = Path(args.texture_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    texture_dir.mkdir(parents=True, exist_ok=True)

    source_objects = import_mesh(source_path)
    if not source_objects:
        raise RuntimeError("source contains no mesh objects")
    target_objects = import_mesh(target_path)
    target = join_objects(target_objects)

    lo, hi = bounds([*source_objects, target])
    radius = max((hi - lo).x, (hi - lo).y, (hi - lo).z) * 0.5
    radius = max(radius, 1e-4)

    ensure_uv(target)
    target_material, images, image_nodes = build_target_material(
        target,
        args.texture_size,
    )

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 16
    scene.render.bake.use_selected_to_active = True
    scene.render.bake.margin = max(8, args.texture_size // 256)
    scene.render.bake.cage_extrusion = radius * 0.025
    scene.render.bake.max_ray_distance = radius * 0.12

    bake_emit_channel(
        scene,
        source_objects,
        target,
        target_material,
        image_nodes["base_color"],
        images["base_color"],
        texture_dir / "basecolor.png",
        "Base Color",
        (0.8, 0.8, 0.8, 1.0),
    )
    bake_normal(
        source_objects,
        target,
        target_material,
        image_nodes["normal"],
        images["normal"],
        texture_dir / "normal.png",
    )
    bake_emit_channel(
        scene,
        source_objects,
        target,
        target_material,
        image_nodes["roughness"],
        images["roughness"],
        texture_dir / "roughness.png",
        "Roughness",
        0.5,
    )
    bake_emit_channel(
        scene,
        source_objects,
        target,
        target_material,
        image_nodes["metallic"],
        images["metallic"],
        texture_dir / "metallic.png",
        "Metallic",
        0.0,
    )

    bpy.ops.object.select_all(action="DESELECT")
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    bpy.ops.export_scene.gltf(
        filepath=str(output_path),
        export_format="GLB",
        use_selection=True,
        export_materials="EXPORT",
    )

    print(
        "3DH_APPEARANCE_OK "
        f"source={source_path} target={target_path} output={output_path} "
        f"basecolor={texture_dir / 'basecolor.png'} "
        f"normal={texture_dir / 'normal.png'} "
        f"roughness={texture_dir / 'roughness.png'} "
        f"metallic={texture_dir / 'metallic.png'}"
    )


if __name__ == "__main__":
    main()
