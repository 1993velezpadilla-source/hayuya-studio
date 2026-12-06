import numpy as np, trimesh, json, hashlib
from pathlib import Path
from scipy.sparse import coo_matrix, diags

def inside_axis(shell, points, axis):
    tri=shell.triangles; a,b=[i for i in range(3) if i!=axis]; uv=tri[:,:,[a,b]]; mn=uv.min(axis=1); mx=uv.max(axis=1)
    results=[]
    for p in points:
        q=p[[a,b]]; idx=np.flatnonzero(np.all((mn<=q)&(mx>=q),axis=1)); t=uv[idx]; v0=t[:,1]-t[:,0];v1=t[:,2]-t[:,0];d=q-t[:,0];det=v0[:,0]*v1[:,1]-v0[:,1]*v1[:,0];valid=np.abs(det)>1e-15
        t=t[valid];idx=idx[valid];v0=v0[valid];v1=v1[valid];d=d[valid];det=det[valid];u=(d[:,0]*v1[:,1]-d[:,1]*v1[:,0])/det;v=(v0[:,0]*d[:,1]-v0[:,1]*d[:,0])/det;mask=(u>=0)&(v>=0)&(u+v<=1); xyz=tri[idx,:,axis]; hits=xyz[:,0]+u*(xyz[:,1]-xyz[:,0])+v*(xyz[:,2]-xyz[:,0]);hits=np.sort(hits[mask & (hits>p[axis]+1e-8)]); n=0 if len(hits)==0 else 1+np.count_nonzero(np.diff(hits)>1e-7);results.append(n%2==1)
    return np.array(results)
def main():
    source=Path("input/ponoko/ponoko-128-outward.glb")
    assert hashlib.sha256(source.read_bytes()).hexdigest()=="4cc5548419fd1d7e1f04eeb2ba0dbdbc98a4adf5abb3ce870831d1e016e4e3fe"
    out=Path("reports/ponoko-polished");out.mkdir(parents=True,exist_ok=True)
    m=trimesh.load(source,force='scene',process=False).to_geometry();cs=sorted(m.split(only_watertight=False),key=lambda x:len(x.faces),reverse=True);main=cs[0]; keep=[main]; removed=[]
    for i,c in enumerate(cs[1:],1):
        points=c.vertices
        if c.volume<0 and c.is_watertight and np.all(c.bounds[0]>main.bounds[0]) and np.all(c.bounds[1]<main.bounds[1]) and np.all(inside_axis(main,points,0)) and np.all(inside_axis(main,points,2)):
            removed.append((i,len(c.faces),float(c.volume)))
        else: keep.append(c)
    orig=main.vertices.copy(); v=orig.copy(); edges=main.edges_unique; n=len(v); rows=np.r_[edges[:,0],edges[:,1]];cols=np.r_[edges[:,1],edges[:,0]];mat=coo_matrix((np.ones(len(rows)),(rows,cols)),shape=(n,n)).tocsr(); deg=np.asarray(mat.sum(axis=1)).ravel(); avg=diags(1/np.maximum(deg,1))@mat
    median=float(np.median(main.edges_unique_length)); normals=main.vertex_normals; normal_delta=np.linalg.norm(avg@normals-normals,axis=1); weight=np.clip(1-normal_delta/0.45,0.08,1)[:,None]
    cap=median*.18
    for _ in range(2):
        for factor in (.33,-.34):
            v+=factor*weight*(avg@v-v)
            delta=v-orig; length=np.linalg.norm(delta,axis=1);v=orig+delta*np.minimum(1,cap/np.maximum(length,1e-15))[:,None]
    smooth=trimesh.Trimesh(v,main.faces.copy(),process=False); before=main.face_normals; after=smooth.face_normals; dot=np.einsum('ij,ij->i',before,after)
    delta=v-orig
    for _ in range(12):
        smooth=trimesh.Trimesh(orig+delta,main.faces.copy(),process=False)
        dot=np.einsum('ij,ij->i',before,smooth.face_normals)
        bad=(dot<0.25)|(smooth.area_faces<=1e-14)
        if not np.any(bad):break
        delta[np.unique(main.faces[bad])]=0
    for _ in range(12):
        if not np.any(bad):break
        delta*=.5
        smooth=trimesh.Trimesh(orig+delta,main.faces.copy(),process=False)
        dot=np.einsum('ij,ij->i',before,smooth.face_normals)
        bad=(dot<0.25)|(smooth.area_faces<=1e-14)
    if np.any(bad):smooth=main;delta=np.zeros_like(orig);dot=np.ones(len(main.faces))
    v=orig+delta
    polished=trimesh.util.concatenate([smooth]+keep[1:]); target=out/'ponoko-128-polished.glb';polished.export(target); reread=trimesh.load(target,force='scene',process=False).to_geometry()
    report={'original_faces':len(m.faces),'original_components':len(cs),'removed_components':len(removed),'removed_faces':sum(x[1] for x in removed),'kept_components':len(keep),'final_faces':len(reread.faces),'final_vertices':len(reread.vertices),'watertight':bool(reread.is_watertight),'winding_consistent':bool(reread.is_winding_consistent),'volume_before':float(m.volume),'volume_after':float(reread.volume),'max_surface_displacement':float(np.linalg.norm(v-orig,axis=1).max()),'median_edge_length':median,'min_face_normal_dot':float(dot.min()),'bounds_before':m.bounds.tolist(),'bounds_after':reread.bounds.tolist(),'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'bytes':target.stat().st_size}
    report['matches_local_sha256']=report['sha256']=="1e85b10c1908ef0348f509176bcf4f6afd236420b210be26d12344c911cb3ed6"
    print(json.dumps(report,indent=2));(out/'ponoko-polish-audit.json').write_text(json.dumps(report,indent=2))
    assert report['removed_components']==51 and report['final_faces']==143212 and report['watertight'] and report['winding_consistent'] and report['volume_after']>0 and report['min_face_normal_dot']>=.25
    assert report['max_surface_displacement']<=.0021
if __name__=='__main__':main()
