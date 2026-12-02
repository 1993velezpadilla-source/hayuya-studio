"""Conservative multiscale consensus over swatch-guided texture proposals."""
import numpy as np
from PIL import Image
from material_texture_proposal import propose


def consensus(maps, minimum=2):
    maps=np.asarray(maps)
    if maps.ndim!=3 or maps.dtype.kind not in 'iu' or np.any(maps<0) or type(minimum) is not int or not len(maps)//2<minimum<=len(maps):
        raise ValueError('strict majority of integer label maps required')
    out=np.zeros(maps.shape[1:],np.int32)
    if maps.max()>2147483647: raise ValueError('label overflow')
    for ident in np.unique(maps):
        if ident==0: continue
        out[np.sum(maps==ident,axis=0)>=minimum]=ident
    return out


def propose_multiscale(image, swatches, windows=(5,9,13), minimum=2, max_distance=12., margin=4.):
    if len(set(windows))!=len(windows) or not windows: raise ValueError('distinct windows required')
    maps=[]; reports=[]
    for window in windows:
        labels,report=propose(image,swatches,max_distance,margin,window)
        maps.append(labels); reports.append(dict(window=window,**report))
    out=consensus(maps,minimum)
    opaque=reports[0]['opaque']; count=int(np.count_nonzero(out))
    return out,dict(opaque=opaque,proposed=count,unknown=opaque-count,windows=list(windows),minimum=minimum,
                    per_scale=reports,visualApproved=False,scope='swatch-guided multiscale vote; not semantic or physical material inference')


def self_test():
    m=np.array([[[1,2,0,1,0]],[[1,3,0,0,2]],[[2,2,0,2,2]]])
    assert consensus(m).tolist()==[[1,2,0,0,2]]
    assert consensus(m,3).tolist()==[[0,0,0,0,0]]
    try: consensus(m,1)
    except ValueError: pass
    else: raise AssertionError('nonmajority accepted')
    a=np.full((80,120,4),255,np.uint8); a[:,:,:3]=128
    y,x=np.indices((80,60)); a[:,60:,:3]=np.where((x+y)%2,98,158)[:,:,None]
    a[36:44,25:33,3]=0; im=Image.fromarray(a)
    sw={1:[[12,12,22,22]],2:[[80,12,90,22]]}
    labels,r=propose_multiscale(im,sw)
    assert np.all(labels[55:65,15:45]==1)
    assert np.all(labels[55:65,75:105]==2)
    assert not labels[36:44,25:33].any()
    assert np.array_equal(labels,propose_multiscale(im,sw)[0])
    assert r['proposed']+r['unknown']==r['opaque']
    assert not r['visualApproved']
    assert not propose_multiscale(im,{1:sw[1],2:sw[1]})[0].any()
    print('PASS: 10 synthetic multiscale assertions')


if __name__=='__main__': self_test()
