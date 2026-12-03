"""Guarded weld for vertex-colored neural meshes, never fill holes."""
import numpy as np
import trimesh


def metrics(mesh):
    counts=np.bincount(mesh.edges_unique_inverse)
    return dict(vertices=len(mesh.vertices),triangles=len(mesh.faces),boundary_edges=int((counts==1).sum()),nonmanifold_edges=int((counts>2).sum()),watertight=bool(mesh.is_watertight),components=len(trimesh.graph.connected_components(mesh.face_adjacency,nodes=np.arange(len(mesh.faces)))))


def weld(mesh,digits=5,max_shift=1e-5,max_color_delta=1):
    if mesh.visual.kind!='vertex' or not len(mesh.faces) or not np.isfinite(mesh.vertices).all():
        raise ValueError('finite vertex-colored mesh required')
    v=np.asarray(mesh.vertices); c=np.asarray(mesh.visual.vertex_colors)
    _,idx,inv=np.unique(np.round(v,digits),axis=0,return_index=True,return_inverse=True)
    shift=float(np.linalg.norm(v-v[idx[inv]],axis=1).max())
    delta=int(np.abs(c.astype(int)-c[idx[inv]].astype(int)).max())
    if shift>max_shift or delta>max_color_delta: raise ValueError('weld exceeds fidelity budget')
    out=trimesh.Trimesh(vertices=v[idx],faces=inv[mesh.faces],vertex_colors=c[idx],process=False)
    out.update_faces(out.nondegenerate_faces()); out.update_faces(out.unique_faces()); out.remove_unreferenced_vertices()
    before=metrics(mesh); after=metrics(out)
    if after['nonmanifold_edges']>before['nonmanifold_edges'] or after['boundary_edges']>before['boundary_edges'] or after['components']!=before['components'] or after['triangles']<.999*before['triangles']:
        raise ValueError('weld worsens topology or exceeds triangle loss budget')
    return out,dict(before=before,after=after,max_displacement=shift,max_rgba_delta=delta,filled_faces=0,visualApproved=False)
