"""Exact planar fan reduction for single-material, affine-UV triangle meshes."""
import json
import numpy as np
import trimesh
from geometry_fidelity import validate, topology
from retopology import signature


def reduce(source, tolerance=1e-8):
    validate(source)
    if source.visual.kind != 'texture' or not isinstance(source.visual.material, trimesh.visual.material.PBRMaterial):
        raise ValueError('requires one PBR material with UV coordinates')
    v=np.asarray(source.vertices); uv=np.asarray(source.visual.uv)
    if uv.shape!=(len(v),2) or not np.isfinite(uv).all() or not 0<tolerance<=1e-6:
        raise ValueError('invalid UV or tolerance')
    if source.vertex_attributes or source.face_attributes:
        raise ValueError('custom attributes not supported')
    if source.visual.face_materials is not None and np.any(source.visual.face_materials != 0):
        raise ValueError('multiple materials not supported')
    faces=np.asarray(source.faces).copy(); normals=np.asarray(source.vertex_normals).copy()
    removed=0
    for center in range(len(v)):
        ids=np.flatnonzero(np.any(faces==center,axis=1))
        if len(ids)!=4: continue
        ring={}
        for f in faces[ids]:
            j=int(np.flatnonzero(f==center)[0]); a,b=int(f[(j+1)%3]),int(f[(j+2)%3]); ring[a]=b
        if len(ring)!=4 or set(ring)!=set(ring.values()): continue
        a=min(ring); order=[a,ring[a],ring[ring[a]],ring[ring[ring[a]]]]
        if len(set(order))!=4 or ring[order[-1]]!=a: continue
        pts=v[order]; d=pts-pts[0]; scale=np.linalg.norm(np.ptp(pts,axis=0))
        n=np.cross(d[1],d[2]); length=np.linalg.norm(n)
        if scale<=0 or length<=tolerance*scale**2: continue
        n/=length
        if np.max(np.abs((v[[center]+order]-pts[0])@n))>tolerance*scale: continue
        # Only planar shading: no smoothing/normal discontinuities removed.
        if np.max(np.linalg.norm(normals[[center]+order]-n,axis=1))>tolerance: continue
        # Strictly convex ring, with center inside all four oriented edges.
        edges=np.roll(pts,-1,axis=0)-pts
        if np.min(np.cross(edges,np.roll(edges,-1,axis=0))@n)<=tolerance*scale**2: continue
        if np.min(np.cross(edges,v[center]-pts)@n)<=tolerance*scale**2: continue
        basis=np.column_stack((d@ (d[1]/np.linalg.norm(d[1])), d@np.cross(n,d[1]/np.linalg.norm(d[1])), np.ones(4)))
        coef=np.linalg.lstsq(basis,uv[order],rcond=None)[0]
        c=v[center]-pts[0]; axis=d[1]/np.linalg.norm(d[1])
        pred=np.array([c@axis,c@np.cross(n,axis),1])@coef
        if np.max(np.abs(basis@coef-uv[order]))>tolerance or np.max(np.abs(pred-uv[center]))>tolerance: continue
        if abs(np.linalg.det(coef[:2]))<=1e-12: continue
        new=np.array([[order[0],order[1],order[2]],[order[0],order[2],order[3]]])
        keep=np.ones(len(faces),bool); keep[ids]=False
        other=faces[keep]
        # Reject diagonal already present outside this fan.
        if np.any(np.sum(np.isin(other,[order[0],order[2]]),axis=1)==2): continue
        faces=np.concatenate([other,new]); removed+=1
    if not removed: return source,dict(removed=0,fallback=True,visualApproved=False)
    used=np.unique(faces); remap=np.full(len(v),-1); remap[used]=np.arange(len(used))
    visual=trimesh.visual.texture.TextureVisuals(uv=uv[used].copy(),material=source.visual.material.copy())
    candidate=trimesh.Trimesh(vertices=v[used].copy(),faces=remap[faces],vertex_normals=normals[used].copy(),visual=visual,process=False)
    before,after=topology(source),topology(candidate)
    if signature(source)!=signature(candidate) or any(after[k]!=before[k] for k in ('boundary_edges','nonmanifold_edges','degenerate_faces')):
        return source,dict(removed=0,fallback=True,reason='topology_changed',visualApproved=False)
    return candidate,dict(removed=removed,fallback=False,source_triangles=len(source.faces),candidate_triangles=len(candidate.faces),visualApproved=False)


def self_test():
    from PIL import Image
    from tempfile import TemporaryDirectory
    from pathlib import Path
    v=np.array([[0,0,0],[1,0,0],[1,1,0],[0,1,0],[.5,.5,0.]])
    f=[[0,1,4],[1,2,4],[2,3,4],[3,0,4]]
    base=Image.new('RGBA',(16,16),(50,80,180,255)); base.putpixel((1,1),(255,0,0,255))
    mr=Image.new('RGB',(16,16),(255,150,10)); normal=Image.new('RGB',(16,16),(128,128,255))
    mat=trimesh.visual.material.PBRMaterial(baseColorTexture=base,metallicRoughnessTexture=mr,normalTexture=normal,roughnessFactor=.7)
    def make(vertices=v,uv=v[:,:2]):
        return trimesh.Trimesh(vertices=vertices.copy(),faces=f,visual=trimesh.visual.texture.TextureVisuals(uv=uv.copy(),material=mat.copy()),process=False)
    original=make(); result,r=reduce(original)
    assert r['removed']==1 and len(result.faces)==2
    assert len(original.faces)==4 and len(result.vertices)==4
    assert np.allclose(result.visual.uv,result.vertices[:,:2])
    assert np.isclose(result.area,original.area)
    assert np.isclose(result.visual.material.roughnessFactor,.7)
    for name in ('baseColorTexture','metallicRoughnessTexture','normalTexture'):
        assert np.array_equal(np.asarray(getattr(result.visual.material,name)),np.asarray(getattr(mat,name)))
    warp=v[:,:2].copy(); warp[4]=[.7,.5]; assert reduce(make(uv=warp))[1]['fallback']
    bent=v.copy(); bent[4,2]=.1; assert reduce(make(vertices=bent))[1]['fallback']
    with TemporaryDirectory() as d:
        p=Path(d)/'result.glb'; result.export(p); loaded=trimesh.load(p,force='scene',process=False)
        m=next(iter(loaded.geometry.values())); assert len(m.faces)==2
        for name in ('baseColorTexture','metallicRoughnessTexture','normalTexture'):
            assert np.array_equal(np.asarray(getattr(m.visual.material,name)),np.asarray(getattr(mat,name)))
    print(json.dumps({'assertions':14,'report':r},indent=2))


if __name__=='__main__': self_test()
