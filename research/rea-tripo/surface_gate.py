"""Audit UV and decoded PBR maps on local GLB meshes; never certify art quality."""
import argparse, json
from pathlib import Path
import numpy as np
import trimesh
from PIL import Image


def inspect_surface(path, target=4096):
    if target not in (2048, 4096, 8192):
        raise ValueError('unsupported texture target')
    scene = trimesh.load(path, force='scene', process=False)
    rows = []
    for name, mesh in scene.geometry.items():
        if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
            continue
        errors, warnings, maps = [], [], {}
        uv = getattr(mesh.visual, 'uv', None)
        valid = uv is not None and np.shape(uv) == (len(mesh.vertices), 2) and np.isfinite(uv).all()
        collapsed = None
        if valid:
            uv = np.asarray(uv)
            t = uv[mesh.faces]
            a, b = t[:,1] - t[:,0], t[:,2] - t[:,0]
            collapsed = float(np.mean(np.abs(a[:,0]*b[:,1]-a[:,1]*b[:,0]) <= 1e-12))
            if collapsed > .01: errors.append('collapsed_uv_triangles')
            if np.any((uv < -1e-6) | (uv > 1+1e-6)): warnings.append('uv_outside_unit_square')
        else:
            errors.append('missing_or_invalid_uv')
        material = getattr(mesh.visual, 'material', None)
        for role in ('baseColorTexture','metallicRoughnessTexture','normalTexture'):
            image = getattr(material, role, None)
            if image is None:
                errors.append('missing_'+role)
                continue
            if not isinstance(image, Image.Image):
                errors.append('unsupported_'+role)
                continue
            image.load()
            rgb = image.convert('RGB')
            extrema = rgb.getextrema()
            uniform = all(lo == hi for lo, hi in extrema)
            maps[role] = dict(size=list(image.size),uniform=uniform)
            if min(image.size) < target: errors.append('below_target_'+role)
            # A uniform roughness or flat normal can be legitimate. Do not reject on that alone.
            if uniform: warnings.append('uniform_'+role)
            if role == 'baseColorTexture' and 'A' in image.getbands():
                alpha = image.getchannel('A')
                maps[role]['alpha_range'] = list(alpha.getextrema())
                if alpha.getextrema()[1] == 0: errors.append('fully_transparent_baseColor')
        rows.append(dict(mesh=name, triangles=len(mesh.faces), collapsed_uv_fraction=collapsed,
                         maps=maps,errors=errors,warnings=warnings,passed=not errors))
    if not rows: raise ValueError('no triangle meshes')
    return dict(target=target,passed=all(r['passed'] for r in rows),meshes=rows,
                visualApproved=False,scope='loaded mesh UV collapse and decoded texture dimensions; not overlap, material fidelity or native detail')


def self_test():
    from tempfile import TemporaryDirectory
    def fixture(path, uv=True, collapse=False, normal=True, alpha=255, size=2048):
        m=trimesh.Trimesh(vertices=[[0,0,0],[1,0,0],[1,1,0],[0,1,0]],faces=[[0,1,2],[0,2,3]],process=False)
        if uv:
            base=Image.new('RGBA',(size,size),(180,100,70,alpha))
            mr=Image.new('RGB',(size,size),(255,180,0))
            nm=Image.new('RGB',(size,size),(128,128,255)) if normal else None
            mat=trimesh.visual.material.PBRMaterial(baseColorTexture=base,metallicRoughnessTexture=mr,normalTexture=nm)
            coords=np.zeros((4,2)) if collapse else np.array([[0,0],[1,0],[1,1],[0,1]])
            m.visual=trimesh.visual.texture.TextureVisuals(uv=coords,material=mat)
        m.export(path)
    with TemporaryDirectory() as d:
        p=Path(d)/'fixture.glb'
        fixture(p); good=inspect_surface(p,2048)
        assert good['passed']; assert not good['visualApproved']
        assert good['meshes'][0]['collapsed_uv_fraction']==0
        assert 'uniform_normalTexture' in good['meshes'][0]['warnings']
        assert not inspect_surface(p,4096)['passed']
        fixture(p,collapse=True); assert 'collapsed_uv_triangles' in inspect_surface(p,2048)['meshes'][0]['errors']
        fixture(p,normal=False); assert 'missing_normalTexture' in inspect_surface(p,2048)['meshes'][0]['errors']
        fixture(p,alpha=0); assert 'fully_transparent_baseColor' in inspect_surface(p,2048)['meshes'][0]['errors']
        fixture(p,uv=False); assert 'missing_or_invalid_uv' in inspect_surface(p,2048)['meshes'][0]['errors']
    print('PASS: 9 synthetic GLB assertions')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('glb',nargs='?',type=Path); p.add_argument('--target',type=int,default=4096); p.add_argument('--self-test',action='store_true'); a=p.parse_args()
    if a.self_test: self_test()
    elif a.glb:
        r=inspect_surface(a.glb,a.target); print(json.dumps(r,indent=2)); raise SystemExit(0 if r['passed'] else 3)
    else: p.error('GLB or --self-test required')
