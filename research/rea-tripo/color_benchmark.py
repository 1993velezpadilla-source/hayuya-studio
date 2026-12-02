import hashlib, json, struct, sys, io, tempfile
from pathlib import Path
from PIL import Image

CASES = [('objects','easy','mug','1000270681.png'),('objects','medium','boot','1000270680.png'),('objects','hard','bicycle','1000270679.png'),('objects','extreme','mask','1000270682.png'),('characters','easy','robot','1000270685.png'),('characters','medium','fox','1000270684.png'),('characters','hard','reptile','1000270686.png'),('characters','extreme','insect','1000270683.png')]

def inventory(root):
    result=[]
    for group,level,name,filename in CASES:
        p=root/filename
        with Image.open(p) as im:
            im.load(); width,height=im.size
            result.append(dict(group=group,difficulty=level,name=name,file=filename,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),width=width,height=height,mode=im.mode,alpha='A' in im.getbands(),generation='not_run'))
    return result

def inspect_color(path):
    raw=path.read_bytes()
    if len(raw)<28 or raw[:4]!=b'glTF' or struct.unpack_from('<II',raw,4)!=(2,len(raw)):
        raise ValueError('invalid GLB')
    n,kind=struct.unpack_from('<II',raw,12)
    if kind!=0x4e4f534a or n+28>len(raw): raise ValueError('invalid JSON chunk')
    doc=json.loads(raw[20:20+n]); size,kind=struct.unpack_from('<II',raw,20+n)
    if kind!=0x004e4942 or 28+n+size!=len(raw): raise ValueError('invalid BIN chunk')
    binary=raw[28+n:]
    def texture(info,attrs):
        if not info or 'TEXCOORD_'+str(info.get('texCoord',0)) not in attrs: return None
        im=doc['images'][doc['textures'][info['index']]['source']]
        if 'bufferView' not in im: raise ValueError('external texture unsupported')
        v=doc['bufferViews'][im['bufferView']]; start=v.get('byteOffset',0); end=start+v['byteLength']
        if v['buffer']!=0 or start<0 or end>len(binary): raise ValueError('bad texture range')
        with Image.open(io.BytesIO(binary[start:end])) as image:
            image.load(); rgb=image.convert('RGB'); extrema=rgb.getextrema()
            return {'size':list(rgb.size),'uniform':all(lo==hi for lo,hi in extrema)}
    rows=[]
    for mesh in doc.get('meshes',[]):
        for p in mesh.get('primitives',[]):
            attrs=p.get('attributes',{}); mat=doc['materials'][p['material']] if 'material' in p else {}; pbr=mat.get('pbrMetallicRoughness',{})
            maps={role:texture(info,attrs) for role,info in [('baseColor',pbr.get('baseColorTexture')),('metallicRoughness',pbr.get('metallicRoughnessTexture')),('normal',mat.get('normalTexture'))]}
            rows.append({'vertex_color_declared':'COLOR_0' in attrs,'base_color_factor':pbr.get('baseColorFactor'),'maps':maps,'all_three_maps':all(x is not None for x in maps.values())})
    if not rows: raise ValueError('no mesh primitives')
    return {'primitives':rows,'visualApproved':False,'scope':'decoded embedded texture pixels and declared vertex colors; no visual fidelity claim'}

def self_test():
    import trimesh, numpy as np
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'mesh.glb'; m=trimesh.creation.box(); m.export(p)
        plain=inspect_color(p)['primitives'][0]; assert not plain['vertex_color_declared']; assert not plain['all_three_maps']
        m.visual.vertex_colors=np.tile([255,0,0,255],(len(m.vertices),1)); m.export(p)
        assert inspect_color(p)['primitives'][0]['vertex_color_declared']
        m=trimesh.creation.box(); img=Image.new('RGB',(8,8),'red'); img.putpixel((0,0),(0,0,255)); flat=Image.new('RGB',(8,8),(128,128,255))
        material=trimesh.visual.material.PBRMaterial(baseColorTexture=img,metallicRoughnessTexture=flat,normalTexture=flat)
        m.visual=trimesh.visual.texture.TextureVisuals(uv=np.zeros((len(m.vertices),2)),material=material); m.export(p)
        row=inspect_color(p)['primitives'][0]; assert row['all_three_maps']; assert not row['maps']['baseColor']['uniform']; assert row['maps']['normal']['uniform']; assert row['maps']['baseColor']['size']==[8,8]
    print('PASS: 7 synthetic GLB checks; not neural outputs')

if __name__=='__main__':
    if sys.argv[1]=='--self-test': self_test()
    elif sys.argv[1]=='--inspect': print(json.dumps(inspect_color(Path(sys.argv[2])),indent=2))
    else: print(json.dumps(inventory(Path(sys.argv[1])),indent=2))
