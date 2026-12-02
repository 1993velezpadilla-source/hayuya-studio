"""Swatch-guided local texture proposals, not measured reflectivity or semantic AI."""
import cv2
import numpy as np
from PIL import Image


def features(image, window=9, texture_weight=2.):
    if image.mode != 'RGBA' or type(window) is not int or not 3<=window<=31 or window%2!=1 or not np.isfinite(texture_weight) or texture_weight<0:
        raise ValueError('invalid image or feature settings')
    a=np.asarray(image); valid=a[:,:,3]>=240
    lab=cv2.cvtColor(a[:,:,:3].astype(np.float32)/255,cv2.COLOR_RGB2LAB)
    def mean(x): return cv2.boxFilter(x,-1,(window,window),normalize=True,borderType=cv2.BORDER_REFLECT)
    light=lab[:,:,0]; avg=mean(light); std=np.sqrt(np.maximum(0,mean(light*light)-avg*avg))
    # Reject neighborhoods crossing the alpha boundary rather than learning background texture.
    interior=mean(valid.astype(np.float32))>=1-1e-6
    f=np.dstack([mean(lab),std*texture_weight])
    return f,interior & valid


def propose(image, swatches, max_distance=12., margin=4., window=9, texture_weight=2.):
    if not np.isfinite(max_distance) or not np.isfinite(margin) or min(max_distance,margin)<=0 or len(swatches)<2:
        raise ValueError('invalid proposal settings')
    f,valid=features(image,window,texture_weight); h,w=valid.shape
    best=np.full((h,w),np.inf,np.float32); second=best.copy(); labels=np.zeros((h,w),np.int32)
    for ident,boxes in sorted(swatches.items()):
        if type(ident) is not int or not 0<ident<=2147483647 or not boxes: raise ValueError('invalid class')
        d=np.full((h,w),np.inf,np.float32)
        for x,y,x2,y2 in boxes:
            if not 0<=x<x2<=w or not 0<=y<y2<=h or not valid[y:y2,x:x2].all(): raise ValueError('swatch crosses unsupported neighborhood')
            center=np.median(f[y:y2,x:x2].reshape(-1,4),axis=0)
            d=np.minimum(d,np.linalg.norm(f-center,axis=2))
        better=d<best; second=np.where(better,best,np.minimum(second,d)); best=np.minimum(best,d); labels[better]=ident
    accepted=valid&(best<=max_distance)&(second-best>=margin); labels[~accepted]=0
    opaque=int(np.sum(np.asarray(image)[:,:,3]>=240))
    return labels,dict(opaque=opaque,proposed=int(accepted.sum()),unknown=opaque-int(accepted.sum()),eligible=int(valid.sum()),visualApproved=False,scope='local Lab mean and luminance variance; no reflectivity measurement')


def self_test():
    a=np.full((64,96,4),255,np.uint8); a[:,:,:3]=128
    y,x=np.indices((64,48)); a[:,48:,:3]=np.where((x+y)%2,98,158)[:,:,None]
    im=Image.fromarray(a); sw={1:[[12,12,24,24]],2:[[64,12,76,24]]}
    labels,r=propose(im,sw)
    assert np.all(labels[12:52,12:36]==1)
    assert np.all(labels[12:52,60:84]==2)
    assert r['proposed']>0 and not r['visualApproved']
    assert np.array_equal(labels,propose(im,sw)[0])
    assert not propose(im,{1:sw[1],2:sw[1]})[0].any()
    a[30:34,30:34,3]=0; im=Image.fromarray(a); labels,r=propose(im,sw)
    assert labels[29,29]==0 and labels[31,31]==0
    try: propose(im,{1:[[30,30,34,34]],2:sw[2]})
    except ValueError: pass
    else: raise AssertionError('invalid swatch accepted')
    print('PASS: 8 assertion groups (synthetic)')


if __name__=='__main__': self_test()
