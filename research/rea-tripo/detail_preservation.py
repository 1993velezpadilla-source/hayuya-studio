"""Protect small components and explicitly marked face regions from simplification."""
import json
import numpy as np
import trimesh
from geometry_fidelity import validate, distances


def audit(source, candidate, regions=None, limit=.05, budget=12000):
    validate(source); validate(candidate)
    if not np.isfinite(limit) or not 0 < limit <= 1 or type(budget) is not int or budget < 1:
        raise ValueError('invalid settings')
    components = trimesh.graph.connected_components(source.face_adjacency, nodes=np.arange(len(source.faces)))
    groups = [(f'component:{i}', ids) for i, ids in enumerate(components)]
    for name, ids in (regions or {}).items():
        groups.append((f'protected:{name}', ids))
    rows = []
    used = 0
    for name, ids in groups:
        ids = np.asarray(ids)
        if ids.ndim != 1 or not len(ids) or ids.dtype.kind not in 'iu' or ids.min() < 0 or ids.max() >= len(source.faces):
            raise ValueError('invalid protected face indices')
        triangles = source.triangles[np.unique(ids)]
        vertices = np.unique(triangles.reshape(-1,3), axis=0)
        scale = float(np.linalg.norm(np.ptp(vertices, axis=0)))
        if scale <= 0: raise ValueError('zero region scale')
        # Include every region vertex, edge midpoint and face centroid, not area-weighted random samples.
        edges = np.unique(np.concatenate([(triangles[:,i]+triangles[:,(i+1)%3])/2 for i in range(3)]), axis=0)
        points = np.concatenate([vertices, edges, triangles.mean(axis=1)])
        used += len(points)
        if used > budget: raise RuntimeError('detail sample budget exceeded; no pass issued')
        d = distances(points,candidate)/scale
        rows.append(dict(region=name, samples=len(points), local_scale=scale, maximum=float(d.max()), passed=bool(d.max() <= limit)))
    return dict(passed=all(r['passed'] for r in rows), regions=rows, limit=limit, samples=used, visualApproved=False)


def select(source, candidates, regions=None, limit=.05):
    """Return least-triangle passing candidate, or untouched source if none pass."""
    reports=[]
    for i, mesh in sorted(enumerate(candidates), key=lambda item: len(item[1].faces)):
        report=audit(source,mesh,regions,limit)
        reports.append(dict(candidate=i, triangles=len(mesh.faces), audit=report))
        if report['passed']:
            return mesh, dict(selected=i, reports=reports, visualApproved=False)
    return source, dict(selected=None, reports=reports, visualApproved=False)


def self_test():
    body=trimesh.creation.box(extents=[2,2,2])
    pin=trimesh.creation.box(extents=[.03,.03,.3]); pin.apply_translation([.4,0,1.25])
    source=trimesh.util.concatenate([body,pin])
    same=audit(source,source); missing=audit(source,body)
    assert same['passed']; assert len(same['regions'])==2
    assert not missing['passed']; assert missing['regions'][0]['passed']; assert not missing['regions'][1]['passed']
    moved=pin.copy(); moved.apply_translation([.04,0,0]); changed=trimesh.util.concatenate([body,moved]); assert not audit(source,changed)['passed']
    marked=audit(source,source,{'pin':list(range(12,24))}); assert len(marked['regions'])==3; assert marked['passed']
    chosen,report=select(source,[body,source]); assert chosen is source; assert report['selected']==1
    chosen,report=select(source,[body]); assert chosen is source; assert report['selected'] is None
    # Attached spike is one component; explicit marking makes tolerance local.
    attached=trimesh.Trimesh(vertices=[[0,0,0],[10,0,0],[0,10,0],[.1,.1,.2]],faces=[[0,1,2],[0,3,1],[0,2,3],[1,3,2]],process=False)
    assert audit(attached,attached,{'tip':[1]})['passed']
    try: audit(source,source,{'bad':[99]})
    except ValueError: pass
    else: raise AssertionError('bad region accepted')
    try: audit(source,source,budget=1)
    except RuntimeError: pass
    else: raise AssertionError('budget bypass')
    print(json.dumps({'assertions':15,'missing_detail':missing,'intact':same},indent=2))


if __name__=='__main__': self_test()
