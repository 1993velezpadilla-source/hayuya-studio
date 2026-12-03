"""Conservative semantic proposals; never authorize structural editing."""
import numpy as np

LABELS=('mug','cup','bowl','vase','pot','solid cylinder','bottle','boot','bicycle','mask','robot','animal','insect','other object')
RECESS=frozenset(LABELS[:5])
TEMPLATES=('a photo of a {}','a 3D model of a {}','an isolated {}')


def decide(scores, margin=.025):
    """Scores are cosine similarities [views, templates, labels], not probabilities."""
    a=np.asarray(scores,dtype=float)
    if a.ndim!=3 or a.shape[0]<2 or a.shape[1]!=len(TEMPLATES) or a.shape[2]!=len(LABELS) or not np.isfinite(a).all() or np.abs(a).max()>1.00001 or not 0<margin<1:
        raise ValueError('invalid similarity tensor or margin')
    p=a.mean(axis=1); order=np.argsort(p,axis=1); winners=order[:,-1]
    gaps=p[np.arange(len(p)),winners]-p[np.arange(len(p)),order[:,-2]]
    groups=np.array([x in RECESS for x in LABELS]); group_gap=p[:,groups].max(axis=1)-p[:,~groups].max(axis=1)
    label=LABELS[winners[0]] if np.all(winners==winners[0]) and np.all(gaps>=margin) else None
    supported=bool(label in RECESS and np.all(group_gap>=margin) and np.all(groups[np.argmax(a,axis=2)]))
    return dict(label=label,status='recess_semantic_candidate' if supported else 'abstain',margin=float(margin),view_winners=[LABELS[x] for x in winners],view_gaps=gaps.tolist(),group_gaps=group_gap.tolist(),automatic_edit=False,depth=None,calibrated=False)


def structural_proposal(mesh, scores):
    decision=decide(scores)
    if decision['status']!='recess_semantic_candidate': return dict(semantic=decision,geometry=None,edited=False)
    from structural_recognition import propose
    return dict(semantic=decision,geometry=propose(mesh,decision['label']),edited=False)


def self_test():
    a=np.zeros((2,3,len(LABELS))); a[:,:,0]=.2
    assert decide(a)['status']=='recess_semantic_candidate'
    assert decide(a)['label']=='mug'
    b=a.copy(); b[1,:,7]=.4
    assert decide(b)['status']=='abstain'
    b=a.copy(); b[:,:,1]=.19
    assert decide(b)['status']=='abstain'
    b=a.copy(); b[0,0,7]=.3
    assert decide(b)['status']=='abstain'
    b=a.copy(); b[:,:,7]=.4
    assert decide(b)['status']=='abstain'
    assert not decide(a)['automatic_edit'] and decide(a)['depth'] is None
    for b in [a[:1],a[:,:,1:],a*100,np.full_like(a,np.nan)]:
        try: decide(b)
        except ValueError: pass
        else: raise AssertionError('invalid tensor accepted')
    print('PASS: 11 synthetic semantic gate checks; no neural inference')

if __name__=='__main__': self_test()
