"""Offline local AO sampling and lossless glTF ORM packing; no inferred material maps."""
import numpy as np
from PIL import Image


def ambient_occlusion(points, normals, triangles, radius=1., rays=64):
    """Return linear visibility at supplied surface samples using cosine-weighted rays."""
    p,n,t=map(lambda x: np.asarray(x,dtype=float),(points,normals,triangles))
    if (p.ndim!=2 or p.shape[1]!=3 or n.shape!=p.shape or t.ndim!=3 or t.shape[1:]!=(3,3)
        or not len(p) or not len(t) or not all(np.isfinite(x).all() for x in (p,n,t))
        or not np.isfinite(radius) or radius<=0 or type(rays) is not int or not 8<=rays<=256):
        raise ValueError('invalid AO input')
    if len(p)*len(t)*rays>20_000_000: raise RuntimeError('AO work budget exceeded')
    lengths=np.linalg.norm(n,axis=1)
    if np.any(lengths<1e-12): raise ValueError('zero normal')
    n=n/lengths[:,None]
    u=(np.arange(rays)+.5)/rays; phi=np.arange(rays)*np.pi*(3-np.sqrt(5))
    local=np.column_stack([np.sqrt(u)*np.cos(phi),np.sqrt(u)*np.sin(phi),np.sqrt(1-u)])
    e1=t[:,1]-t[:,0]; e2=t[:,2]-t[:,0]; result=[]
    eps=radius*1e-6
    for point,normal in zip(p,n):
        axis=np.eye(3)[np.argmin(np.abs(normal))]
        tangent=np.cross(axis,normal); tangent/=np.linalg.norm(tangent)
        bitangent=np.cross(normal,tangent)
        directions=local@np.stack([tangent,bitangent,normal])
        origin=point+normal*eps
        h=np.cross(directions[:,None,:],e2[None,:,:]); det=np.einsum('tj,rtj->rt',e1,h)
        valid=np.abs(det)>1e-12
        inv=np.divide(1.,det,out=np.zeros_like(det),where=valid)
        s=origin-t[:,0]; a=np.einsum('tj,rtj->rt',s,h)*inv
        q=np.cross(s,e1); b=np.einsum('rj,tj->rt',directions,q)*inv
        distance=np.einsum('tj,tj->t',e2,q)[None,:]*inv
        hit=valid&(a>=0)&(b>=0)&(a+b<=1)&(distance>eps)&(distance<=radius)
        result.append(1.-np.mean(np.any(hit,axis=1)))
    return np.asarray(result)


def pack_orm(ao, roughness, metallic):
    """Pack supplied 8-bit linear scalar maps: R=AO, G=roughness, B=metallic."""
    maps=(ao,roughness,metallic)
    if any(not isinstance(x,Image.Image) or x.mode!='L' for x in maps):
        raise ValueError('explicit L-mode scalar maps required')
    if len({x.size for x in maps})!=1: raise ValueError('map size mismatch')
    return Image.merge('RGB',maps)


def self_test():
    import trimesh
    from tempfile import TemporaryDirectory
    from pathlib import Path
    ground=np.array([[[-3,-3,0],[3,-3,0],[3,3,0]],[[-3,-3,0],[3,3,0],[-3,3,0]]])
    roof=ground+[0,0,.2]
    p=[[0,0,0]]; n=[[0,0,1]]
    clear=ambient_occlusion(p,n,ground)[0]
    blocked=ambient_occlusion(p,n,np.concatenate([ground,roof]))[0]
    assert clear==1.; assert blocked<.1
    assert ambient_occlusion(p,n,roof,radius=.1)[0]==1.
    assert ambient_occlusion(p,[[0,0,-1]],roof)[0]==1.
    assert ambient_occlusion(p,n,roof)[0]==blocked
    ao=Image.new('L',(8,8),64); rough=Image.new('L',(8,8),180); metal=Image.new('L',(8,8),20)
    ao.putpixel((0,0),123); packed=pack_orm(ao,rough,metal)
    assert packed.getpixel((0,0))==(123,180,20)
    assert packed.getpixel((1,1))==(64,180,20)
    for bad in (Image.new('RGB',(8,8)),Image.new('L',(4,4))):
        try: pack_orm(ao,rough,bad)
        except ValueError: pass
        else: raise AssertionError('invalid map accepted')
    mat=trimesh.visual.material.PBRMaterial(occlusionTexture=packed,metallicRoughnessTexture=packed,metallicFactor=1.,roughnessFactor=1.)
    mesh=trimesh.Trimesh(vertices=[[0,0,0],[1,0,0],[0,1,0]],faces=[[0,1,2]],process=False)
    mesh.visual=trimesh.visual.texture.TextureVisuals(uv=[[0,0],[1,0],[0,1]],material=mat)
    with TemporaryDirectory() as d:
        path=Path(d)/'fixture.glb'; mesh.export(path)
        loaded=next(iter(trimesh.load(path,force='scene',process=False).geometry.values())).visual.material
        for name in ('occlusionTexture','metallicRoughnessTexture'):
            assert np.array_equal(np.asarray(getattr(loaded,name)),np.asarray(packed))
        assert loaded.metallicFactor==1. and loaded.roughnessFactor==1.
    print(f'PASS: 12 checks; clear AO={clear:.4f}; roof AO={blocked:.4f}; synthetic GLB round-trip')


if __name__=='__main__': self_test()
