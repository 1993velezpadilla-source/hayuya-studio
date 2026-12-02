"""Conservative geometry-only vertex clustering; not quad retopology or UV transfer."""
import json
import numpy as np
import trimesh
from geometry_fidelity import validate, compare
from detail_preservation import audit


def components(mesh):
    return mesh.split(only_watertight=False, repair=False)


def signature(mesh):
    return sorted((int(m.euler_number), bool(m.is_watertight), bool(m.is_winding_consistent)) for m in components(mesh))


def cluster(mesh, fraction):
    validate(mesh)
    if mesh.visual.kind is not None:
        raise ValueError('geometry-only; material or color transfer not implemented')
    if not np.isfinite(fraction) or not 0 < fraction < 1:
        raise ValueError('invalid cell fraction')
    pieces=[]
    for part in components(mesh):
        if len(part.faces) <= 64:
            pieces.append(part.copy()); continue
        v=np.asarray(part.vertices); step=np.linalg.norm(part.extents)*fraction
        keys=np.floor((v-v.min(axis=0))/step+.5).astype(np.int64)
        _, index=np.unique(keys,axis=0,return_inverse=True)
        count=np.bincount(index)
        centers=np.column_stack([np.bincount(index,weights=v[:,i])/count for i in range(3)])
        f=index[part.faces]; f=f[(f[:,0]!=f[:,1])&(f[:,1]!=f[:,2])&(f[:,0]!=f[:,2])]
        _, keep=np.unique(np.sort(f,axis=1),axis=0,return_index=True)
        if not len(keep): raise ValueError('component collapsed')
        out=trimesh.Trimesh(vertices=centers,faces=f[np.sort(keep)],process=False)
        out.remove_unreferenced_vertices(); pieces.append(out)
    return trimesh.util.concatenate(pieces)


def optimize(source, fractions=(.025,.04,.06,.08), regions=None, p95_limit=.01, detail_limit=.05):
    validate(source)
    if source.visual.kind is not None: raise ValueError('geometry-only input required')
    original=signature(source); best=source; reports=[]
    for fraction in fractions:
        row={'fraction':fraction,'passed':False}
        try:
            candidate=cluster(source,fraction); row['triangles']=len(candidate.faces)
            if len(candidate.faces)>=len(source.faces): row['reason']='no_reduction'
            elif signature(candidate)!=original: row['reason']='topology_changed'
            else:
                g=compare(source,candidate,128,p95_limit,require_watertight=source.is_watertight)
                row['global']=g
                if not g['passed']: row['reason']='global_fidelity'
                else:
                    d=audit(source,candidate,regions,detail_limit); row['detail']=d
                    if not d['passed']: row['reason']='local_detail'
                    else:
                        row['passed']=True
                        if len(candidate.faces)<len(best.faces): best=candidate
        except (ValueError,RuntimeError) as e: row['reason']='uncertified: '+str(e)
        reports.append(row)
    return best,dict(original_triangles=len(source.faces),selected_triangles=len(best.faces),fallback=best is source,reports=reports,visualApproved=False)


def self_test():
    sphere=trimesh.creation.icosphere(subdivisions=2)
    pin=trimesh.creation.box(extents=[.03,.03,.3]); pin.apply_translation([0,0,1.2])
    source=trimesh.util.concatenate([sphere,pin]); original=source.vertices.copy()
    result,r=optimize(source)
    assert not r['fallback']; assert len(result.faces)<len(source.faces)
    assert signature(result)==signature(source); assert np.array_equal(source.vertices,original)
    assert min(len(m.faces) for m in components(result))==12
    assert any(row['passed'] for row in r['reports']); assert not r['visualApproved']
    untouched,fallback=optimize(source,fractions=(.001,))
    assert untouched is source; assert fallback['fallback']
    colored=sphere.copy(); colored.visual.vertex_colors=[255,0,0,255]
    try: optimize(colored)
    except ValueError: pass
    else: raise AssertionError('color loss allowed')
    print(json.dumps({'assertions':10,'report':r},indent=2))


if __name__=='__main__': self_test()
