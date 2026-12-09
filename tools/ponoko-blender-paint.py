import bpy, pathlib, math
from mathutils import Vector
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=str(next(pathlib.Path("geometry").rglob("*.glb")).resolve()))
imgs=[bpy.data.images.load(str(next(pathlib.Path("views").rglob(f"paint-view-{i}.png")).resolve())) for i in range(2)]
for obj in list(bpy.context.scene.objects):
 if obj.type!='MESH': continue
 mesh=obj.data
 coords=[obj.matrix_world@v.co for v in mesh.vertices]
 lo=Vector(tuple(min(v[i] for v in coords) for i in range(3)));hi=Vector(tuple(max(v[i] for v in coords) for i in range(3)))
 center=(lo+hi)/2; scale=1.6/max(hi-lo)
 # Blender imports glTF Y-up as Z-up; convert back to glTF coordinates.
 colors=mesh.color_attributes.new(name="Paint",type='BYTE_COLOR',domain='POINT')
 import numpy as np
 pixels=[]
 for im in imgs:
  a=np.empty(len(im.pixels),dtype=np.float32);im.pixels.foreach_get(a);pixels.append(a.reshape(im.size[1],im.size[0],4))
 arr=np.empty((len(coords),4),dtype=np.float32)
 for i,v in enumerate(coords):
  p=(v-center)*scale
  normal=obj.matrix_world.to_3x3()@mesh.vertices[i].normal
  sign=1 if -normal.y>=0 else -1
  im=pixels[0 if sign==1 else 1];h,w=im.shape[:2]
  x=max(0,min(w-1,int((p.x*sign+1)*w/2)));y=max(0,min(h-1,int((p.z+1)*h/2)))
  arr[i]=im[y,x];arr[i,3]=1
 colors.data.foreach_set("color",arr.ravel())
 mat=bpy.data.materials.new("Ponoko neural paint");mat.use_nodes=True
 nodes=mat.node_tree.nodes;attr=nodes.new("ShaderNodeVertexColor");attr.layer_name="Paint"
 mat.node_tree.links.new(attr.outputs["Color"],nodes.get("Principled BSDF").inputs["Base Color"])
 mesh.materials.clear();mesh.materials.append(mat)
 for poly in mesh.polygons: poly.material_index=0
 print("PAINTED",len(mesh.vertices),len(mesh.polygons),flush=True)
pathlib.Path("reports").mkdir(exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(pathlib.Path("reports/ponoko-blender-painted.glb").resolve()),export_format='GLB',export_materials='EXPORT')
