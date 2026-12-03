"""Measure vertical recesses from mesh intersections; never invent hidden surfaces."""
import numpy as np


def vertical_hits(mesh, xy, eps=1e-9):
    xy=np.asarray(xy,dtype=float)
    if xy.ndim!=2 or xy.shape[1]!=2 or not np.isfinite(xy).all():
        raise ValueError('finite xy sample coordinates required')
    t=np.asarray(mesh.triangles,dtype=float)
    if not len(t) or not np.isfinite(t).all(): raise ValueError('finite triangles required')
    a=t[:,0]; u=t[:,1]-a; v=t[:,2]-a
    det=u[:,0]*v[:,1]-u[:,1]*v[:,0]
    ok=np.abs(det)>eps; a,u,v,det=a[ok],u[ok],v[ok],det[ok]
    hits=[]
    for x,y in xy:
        dx=x-a[:,0]; dy=y-a[:,1]
        s=(dx*v[:,1]-dy*v[:,0])/det; q=(u[:,0]*dy-u[:,1]*dx)/det
        valid=(s>=-eps)&(q>=-eps)&(s+q<=1+eps)
        z=np.sort(a[valid,2]+s[valid]*u[valid,2]+q[valid]*v[valid,2])
        hits.append(z[np.r_[True,np.diff(z)>eps]] if len(z) else z)
    return hits


def probe(mesh, center, radius, samples=21):
    center=np.asarray(center,float)
    if center.shape!=(2,) or not np.isfinite(center).all() or not np.isfinite(radius) or radius<=0 or type(samples) is not int or not 5<=samples<=51:
        raise ValueError('invalid probe geometry')
    x,y=np.meshgrid(np.linspace(-1,1,samples),np.linspace(-1,1,samples))
    grid=np.column_stack([x.ravel(),y.ravel()]); r=np.linalg.norm(grid,axis=1)
    xy=center+radius*grid[r<=1]; r=r[r<=1]
    hits=vertical_hits(mesh,xy)
    top=np.array([z[-1] if len(z) else np.nan for z in hits]); bottom=np.array([z[0] if len(z) else np.nan for z in hits])
    core=r<=.55; rim=r>=.8
    if not np.isfinite(top[core]).all() or not np.isfinite(top[rim]).all(): raise ValueError('probe intersects empty silhouette')
    height=float(np.ptp(mesh.vertices[:,2])); rim_z=float(np.median(top[rim])); core_z=float(np.median(top[core]))
    return dict(samples=len(xy),core_samples=int(core.sum()),rim_samples=int(rim.sum()),height=height,core_top_z=core_z,rim_top_z=rim_z,recess_depth=rim_z-core_z,recess_fraction=(rim_z-core_z)/height,core_solid_span=float(np.median(top[core]-bottom[core])),even_hit_fraction=float(np.mean([len(z)>0 and len(z)%2==0 for z in hits])),visualApproved=False),xy,top


def self_test():
    import trimesh
    box=trimesh.creation.box(extents=(2,2,2))
    r,_,_=probe(box,(0,0),.8)
    assert abs(r['recess_depth'])<1e-8
    assert abs(r['core_solid_span']-2)<1e-8
    assert r['even_hit_fraction']==1
    assert len(vertical_hits(box,[[3,3]])[0])==0
    assert np.allclose(vertical_hits(box,[[.1,.2]])[0],[-1,1])
    try: probe(box,(4,4),.5)
    except ValueError: pass
    else: raise AssertionError('empty footprint accepted')
    print('PASS: 6 synthetic vertical-probe checks')


if __name__=='__main__': self_test()
