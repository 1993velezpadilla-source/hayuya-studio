"""Explicit, user-guided recess prior for closed Z-up meshes; not neural recovery."""
import numpy as np
import trimesh
from cavity_probe import probe, vertical_hits


def carve(mesh, center, radius, depth, *, inner_ratio=.65, min_floor=.08):
    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume<=0 or mesh.visual.kind!='vertex':
        raise ValueError('closed oriented vertex-colored mesh required')
    if not np.isfinite([radius,depth,inner_ratio,min_floor]).all() or not (radius>0 and depth>0 and 0<inner_ratio<1 and min_floor>0):
        raise ValueError('invalid explicit structural prior')
    before,xy,_=probe(mesh,center,radius,21)
    hits=vertical_hits(mesh,xy)
    if any(len(h)!=2 for h in hits): raise ValueError('prior requires a simple solid column')
    low=max(h[0] for h in hits); high=min(h[-1] for h in hits)
    if high-low-depth<min_floor: raise ValueError('insufficient remaining floor')
    v=np.asarray(mesh.vertices); f=np.asarray(mesh.faces); colors=np.asarray(mesh.visual.vertex_colors)
    r=np.linalg.norm(v[:,:2]-np.asarray(center),axis=1)/radius
    upper=v[:,2]>(low+high)/2
    active=(r<1)&upper
    if not active.any(): raise ValueError('no upper surface vertices')
    # Smooth radial transition; XY never changes, and the lower surface is untouched.
    t=np.clip((1-r)/(1-inner_ratio),0,1); weight=t*t*(3-2*t)
    p=v.copy(); p[active,2]-=depth*weight[active]
    out=trimesh.Trimesh(vertices=p,faces=f.copy(),vertex_colors=colors.copy(),process=False)
    if not out.is_watertight or not out.is_winding_consistent or out.euler_number!=mesh.euler_number or out.volume<=0 or np.any(out.area_faces<=0):
        raise ValueError('topology gate failed')
    after,_,_=probe(out,center,radius,21)
    hh=vertical_hits(out,xy)
    if any(len(h)!=2 or h[-1]-h[0]<min_floor for h in hh): raise ValueError('sampled floor gate failed')
    if after['recess_depth']<=before['recess_depth']+.4*depth: raise ValueError('recess depth gate failed')
    return out,dict(before=before,after=after,modified_vertices=int(active.sum()),unchanged_vertices=int((~active).sum()),triangles=len(f),colors_exact=bool(np.array_equal(colors,out.visual.vertex_colors)),outside_exact=bool(np.array_equal(p[~active],v[~active])),minimum_sampled_floor=float(min(h[-1]-h[0] for h in hh)),volume_change=float(out.volume/mesh.volume-1),euler=int(out.euler_number),prior=dict(center=list(center),radius=radius,depth=depth,inner_ratio=inner_ratio,min_floor=min_floor),visualApproved=False,scope='manually supplied structural prior; hidden geometry inferred, not recovered; global intersection certification absent')


def self_test():
    mesh=trimesh.creation.box(extents=(2,2,2))
    mesh.visual.vertex_colors=np.tile([200,200,200,255],(len(mesh.vertices),1))
    for kwargs in [dict(radius=.5,depth=2),dict(radius=-1,depth=.2),dict(radius=.5,depth=.2)]:
        try: carve(mesh,(0,0),**kwargs)
        except ValueError: pass
        else: raise AssertionError('unsafe or undersampled prior accepted')
    print('PASS: 3 rejection cases')


if __name__=='__main__': self_test()
