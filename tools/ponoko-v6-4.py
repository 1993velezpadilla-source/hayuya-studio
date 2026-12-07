import json, struct
from pathlib import Path
import numpy as np
import trimesh
src=Path("recovery")
out=Path("reports/v64");out.mkdir(parents=True,exist_ok=True)
p=next(src.rglob("geometry-1024.npz"))
with np.load(p,allow_pickle=False) as z:
    v=z["vertices"]; f=z["faces"]
assert np.isfinite(v).all() and f.min()>=0 and f.max()<len(v)
m=trimesh.Trimesh(vertices=v,faces=f,process=False)
m.update_faces(m.nondegenerate_faces());m.update_faces(m.unique_faces());m.remove_unreferenced_vertices()
trimesh.repair.fix_winding(m)
trimesh.repair.fill_holes(m)
trimesh.repair.fix_normals(m,multibody=True)
def export(mesh,name):
    mesh.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(baseColorFactor=[220,220,220,255],alphaMode="OPAQUE",doubleSided=False))
    b=trimesh.exchange.gltf.export_glb(mesh.scene(),include_normals=True,unitize_normals=True)
    magic,version,size=struct.unpack_from("<4sII",b)
    assert magic==b"glTF" and version==2 and size==len(b)
    n,kind=struct.unpack_from("<I4s",b,12);assert kind==b"JSON"
    j=json.loads(b[20:20+n]);bl,bk=struct.unpack_from("<I4s",b,20+n)
    assert bk==b"BIN\x00" and 28+n+bl==len(b)
    for view in j["bufferViews"]:
        assert view.get("byteOffset",0)+view["byteLength"]<=bl
    (out/name).write_bytes(b)
    return dict(bytes=len(b),vertices=len(mesh.vertices),faces=len(mesh.faces),watertight=bool(mesh.is_watertight),winding=bool(mesh.is_winding_consistent),volume=float(mesh.volume))
r={"original":export(m,"ponoko-1024-recovered.glb")}
for count in (250000,100000):
    if len(m.faces)>count:
        small=m.simplify_quadric_decimation(face_count=count)
    else: small=m.copy()
    r[str(count)]=export(small,f"ponoko-1024-preview-{count}.glb")
(out/"report.json").write_text(json.dumps(r,indent=2))
print(json.dumps(r,indent=2))
