"""Diagnostic for uniform studio backdrops; flags possible missing foreground, never edits alpha."""
import numpy as np


def audit(rgb, alpha):
    rgb=np.asarray(rgb,dtype=float); alpha=np.asarray(alpha,dtype=float)
    if rgb.ndim!=3 or rgb.shape[2]!=3 or alpha.shape!=rgb.shape[:2] or min(alpha.shape)<16 or not np.isfinite(rgb).all() or not np.isfinite(alpha).all() or rgb.min()<0 or rgb.max()>255 or alpha.min()<0 or alpha.max()>255:
        raise ValueError('invalid RGB/alpha data')
    border=np.concatenate([rgb[0],rgb[-1],rgb[:,0],rgb[:,-1]])
    center=np.median(border,axis=0)
    spread=np.linalg.norm(border-center,axis=1)
    q=float(np.quantile(spread,.75))
    if q>18: return dict(status='abstain',reason='nonuniform border',border_q75=q,edited=False)
    threshold=max(24.,3*q)
    evidence=np.linalg.norm(rgb-center,axis=2)>=threshold
    n=int(evidence.sum())
    if n<.01*alpha.size: return dict(status='abstain',reason='insufficient contrast',edited=False)
    lost=evidence&(alpha<128)
    rows=evidence.sum(axis=1); lost_rows=lost.sum(axis=1)
    reliable=rows>=max(4,.08*alpha.shape[1])
    row_ratio=np.divide(lost_rows,rows,out=np.zeros_like(rows,dtype=float),where=rows>0)
    worst=float(row_ratio[reliable].max()) if reliable.any() else 0.
    frac=float(lost.sum()/n)
    return dict(status='review_required' if frac>.12 or worst>.45 else 'no_large_loss_detected',strong_contrast_pixels=n,possible_lost_pixels=int(lost.sum()),possible_loss_fraction=frac,worst_supported_row_loss=worst,border_q75=q,threshold=threshold,edited=False,scope='contrast proxy on uniform backdrop; shadows and decorations may cause false positives; not ground truth')


def self_test():
    rgb=np.full((32,32,3),180); rgb[8:24,5:27]=40
    alpha=np.zeros((32,32)); alpha[8:24,5:27]=255
    assert audit(rgb,alpha)['status']=='no_large_loss_detected'
    alpha[:,19:]=0
    assert audit(rgb,alpha)['status']=='review_required'
    assert audit(rgb,alpha)['edited'] is False
    assert audit(np.full_like(rgb,180),alpha)['status']=='abstain'
    try: audit(rgb,alpha[:-1])
    except ValueError: pass
    else: raise AssertionError('invalid shape accepted')
    print('PASS: 5 synthetic foreground audit checks')

if __name__=='__main__': self_test()
