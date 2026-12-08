import numpy as np, trimesh, xatlas, json
from pathlib import Path
from PIL import Image
from scipy.ndimage import distance_transform_edt
from numba import njit
out=Path("reports");out.mkdir(exist_ok=True)
m=trimesh.load(next(Path("geometry").rglob("*.glb")),force="mesh",process=False)
# Reduce for practical UV atlas generation.
m=m.simplify_quadric_decimation(face_count=30000)
v=np.asarray(m.vertices); f=np.asarray(m.faces)
p=(v-(v.max(0)+v.min(0))/2)/np.ptp(v,axis=0).max()*1.6
vm,idx,uv=xatlas.parametrize(v.astype(np.float32),f.astype(np.uint32))
idx=idx.astype(np.int64); uv=uv.astype(np.float64)
imgs=np.stack([np.asarray(Image.open(next(Path("views").rglob(f"paint-view-{i}.png"))).convert("RGB")) for i in range(2)])
@njit
def raster(coords,faces,values,n):
    buf=np.zeros((n,n,values.shape[1])); depth=np.full((n,n),-1e10); mask=np.zeros((n,n),np.bool_)
    for face in faces:
        a,b,c=coords[face[0]],coords[face[1]],coords[face[2]]
        den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(den)<1e-12: continue
        for y in range(max(0,int(np.floor(min(a[1],b[1],c[1])))),min(n,int(np.ceil(max(a[1],b[1],c[1])))+1)):
            for x in range(max(0,int(np.floor(min(a[0],b[0],c[0])))),min(n,int(np.ceil(max(a[0],b[0],c[0])))+1)):
                u=((b[1]-c[1])*(x+.5-c[0])+(c[0]-b[0])*(y+.5-c[1]))/den
                w=((c[1]-a[1])*(x+.5-c[0])+(a[0]-c[0])*(y+.5-c[1]))/den
                t=1-u-w
                if min(u,w,t)<-1e-7: continue
                z=u*a[2]+w*b[2]+t*c[2]
                if z>=depth[y,x]:
                    depth[y,x]=z;mask[y,x]=True
                    buf[y,x]=u*values[face[0]]+w*values[face[1]]+t*values[face[2]]
    return buf,depth,mask
n=512; h=imgs.shape[1]
norm=np.asarray(m.vertex_normals)
values=np.concatenate([p[vm],norm[vm]],axis=1)
coords=np.column_stack([uv[:,0]*n,(1-uv[:,1])*n,np.zeros(len(uv))])
surf,_,mask=raster(coords,idx,values,n)
rgb=np.zeros((n,n,3)); weights=np.zeros((n,n))
for i,sign in enumerate([1,-1]):
    screen=np.column_stack([(p[:,0]*sign+1)*h/2,(1-p[:,1])*h/2,p[:,2]*sign])
    _,depth,visible=raster(screen,f,p,h)
    x=np.clip(((surf[:,:,0]*sign+1)*h/2).astype(int),0,h-1)
    y=np.clip(((1-surf[:,:,1])*h/2).astype(int),0,h-1)
    weight=np.maximum(surf[:,:,5]*sign,0)**2
    weight*=mask & visible[y,x] & (np.abs(surf[:,:,2]*sign-depth[y,x])<.045)
    rgb+=imgs[i,y,x]*weight[:,:,None];weights+=weight
valid=weights>1e-8
assert valid.any()
rgb[valid]/=weights[valid,None]
nearest=distance_transform_edt(~valid,return_distances=False,return_indices=True)
rgb=rgb[tuple(nearest)]
tex=Image.fromarray(np.uint8(np.clip(rgb,0,255)));tex.save(out/"ponoko-texture.png")
visual=trimesh.visual.texture.TextureVisuals(uv=uv,material=trimesh.visual.material.PBRMaterial(baseColorTexture=tex,metallicFactor=0,roughnessFactor=1))
result=trimesh.Trimesh(vertices=v[vm],faces=idx,visual=visual,process=False)
path=out/"ponoko-v8.glb";result.export(path)
import struct
with path.open("rb") as fp:
    fp.read(12); length,kind=struct.unpack("<II",fp.read(8)); doc=json.loads(fp.read(length))
assert doc["images"] and doc["textures"] and "TEXCOORD_0" in doc["meshes"][0]["primitives"][0]["attributes"]
report={"status":"TEXTURED_GLB_PASS","faces":len(idx),"texture_size":n,"direct_uv_coverage":float(valid.sum()/mask.sum()),"unobserved_fill":"nearest observed texel","bytes":path.stat().st_size,"watertight_before_uv":bool(m.is_watertight)}
(out/"report.json").write_text(json.dumps(report,indent=2));print(report)
