"""Measure topology and sampled surface deviation before/after mesh reduction."""
import argparse
import json
from pathlib import Path
import numpy as np
import trimesh


def validate(mesh):
    if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces) or not len(mesh.vertices):
        raise ValueError('expected nonempty triangle mesh')
    if not np.isfinite(mesh.vertices).all() or mesh.faces.min() < 0 or mesh.faces.max() >= len(mesh.vertices):
        raise ValueError('invalid mesh coordinates or indices')
    if not np.isfinite(mesh.area_faces).all() or mesh.area <= 0:
        raise ValueError('invalid surface area')


def topology(mesh):
    validate(mesh)
    counts = np.bincount(mesh.edges_unique_inverse)
    # Use a relative area threshold; open edges are telemetry, not universally invalid.
    scale = float(np.linalg.norm(mesh.extents))
    degenerate = mesh.area_faces <= max(scale**2 * 1e-12, 1e-30)
    return dict(triangles=len(mesh.faces), vertices=len(mesh.vertices),
                boundary_edges=int(np.sum(counts == 1)), nonmanifold_edges=int(np.sum(counts > 2)),
                degenerate_faces=int(degenerate.sum()), watertight=bool(mesh.is_watertight))


def sample(mesh, count, seed):
    rng = np.random.default_rng(seed)
    indices = rng.choice(len(mesh.faces), size=count, p=mesh.area_faces / mesh.area)
    s = np.sqrt(rng.random(count)); t = rng.random(count)
    weights = np.column_stack([1-s, s*(1-t), s*t])
    return np.einsum('ij,ijk->ik', weights, mesh.triangles[indices])


def distances(points, target):
    # R-tree backend scales to large meshes; a bounded exact fallback works offline.
    try:
        return trimesh.proximity.closest_point(target, points)[1]
    except ModuleNotFoundError as exc:
        if exc.name != 'rtree': raise
        if len(points)*len(target.faces) > 12_000_000:
            raise RuntimeError('install rtree for this mesh size; no approximate pass issued') from exc
        block = max(1, min(32, 120_000 // len(target.faces)))
        return np.concatenate([trimesh.proximity.closest_point_naive(target, points[i:i+block])[1]
                               for i in range(0,len(points),block)])


def compare(source, candidate, samples=512, p95_limit=.01, require_watertight=False):
    if type(samples) is not int or not 32 <= samples <= 8192 or not np.isfinite(p95_limit) or p95_limit <= 0:
        raise ValueError('invalid comparison settings')
    a,b = topology(source),topology(candidate)
    scale = float(np.linalg.norm(source.extents))
    if scale <= 0: raise ValueError('invalid source scale')
    def direction(x,y,seed):
        values = distances(sample(x,samples,seed),y)/scale
        return dict(mean=float(np.mean(values)),p95=float(np.percentile(values,95)),sample_max=float(np.max(values)))
    ab = direction(source,candidate,42); ba = direction(candidate,source,43)
    reasons=[]
    if max(ab['p95'],ba['p95']) > p95_limit: reasons.append('surface_deviation')
    if b['nonmanifold_edges'] > a['nonmanifold_edges']: reasons.append('increased_nonmanifold_edges')
    if b['degenerate_faces'] > a['degenerate_faces']: reasons.append('increased_degenerate_faces')
    if require_watertight and not b['watertight']: reasons.append('not_watertight')
    return dict(source=a,candidate=b,source_to_candidate=ab,candidate_to_source=ba,
                triangle_reduction=1-b['triangles']/a['triangles'],sample_count_per_direction=samples,
                p95_limit=p95_limit,passed=not reasons,reasons=reasons,visualApproved=False,
                scope='sampled point-to-surface distances normalized by source bounding-box diagonal; common coordinates required; no texture comparison')


def load(path):
    scene = trimesh.load(path, force='scene', process=False)
    return scene.to_mesh()


def self_test():
    a=trimesh.creation.icosphere(subdivisions=3); b=trimesh.creation.icosphere(subdivisions=2)
    same=compare(a,a,128); reduced=compare(a,b,128)
    assert same['passed']; assert same['source_to_candidate']['p95']<1e-9
    assert reduced['triangle_reduction']==.75; assert reduced['passed']
    assert reduced['candidate']['watertight']; assert not reduced['visualApproved']
    moved=b.copy(); moved.apply_translation([.25,0,0]); bad=compare(a,moved,128)
    assert not bad['passed']; assert 'surface_deviation' in bad['reasons']
    open_mesh=b.copy(); open_mesh.update_faces(np.arange(len(b.faces))!=0)
    opened=compare(a,open_mesh,128,require_watertight=True)
    assert opened['candidate']['boundary_edges']==3; assert 'not_watertight' in opened['reasons']
    invalid=trimesh.Trimesh(vertices=[[0,0,0],[1,0,0],[2,0,0]],faces=[[0,1,2]],process=False)
    try: topology(invalid)
    except ValueError: pass
    else: raise AssertionError('zero-area accepted')
    assert compare(a,b,128)==reduced
    print(json.dumps({'assertions':12,'identical':same,'reduced':reduced,'translated':bad,'open':opened},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('source',nargs='?',type=Path); p.add_argument('candidate',nargs='?',type=Path); p.add_argument('--samples',type=int,default=512); p.add_argument('--p95-limit',type=float,default=.01); p.add_argument('--watertight',action='store_true'); p.add_argument('--self-test',action='store_true'); args=p.parse_args()
    if args.self_test: self_test()
    elif args.source and args.candidate:
        r=compare(load(args.source),load(args.candidate),args.samples,args.p95_limit,args.watertight); print(json.dumps(r,indent=2)); raise SystemExit(0 if r['passed'] else 3)
    else: p.error('source and candidate required')
