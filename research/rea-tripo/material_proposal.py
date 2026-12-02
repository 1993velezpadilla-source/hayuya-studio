"""Offline swatch-guided Lab color proposals, not semantic material recognition."""
import argparse, json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from material_regions import build


def propose(image, swatches, max_distance=12., margin=4.):
    if not isinstance(image, Image.Image) or image.mode != 'RGBA':
        raise ValueError('RGBA reference required')
    if not np.isfinite(max_distance) or not np.isfinite(margin) or max_distance<=0 or margin<=0:
        raise ValueError('invalid thresholds')
    rgba=np.asarray(image); h,w=rgba.shape[:2]
    lab=cv2.cvtColor(rgba[:,:,:3].astype(np.float32)/255,cv2.COLOR_RGB2LAB)
    foreground=rgba[:,:,3]>=240
    best=np.full((h,w),np.inf,np.float32); second=best.copy()
    labels=np.zeros((h,w),np.int32)
    if len(swatches)<2: raise ValueError('two or more labeled materials required')
    for ident, boxes in sorted(swatches.items()):
        if type(ident) is not int or not 0<ident<=2147483647 or not boxes:
            raise ValueError('invalid material ID or boxes')
        d=np.full((h,w),np.inf,np.float32)
        for box in boxes:
            if len(box)!=4 or any(type(x) is not int for x in box): raise ValueError('invalid swatch box')
            x,y,x2,y2=box
            if not 0<=x<x2<=w or not 0<=y<y2<=h or not foreground[y:y2,x:x2].all():
                raise ValueError('swatch must be inside opaque foreground')
            center=np.median(lab[y:y2,x:x2].reshape(-1,3),axis=0)
            d=np.minimum(d,np.linalg.norm(lab-center,axis=2))
        better=d<best
        second=np.where(better,best,np.minimum(second,d)); best=np.minimum(best,d)
        labels[better]=ident
    accept=foreground&(best<=max_distance)&((second-best)>=margin)
    labels[~accept]=0
    return labels,dict(opaque=int(foreground.sum()),proposed=int(accept.sum()),
        unknown=int(np.sum(foreground&~accept)),max_distance=max_distance,margin=margin,
        visualApproved=False,scope='color similarity only; artist review required')


def self_test():
    a=np.zeros((4,8,4),np.uint8); a[:]=[100,60,30,255]; a[:,4:]=[30,90,150,255]
    a[3,0]=[100,60,30,0]; a[3,1]=[0,255,0,255]
    image=Image.fromarray(a); sw={1:[[0,0,2,2]],2:[[5,0,7,2]]}
    labels,r=propose(image,sw)
    assert labels[0,0]==1; assert labels[0,5]==2
    assert labels[3,0]==0; assert labels[3,1]==0
    assert r['opaque']==31; assert r['proposed']==30; assert r['unknown']==1
    assert not r['visualApproved']
    tied,_=propose(image,{1:sw[1],2:sw[1]}); assert not tied.any()
    color,orm,_,report=build(image,labels,{1:'leather',2:'matte_metal'})
    assert np.array_equal(np.asarray(color),a); assert report['unresolved']==1
    assert orm.getpixel((5,0))==(255,166,255)
    try: propose(image,{1:[[0,3,1,4]],2:sw[2]})
    except ValueError: pass
    else: raise AssertionError('transparent swatch accepted')
    print('PASS: 13 assertions')


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--self-test',action='store_true'); p.add_argument('--image',type=Path); p.add_argument('--config',type=Path); p.add_argument('--out',type=Path); a=p.parse_args()
    if a.self_test: self_test(); return
    if not (a.image and a.config and a.out): p.error('image, config and out required')
    config=json.loads(a.config.read_text()); sw={int(k):v for k,v in config['swatches'].items()}; materials={int(k):v for k,v in config['materials'].items()}
    with Image.open(a.image) as im: image=im.convert('RGBA')
    labels,report=propose(image,sw,config.get('max_distance',12.),config.get('margin',4.))
    _,orm,coverage,material_report=build(image,labels,materials)
    a.out.mkdir(parents=True,exist_ok=True); np.save(a.out/'labels.npy',labels); orm.save(a.out/'orm.png'); coverage.save(a.out/'coverage.png')
    result={'proposal':report,'materials':material_report}; (a.out/'report.json').write_text(json.dumps(result,indent=2)+'\n'); print(json.dumps(result,indent=2))


if __name__=='__main__': main()
