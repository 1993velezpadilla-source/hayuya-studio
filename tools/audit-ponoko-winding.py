"""Audit the actual Ponoko GLBs and repair winding without altering geometry."""
import json, hashlib
from pathlib import Path
import numpy as np
import trimesh
from skimage.measure import marching_cubes
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def inspect(mesh):
    return {"vertices":len(mesh.vertices),"faces":len(mesh.faces),"watertight":bool(mesh.is_watertight),"winding_consistent":bool(mesh.is_winding_consistent),"signed_volume":float(mesh.volume),"components":len(mesh.split(only_watertight=False))}
def main():
    axis=np.linspace(-1,1,24)
    x,y,z=np.meshgrid(axis,axis,axis,indexing="ij")
    field=.36-x*x-y*y-z*z
    volumes={}
    for direction in ("descent","ascent"):
        v,f,*_=marching_cubes(field,0,gradient_direction=direction)
        volumes[direction]=float(trimesh.Trimesh(v,f,process=False).volume)
    assert volumes["descent"]<0<volumes["ascent"],volumes
    out=Path("reports/ponoko-winding");out.mkdir(parents=True,exist_ok=True)
    report={"sphere_control":volumes,"models":[]}
    for resolution in (48,128):
        p=Path("input/ponoko")/f"generated-{resolution}.glb"
        scene=trimesh.load(p,force="scene",process=False)
        mesh=scene.to_geometry()
        if not isinstance(mesh,trimesh.Trimesh):raise ValueError("Not a triangle mesh")
        before=inspect(mesh)
        original_vertices=mesh.vertices.copy()
        original_faces=np.sort(mesh.faces.copy(),axis=1)
        # Only correct globally reversed, consistent, closed meshes. No smoothing or topology changes.
        if not mesh.is_watertight or not mesh.is_winding_consistent:raise ValueError("Cannot certify a winding-only repair")
        if mesh.volume<0:mesh.invert()
        if mesh.volume<=0:raise ValueError("Nonpositive volume after repair")
        assert np.array_equal(mesh.vertices,original_vertices)
        assert np.array_equal(np.sort(mesh.faces,axis=1),original_faces)
        target=out/f"ponoko-{resolution}-outward.glb"
        mesh.export(target)
        reread=trimesh.load(target,force="scene",process=False).to_geometry()
        after=inspect(reread)
        assert after["signed_volume"]>0 and after["watertight"] and after["winding_consistent"]
        assert before["vertices"]==after["vertices"] and before["faces"]==after["faces"]
        record={"resolution":resolution,"before":before,"after":after,"source_sha256":digest(p),"output_sha256":digest(target),"bytes":target.stat().st_size,"geometry_changed":False}
        print(json.dumps(record),flush=True);report["models"].append(record)
    report["status"]="PASS";(out/"audit.json").write_text(json.dumps(report,indent=2))
if __name__=="__main__":main()
