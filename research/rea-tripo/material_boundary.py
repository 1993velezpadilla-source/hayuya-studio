"""Bounded edge-aware material proposals; original labels are never overwritten."""
import cv2
import numpy as np
from PIL import Image


def refine(image, labels, steps=4, edge_limit=8., cost_limit=16., margin=2.):
    if not isinstance(image,Image.Image) or image.mode!='RGBA': raise ValueError('RGBA required')
    rgba=np.asarray(image); labels=np.asarray(labels)
    valid=rgba[:,:,3]>=240
    if labels.shape!=valid.shape or labels.dtype.kind not in 'iu' or np.any(labels<0) or labels.max()>2147483647 or np.any((labels>0)&~valid):
        raise ValueError('invalid seed labels')
    if type(steps) is not int or not 1<=steps<=12 or not all(np.isfinite(x) and x>0 for x in (edge_limit,cost_limit,margin)):
        raise ValueError('invalid propagation settings')
    ids=np.unique(labels); ids=ids[ids>0]
    if len(ids)>16: raise ValueError('class budget exceeded')
    lab=cv2.cvtColor(rgba[:,:,:3].astype(np.float32)/255,cv2.COLOR_RGB2LAB)
    h,w=labels.shape; best=np.full((h,w),np.inf,np.float32); second=best.copy(); winner=np.zeros((h,w),np.int32)
    links=[]
    for a,b in [( (slice(1,None),slice(None)),(slice(None,-1),slice(None))),((slice(None),slice(1,None)),(slice(None),slice(None,-1)))]:
        delta=np.linalg.norm(lab[a]-lab[b],axis=2)
        cost=np.where((delta<=edge_limit)&valid[a]&valid[b],delta+1,np.inf)
        links.extend([(a,b,cost),(b,a,cost)])
    for ident in ids:
        allowed=valid&((labels==0)|(labels==ident))
        d=np.where(labels==ident,0.,np.inf).astype(np.float32)
        for _ in range(steps):
            nxt=d.copy()
            for a,b,cost in links: np.minimum(nxt[a],d[b]+cost,out=nxt[a])
            nxt[~allowed]=np.inf; d=nxt
        better=d<best; second=np.where(better,best,np.minimum(second,d)); best=np.minimum(best,d); winner[better]=ident
    gap=np.full_like(best,-np.inf); np.subtract(second,best,out=gap,where=np.isfinite(best))
    accept=valid&(labels==0)&(best<=cost_limit)&(gap>=margin)
    out=labels.astype(np.int32,copy=True); out[accept]=winner[accept]
    return out,dict(seeds=int(np.count_nonzero(labels)),added=int(accept.sum()),unresolved=int(np.sum(valid&(out==0))),opaque=int(valid.sum()),visualApproved=False,scope='bounded four-neighbor Lab edge propagation; not semantic recognition')


def self_test():
    a=np.full((9,13,4),255,np.uint8); a[:,:,:3]=50; a[:,7:,:3]=200
    labels=np.zeros((9,13),np.int32); labels[:,3]=1
    out,r=refine(Image.fromarray(a),labels,steps=4)
    assert np.all(out[:,0:7]==1)
    assert not out[:,7:].any()
    assert r['added']==54
    assert np.array_equal(out[labels>0],labels[labels>0])
    a[:,:,:3]=100; labels[:,9]=2
    out,r=refine(Image.fromarray(a),labels,steps=4)
    assert not out[:,6].any()
    assert np.all(out[:,5]==1) and np.all(out[:,7]==2)
    assert not r['visualApproved']
    a[:,5,3]=0; out,r=refine(Image.fromarray(a),labels,steps=4)
    assert not out[:,5].any() and not np.any(out[:,6]==1)
    assert r['seeds']+r['added']+r['unresolved']==r['opaque']
    assert np.array_equal(out,refine(Image.fromarray(a),labels,steps=4)[0])
    bad=labels.copy(); bad[:,5]=1
    try: refine(Image.fromarray(a),bad)
    except ValueError: pass
    else: raise AssertionError('transparent seed accepted')
    print('PASS: 11 synthetic boundary assertions')


if __name__=='__main__': self_test()
