"""Family-level semantic evidence, separate from exact object identification."""
import numpy as np

LABELS=('mug','cup','bowl','vase','pot','solid cylinder','bottle','boot','bicycle','mask','robot','animal','insect','other object')


def decide_family(scores, margin=.025):
    a=np.asarray(scores,dtype=float)
    if a.ndim!=3 or a.shape[0]<2 or a.shape[1]!=3 or a.shape[2]!=len(LABELS) or not np.isfinite(a).all() or np.abs(a).max()>1.00001 or not 0<margin<1:
        raise ValueError('invalid similarity tensor or margin')
    gaps=a[:,:,:5].max(axis=2)-a[:,:,5:].max(axis=2)
    if np.all(gaps>=margin): status='vessel_family_candidate'
    elif np.all(gaps<=-margin): status='other_family_candidate'
    else: status='abstain'
    return dict(status=status,minimum_vessel_gap=float(gaps.min()),gaps=gaps.tolist(),margin=margin,exact_label=None,depth=None,automatic_edit=False,calibrated=False)


def self_test():
    a=np.zeros((2,3,len(LABELS))); a[:,:,0]=.2; a[:,:,1]=.19
    assert decide_family(a)['status']=='vessel_family_candidate'
    assert decide_family(-a)['status']=='abstain'
    b=a.copy(); b[:,:,7]=.4
    assert decide_family(b)['status']=='other_family_candidate'
    b=a.copy(); b[1,0,7]=.4
    assert decide_family(b)['status']=='abstain'
    b=a.copy(); b[0,0,7]=.19
    assert decide_family(b)['status']=='abstain'
    assert decide_family(a)['exact_label'] is None and not decide_family(a)['automatic_edit']
    for b in [a[:1],a[:,:,:-1],np.full_like(a,np.nan),a*100]:
        try: decide_family(b)
        except ValueError: pass
        else: raise AssertionError('invalid scores accepted')
    print('PASS: 10 synthetic family gate checks')

if __name__=='__main__': self_test()
