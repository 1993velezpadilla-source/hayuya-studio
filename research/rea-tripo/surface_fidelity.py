"""Conservative Taubin smoothing for closed vertex-colored candidate meshes."""
import numpy as np
import trimesh
from scipy.sparse import coo_matrix


def roughness(mesh):
    angles=mesh.face_adjacency_angles
    weights=mesh.area_faces[mesh.face_adjacency].min(axis=1)
    return float(np.sqrt(np.average(angles**2,weights=weights)))


def refine(mesh, iterations=3, max_fraction=.0015):
    if (mesh.visual.kind!='vertex' or not mesh.is_watertight or not mesh.is_winding_consistent
        or mesh.volume<=0 or not np.isfinite(mesh.vertices).all()):
        raise ValueError('closed oriented vertex-colored mesh required')
    if type(iterations) is not int or not 1<=iterations<=8 or not 0<max_fraction<=.005:
        raise ValueError('invalid smoothing budget')
    v=np.asarray(mesh.vertices); f=np.asarray(mesh.faces); colors=np.asarray(mesh.visual.vertex_colors)
    edges=mesh.edges_unique; n=len(v)
    a=coo_matrix((np.ones(2*len(edges)),(np.r_[edges[:,0],edges[:,1]],np.r_[edges[:,1],edges[:,0]])),shape=(n,n)).tocsr()
    degree=np.asarray(a.sum(axis=1)).ravel()
    if np.any(degree==0): raise ValueError('isolated vertex')
    limit=float(np.linalg.norm(np.ptp(v,axis=0))*max_fraction)
    tri=v[f]
    longest=np.linalg.norm(tri-np.roll(tri,1,axis=1),axis=2).max(axis=1)
    altitude=2*mesh.area_faces/longest
    local=np.full(n,limit)
    np.minimum.at(local,f.ravel(),np.repeat(.15*altitude,3))
    normals=mesh.vertex_normals
    p=v.copy()
    for _ in range(iterations):
        for factor in (.35,-.37):
            lap=a@p/degree[:,None]-p
            p+=factor*np.einsum('ij,ij->i',lap,normals)[:,None]*normals
            delta=p-v; norm=np.linalg.norm(delta,axis=1)
            p=v+delta*np.minimum(1,local/np.maximum(norm,1e-30))[:,None]
    out=trimesh.Trimesh(vertices=p,faces=f.copy(),vertex_colors=colors.copy(),process=False)
    dot=np.einsum('ij,ij->i',mesh.face_normals,out.face_normals)
    volume_change=abs(out.volume/mesh.volume-1)
    r0,r1=roughness(mesh),roughness(out)
    if (not out.is_watertight or not out.is_winding_consistent or out.euler_number!=mesh.euler_number
        or np.any(dot<=0) or volume_change>.005 or r1>=r0 or np.min(out.area_faces)<=0):
        raise ValueError('candidate failed topology, face orientation, volume or roughness gate')
    return out,dict(iterations=iterations,max_displacement=float(np.linalg.norm(p-v,axis=1).max()),displacement_budget=limit,relative_volume_change=volume_change,roughness_before_rad=r0,roughness_after_rad=r1,min_face_normal_dot=float(dot.min()),unweighted_before_rad=float(np.sqrt(np.mean(mesh.face_adjacency_angles**2))),unweighted_after_rad=float(np.sqrt(np.mean(out.face_adjacency_angles**2))),euler=int(out.euler_number),triangles=len(f),colors_exact=bool(np.array_equal(colors,out.visual.vertex_colors)),visualApproved=False)
