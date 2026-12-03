"""Geometry-derived recess proposals; semantic evidence required; never edit mesh."""
import numpy as np
import cv2
from cavity_probe import probe

RECESS_CLASSES={'cup','mug','bowl','vase','pot'}


def propose(mesh, label=None, *, min_recess_fraction=.2):
    if not mesh.is_watertight or not np.isfinite(mesh.vertices).all():
        raise ValueError('closed finite Z-up mesh required')
    if not 0<min_recess_fraction<1: raise ValueError('invalid depth criterion')
    if label not in RECESS_CLASSES:
        return dict(status='abstain',reason='no supported recess semantic label',label=label,edited=False)
    z0,z1=mesh.bounds[:,2]; h=z1-z0
    if h<=0: raise ValueError('invalid height')
    fits=[]
    for fraction in (.90,.92,.94):
        section=mesh.section(plane_origin=[0,0,z0+h*fraction],plane_normal=[0,0,1])
        if section is None: return dict(status='abstain',reason='missing section',edited=False)
        loops=[p[:,:2].astype(np.float32) for p in section.discrete if len(p)>=6 and np.linalg.norm(p[0]-p[-1])<1e-6*h]
        if not loops: return dict(status='abstain',reason='no closed contour',edited=False)
        p=max(loops,key=lambda p:abs(cv2.contourArea(p)))
        # Uniform arc-length sampling avoids tessellation density bias.
        lengths=np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
        if lengths[-1]<=0: return dict(status='abstain',reason='degenerate contour',edited=False)
        q=np.linspace(0,lengths[-1],128,endpoint=False)
        p=np.column_stack([np.interp(q,lengths,p[:,i]) for i in range(2)]).astype(np.float32)
        center,axes,angle=cv2.fitEllipse(p)
        a,b=sorted(axes); ratio=a/b if b else 0
        area=abs(cv2.contourArea(p)); ellipse_area=np.pi*a*b/4
        if a<=0: return dict(status='abstain',reason='degenerate ellipse',edited=False)
        theta=np.deg2rad(angle); d=p-center
        radial=np.hypot((d[:,0]*np.cos(theta)+d[:,1]*np.sin(theta))/(axes[0]/2),(-d[:,0]*np.sin(theta)+d[:,1]*np.cos(theta))/(axes[1]/2))
        residual=float(np.quantile(np.abs(radial-1),.95))
        if a<=0 or ratio<.65 or not .85<=area/ellipse_area<=1.15 or residual>.1:
            return dict(status='abstain',reason='nonelliptic contour',edited=False)
        fits.append(dict(center=center,minor=a,major=b,area_ratio=area/ellipse_area,residual95=residual))
    centers=np.array([f['center'] for f in fits]); minor=np.array([f['minor'] for f in fits]); center=np.median(centers,axis=0); radius=.35*float(np.min(minor))
    if np.max(np.linalg.norm(centers-center,axis=1))>.1*radius or np.ptp(minor)>.15*np.median(minor):
        return dict(status='abstain',reason='unstable section geometry',edited=False)
    try: measured,_,_=probe(mesh,center,radius)
    except ValueError as e: return dict(status='abstain',reason=str(e),edited=False)
    status='recess_candidate' if measured['recess_fraction']<min_recess_fraction else 'existing_recess'
    return dict(status=status,label=label,center=center.tolist(),radius=radius,sections=fits,measurement=measured,depth=None,edited=False,visualApproved=False,scope='geometric proposal conditioned on external semantic label; no depth inferred')
