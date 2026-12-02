"""Calibrated orthographic color bake; no inferred views or PBR generation."""
import numpy as np
from PIL import Image


def raster(triangle, width, height):
    a,b,c = np.asarray(triangle, dtype=float)
    lo = np.maximum(np.floor(np.min(triangle,axis=0)).astype(int),0)
    hi = np.minimum(np.ceil(np.max(triangle,axis=0)).astype(int),[width,height])
    if np.any(hi<=lo): return None
    u,v=b-a,c-a
    det=u[0]*v[1]-u[1]*v[0]
    if abs(det)<1e-12: return None
    y,x=np.mgrid[lo[1]:hi[1],lo[0]:hi[0]]
    dx,dy=x+.5-a[0],y+.5-a[1]
    s=(dx*v[1]-dy*v[0])/det
    t=(u[0]*dy-u[1]*dx)/det
    keep=(s>=-1e-9)&(t>=-1e-9)&(s+t<=1+1e-9)
    return y[keep],x[keep],np.column_stack((1-s[keep]-t[keep],s[keep],t[keep]))


def bake(vertices, faces, uv, views, size=256, depth_tolerance=.01):
    """UV per vertex; image RGBA, 3x4 affine camera mapping world to x,y,depth.
    Camera depth increases away from viewer. UVs use bottom-left origin.
    Occlusion is approximated at camera pixel centers. Unknown texels stay clear.
    """
    vertices,faces,uv=np.asarray(vertices,float),np.asarray(faces),np.asarray(uv,float)
    if (vertices.ndim!=2 or vertices.shape[1]!=3 or faces.ndim!=2 or faces.shape[1]!=3
        or not len(faces) or not np.issubdtype(faces.dtype,np.integer) or faces.min()<0
        or faces.max()>=len(vertices) or uv.shape!=(len(vertices),2)
        or not np.isfinite(vertices).all() or not np.isfinite(uv).all()
        or np.any((uv<0)|(uv>1)) or not isinstance(size,int) or not 2<=size<=4096
        or not np.isfinite(depth_tolerance) or depth_tolerance<0 or not views):
        raise ValueError('invalid mesh, UV or settings')
    tri=vertices[faces]
    normals=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    lengths=np.linalg.norm(normals,axis=1)
    if np.any(lengths<1e-12): raise ValueError('degenerate geometry')
    normals/=lengths[:,None]
    cameras=[]
    for image,matrix in views:
        rgba=np.asarray(image.convert('RGBA')); h,w=rgba.shape[:2]
        m=np.asarray(matrix,float)
        if m.shape!=(3,4) or not np.isfinite(m).all(): raise ValueError('invalid camera')
        axes=m[:,:3]; scale=np.linalg.norm(axes,axis=1)
        if np.any(scale<1e-12): raise ValueError('invalid camera axes')
        basis=axes/scale[:,None]
        if not np.allclose(basis@basis.T,np.eye(3),atol=1e-6) or np.linalg.det(basis)<.999:
            raise ValueError('expected right-handed orthographic camera')
        projected=vertices@axes.T+m[:,3]
        depth=np.full((h,w),np.inf)
        for face in faces:
            p=projected[face]; hit=raster(p[:,:2],w,h)
            if hit is not None:
                y,x,bary=hit; z=bary@p[:,2]; np.minimum.at(depth,(y,x),z)
        cameras.append((rgba,projected,depth,basis[2],scale[2]))
    out=np.zeros((size,size,4),np.uint8); occupied=np.zeros((size,size),bool)
    overlap=0
    atlas=uv.copy(); atlas[:,1]=1-atlas[:,1]; atlas*=size
    for fi,face in enumerate(faces):
        hit=raster(atlas[face],size,size)
        if hit is None: continue
        y,x,bary=hit
        overlap+=int(occupied[y,x].sum()); occupied[y,x]=True
        total=np.zeros(len(x)); rgb=np.zeros((len(x),3))
        for image,projection,depth,forward,zscale in cameras:
            weight=max(0.,float(-normals[fi]@forward))
            if weight<=0: continue
            p=bary@projection[face]; px=np.floor(p[:,0]).astype(int); py=np.floor(p[:,1]).astype(int)
            ok=(px>=0)&(px<image.shape[1])&(py>=0)&(py<image.shape[0])
            k=np.flatnonzero(ok); ix,iy=px[k],py[k]
            good=np.isfinite(depth[iy,ix])&(np.abs(p[k,2]-depth[iy,ix])<=depth_tolerance*zscale)
            k=k[good]; pixels=image[py[k],px[k]]; weights=weight*pixels[:,3]/255.
            rgb[k]+=pixels[:,:3]*weights[:,None]; total[k]+=weights
        k=total>0; out[y[k],x[k],:3]=np.rint(rgb[k]/total[k,None]).astype(np.uint8); out[y[k],x[k],3]=255
    covered=int(np.count_nonzero(out[:,:,3])); expected=int(occupied.sum())
    return Image.fromarray(out),dict(covered=covered,expected=expected,coverage=covered/max(1,expected),overlap_samples=overlap,visualApproved=False)


def self_test():
    v=[[2,2,1],[2,10,1],[10,2,1],[2,2,2],[2,10,2],[10,2,2]]
    f=[[0,1,2],[3,4,5]]; uv=[[0,1],[0,.5],[.5,1],[.5,.5],[.5,0],[1,.5]]
    red=Image.new('RGBA',(16,16),(255,0,0,255)); blue=Image.new('RGBA',(16,16),(0,0,255,255))
    camera=np.eye(3,4); im,r=bake(v,f,uv,[(red,camera)],32)
    assert 0<r['coverage']<1
    assert im.getpixel((2,2))==(255,0,0,255)
    assert im.getpixel((18,18))==(0,0,0,0)
    assert r['overlap_samples']==0
    im,r=bake(v[:3],f[:1],uv[:3],[(red,camera),(blue,camera)],32)
    assert r['coverage']==1
    assert im.getpixel((2,2))==(128,0,128,255)
    clear=Image.new('RGBA',(16,16),(255,0,0,0))
    assert bake(v[:3],f[:1],uv[:3],[(clear,camera)],32)[1]['coverage']==0
    back=np.array([[-1,0,0,16],[0,1,0,0],[0,0,-1,0]])
    assert bake(v[:3],f[:1],uv[:3],[(red,back)],32)[1]['coverage']==0
    im,r=bake(v,[[0,1,2],[3,5,4]],uv,[(red,camera),(blue,back)],32)
    assert r['coverage']==1
    assert im.getpixel((2,2))==(255,0,0,255)
    assert im.getpixel((18,18))==(0,0,255,255)
    try: bake(v,f,uv,[(red,np.zeros((3,4)))],32)
    except ValueError: pass
    else: raise AssertionError('bad camera accepted')
    print('PASS: 12 synthetic calibrated bake checks')


if __name__=='__main__': self_test()
