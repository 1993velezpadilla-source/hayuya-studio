import json
from pathlib import Path
import trimesh
import pymeshlab as ml
import numpy as np
out=Path("reports/mini-cpu")
scene=trimesh.load(out/"generated-128.glb",force="scene",process=False)
mesh=scene.to_geometry()
mesh.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=8)
mesh.remove_unreferenced_vertices()
print('SOURCE',len(mesh.faces),mesh.is_watertight,flush=True)
assert mesh.is_watertight and mesh.is_winding_consistent
results=[]
for budget in (30000,15000,7500,3000):
    accepted=False
    for aggression in (7,5,3,1):
        ms=ml.MeshSet()
        ms.add_mesh(ml.Mesh(vertex_matrix=np.asarray(mesh.vertices),face_matrix=np.asarray(mesh.faces,dtype=np.int32)))
        ms.meshing_decimation_quadric_edge_collapse(targetfacenum=budget, preservetopology=True,preserveboundary=True,preservenormal=True,qualitythr=aggression/10,autoclean=True)
        m=ms.current_mesh()
        lod=trimesh.Trimesh(vertices=m.vertex_matrix(),faces=m.face_matrix(),process=False)
        lod.update_faces(lod.nondegenerate_faces() & lod.unique_faces())
        lod.remove_unreferenced_vertices()
        lod.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=8)
        lod.remove_unreferenced_vertices()
        trimesh.repair.fill_holes(lod)
        trimesh.repair.fix_winding(lod)
        trimesh.repair.fix_normals(lod)
        rec=dict(budget=budget,aggression=aggression,faces=len(lod.faces),watertight=bool(lod.is_watertight),winding=bool(lod.is_winding_consistent),volume_change=float(lod.volume/mesh.volume-1))
        print(json.dumps(rec),flush=True)
        results.append(rec)
        if 0<len(lod.faces)<=budget and lod.is_watertight and lod.is_winding_consistent and lod.volume>0 and abs(rec["volume_change"])<.02 and np.isfinite(lod.vertex_normals).all():
            lod.visual=trimesh.visual.TextureVisuals(material=mesh.visual.material)
            (out/f"lod-{budget}.glb").write_bytes(trimesh.exchange.gltf.export_glb(lod.scene(),include_normals=True,unitize_normals=True))
            accepted=True
            break
    if not accepted: print("REJECTED",budget,flush=True)
(out/"lod-diagnostics.json").write_text(json.dumps(results,indent=2))
assert all((out/f"lod-{b}.glb").exists() for b in (30000,15000,7500,3000))
