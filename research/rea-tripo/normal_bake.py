"""Offline high-to-low tangent normal bake from aligned triangle meshes."""
import json
import numpy as np
import trimesh
from PIL import Image
from multiview_bake import raster
from geometry_fidelity import validate


def bake(high, low, uv, size=128, max_distance=.05):
    validate(high); validate(low)
    uv=np.asarray(uv,float)
    if (uv.shape!=(len(low.vertices),2) or not np.isfinite(uv).all()
        or np.any((uv<0)|(uv>1)) or type(size) is not int or not 2<=size<=4096
        or not np.isfinite(max_distance) or max_distance<=0):
        raise ValueError('invalid UV or bake settings')
    atlas=uv.copy(); atlas[:,1]=1-atlas[:,1]; atlas*=size
    out=np.zeros((size,size,4),np.uint8); out[:,:,:3]=[128,128,255]
    owner=np.full((size,size),-1,int)
    conflicts=np.zeros((size,size),bool)
    for i,f in enumerate(low.faces):
        p=low.vertices[f]; du=uv[f][1:]-uv[f][0]; edges=p[1:]-p[0]
        if abs(np.linalg.det(du))<1e-12: raise ValueError('collapsed UV triangle')
        t,b=np.linalg.solve(du,edges); n=low.face_normals[i]
        t=t-n*np.dot(n,t); length=np.linalg.norm(t)
        if length<1e-12 or np.linalg.norm(n)<.99: raise ValueError('invalid tangent frame')
        t/=length; bitangent=np.cross(n,t)*np.sign(np.dot(np.cross(n,t),b))
        hit=raster(atlas[f],size,size)
        if hit is None: continue
        y,x,w=hit; points=w@p
        # Shared triangle edges are valid; conflicting interiors are not.
        existing=owner[y,x]>=0; interior=np.min(w,axis=1)>1e-8
        conflicts[y[existing&interior],x[existing&interior]]=True
        fresh=~existing; y,x,points=y[fresh],x[fresh],points[fresh]
        owner[y,x]=i
        for start in range(0,len(x),256):
            sl=slice(start,start+256); q=points[sl]
            try: _,dist,ids=trimesh.proximity.closest_point(high,q)
            except ModuleNotFoundError as exc:
                if exc.name!='rtree': raise
                if len(high.faces)*len(q)>1_000_000: raise RuntimeError('install rtree for large meshes') from exc
                _,dist,ids=trimesh.proximity.closest_point_naive(high,q)
            normals=high.face_normals[ids]; local=normals@np.stack([t,bitangent,n]).T
            good=(dist<=max_distance)&(local[:,2]>0)&np.isfinite(local).all(axis=1)
            yy,xx=y[sl][good],x[sl][good]
            out[yy,xx,:3]=np.rint(np.clip(local[good]*.5+.5,0,1)*255).astype(np.uint8)
            out[yy,xx,3]=255
    out[conflicts,3]=0
    expected=int(np.sum(owner>=0)); covered=int(np.sum(out[:,:,3]>0))
    return Image.fromarray(out),dict(expected=expected,covered=covered,unresolved=expected-covered,
        conflicting_samples=int(conflicts.sum()),coverage=covered/max(1,expected),visualApproved=False,
        scope='flat face tangent frames; nearest surface correspondence; no cage or smooth tangent support')


def self_test():
    v=np.array([[0.,0,0],[1,0,0],[0,1,0]])
    def mesh(vertices): return trimesh.Trimesh(vertices=vertices,faces=[[0,1,2]],process=False)
    low=mesh(v); tilted=v.copy(); tilted[:,2]=.2*v[:,0]; high=mesh(tilted)
    uv=v[:,:2]
    im,r=bake(low,low,uv,32); assert r['coverage']==1
    assert im.getpixel((2,26))==(128,128,255,255)
    im,r=bake(high,low,uv,32,.3); assert r['coverage']==1
    assert im.getpixel((2,26))==(102,128,253,255)
    flipped=uv[:,::-1]; im,r=bake(high,low,flipped,32,.3)
    assert im.getpixel((2,26))==(128,102,253,255)
    far=mesh(v+[0,0,1]); assert bake(far,low,uv,32)[1]['covered']==0
    back=high.copy(); back.invert(); assert bake(back,low,uv,32,.3)[1]['covered']==0
    assert not r['visualApproved']; assert r['conflicting_samples']==0
    try: bake(high,low,np.zeros((3,2)),32)
    except ValueError: pass
    else: raise AssertionError('collapsed UV accepted')
    print('PASS: 10 synthetic normal bake checks')


if __name__=='__main__': self_test()
