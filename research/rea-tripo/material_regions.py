"""Author-directed PBR material masks; no neural classification or measured BRDF."""
import numpy as np
from PIL import Image

# Editable artistic defaults, not measured material properties.
PRESETS = {'wood':(.78,0.), 'leather':(.65,0.), 'stone':(.88,0.),
           'cloth':(.85,0.), 'polished_metal':(.25,1.), 'matte_metal':(.65,1.),
           'ceramic':(.35,0.), 'plastic':(.45,0.), 'organic':(.72,0.)}


def build(base, labels, materials, ao=None):
    """Integer labels: 0=unknown; positive IDs explicitly assigned to materials.
    Unknowns remain uncovered. ORM uses linear 8-bit channels and neutral AO
    if no geometric AO supplied. Coverage is separate from glTF ORM.
    """
    if not isinstance(base,Image.Image) or base.mode not in ('RGB','RGBA'):
        raise ValueError('RGB or RGBA base required')
    a=np.asarray(base.convert('RGBA')); labels=np.asarray(labels)
    if labels.shape!=a.shape[:2] or labels.dtype.kind not in 'iu' or np.any(labels<0):
        raise ValueError('invalid label atlas')
    if ao is not None and (not isinstance(ao,Image.Image) or ao.mode!='L' or ao.size!=base.size):
        raise ValueError('invalid AO map')
    foreground=a[:,:,3]>0
    if np.any((labels>0)&~foreground): raise ValueError('material outside foreground')
    orm=np.zeros((*labels.shape,3),np.uint8); orm[:]=[255,255,0]
    if ao is not None: orm[:,:,0]=np.asarray(ao)
    coverage=np.zeros(labels.shape,np.uint8); rows=[]
    for ident in np.unique(labels):
        if ident==0: continue
        if int(ident) not in materials: raise ValueError('unassigned positive material ID')
        spec=materials[int(ident)]
        if isinstance(spec,str):
            if spec not in PRESETS: raise ValueError('unknown preset')
            rough,metal=PRESETS[spec]; origin='artist_preset'
        else:
            rough,metal=spec; origin='artist_override'
        if not all(np.isfinite(x) and 0<=x<=1 for x in (rough,metal)):
            raise ValueError('material values out of range')
        mask=labels==ident; orm[mask,1]=round(rough*255); orm[mask,2]=round(metal*255)
        coverage[mask]=255
        rows.append(dict(id=int(ident),roughness=float(rough),metallic=float(metal),pixels=int(mask.sum()),origin=origin))
    unresolved=int(np.sum(foreground&(coverage==0)))
    return base.copy(),Image.fromarray(orm),Image.fromarray(coverage),dict(
        regions=rows,unresolved=unresolved,complete=unresolved==0 and bool(foreground.any()),
        ao_source='supplied' if ao is not None else 'neutral_default',visualApproved=False,
        scope='explicit region labels and artistic parameters; not inferred physical properties')


def self_test():
    base=Image.new('RGBA',(4,4),(12,34,56,255)); base.putpixel((3,3),(1,2,3,0))
    labels=np.zeros((4,4),np.int32); labels[:2]=1; labels[2,:]=2
    color,orm,mask,r=build(base,labels,{1:'wood',2:'polished_metal'})
    assert np.array_equal(np.asarray(color),np.asarray(base))
    assert orm.getpixel((0,0))==(255,199,0)
    assert orm.getpixel((0,2))==(255,64,255)
    assert mask.getpixel((0,3))==0 and r['unresolved']==3
    assert not r['complete'] and not r['visualApproved']
    assert r['ao_source']=='neutral_default'
    labels[3,:3]=3; ao=Image.new('L',(4,4),77)
    _,orm,_,r=build(base,labels,{1:'wood',2:'polished_metal',3:(.4,.2)},ao)
    assert r['complete']; assert orm.getpixel((0,3))==(77,102,51)
    assert r['regions'][2]['origin']=='artist_override'
    for lab,mat in [(labels,{1:'wood'}),(labels,{1:'wood',2:'polished_metal',3:(2,0)}),(labels.astype(float),{}),(np.ones_like(labels),{1:'wood'})]:
        try: build(base,lab,mat)
        except ValueError: pass
        else: raise AssertionError('invalid region accepted')
    print('PASS: 13 synthetic material-region checks')


if __name__=='__main__': self_test()
