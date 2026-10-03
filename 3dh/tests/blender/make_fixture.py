from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--out-dir", type=Path, required=True)
    return p.parse_args(argv)


def reset_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for datablocks in (
        bpy.data.meshes,
        bpy.data.materials,
        bpy.data.images,
        bpy.data.cameras,
        bpy.data.lights,
    ):
        for item in list(datablocks):
            try:
                datablocks.remove(item)
            except Exception:
                pass


def add_source_cube():
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = "3DH_Source"

    material = bpy.data.materials.new("3DH_Source_PBR")
    material.use_nodes = True
    principled = next(
        node for node in material.node_tree.nodes
        if node.type == "BSDF_PRINCIPLED"
    )
    principled.inputs["Base Color"].default_value = (0.16, 0.42, 0.78, 1.0)
    principled.inputs["Roughness"].default_value = 0.37
    principled.inputs["Metallic"].default_value = 0.22
    obj.data.materials.append(material)

    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    try:
        bpy.ops.uv.smart_project(island_margin=0.02)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def add_target_cube():
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = "3DH_Target"
    bevel = obj.modifiers.new("3DH_Test_Bevel", "BEVEL")
    bevel.width = 0.03
    bevel.segments = 2
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=bevel.name)
    return obj


def export_selected(obj, path: Path):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=True,
    )


def main():
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    reset_scene()

    source = add_source_cube()
    export_selected(source, args.out_dir / "source.glb")

    bpy.data.objects.remove(source, do_unlink=True)
    target = add_target_cube()
    export_selected(target, args.out_dir / "target.glb")

    print(f"3DH_BLENDER_FIXTURE_OK out={args.out_dir}")


if __name__ == "__main__":
    main()
