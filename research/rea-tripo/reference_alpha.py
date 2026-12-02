"""Prepare review-only alpha candidates from controlled gray studio references."""
import argparse, hashlib, json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image


def candidate(rgb, warm_neutral=False):
    h,w=rgb.shape[:2]
    scale=min(1,768/max(h,w))
    small=cv2.resize(rgb,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_AREA)
    lab=cv2.cvtColor(small,cv2.COLOR_RGB2LAB).astype(np.float32)
    # Corner swatches estimate the neutral background, not a universal matting model.
    a,b=lab.shape[:2]; k=max(2,round(min(a,b)*.025))
    samples=np.concatenate([lab[:k,:k].reshape(-1,3),lab[-k:,:k].reshape(-1,3),lab[:k,-k:].reshape(-1,3),lab[-k:,-k:].reshape(-1,3)])
    bg=np.median(samples,axis=0)
    distance=np.linalg.norm((lab-bg)*np.array([.85,1.5,1.5]),axis=2)
    mask=np.where(distance>16,cv2.GC_PR_FGD,cv2.GC_PR_BGD).astype('uint8')
    mask[distance>37]=cv2.GC_FGD
    mask[distance<4]=cv2.GC_BGD
    # The cream mug requires chroma rather than brightness for foreground seeds.
    if warm_neutral:
        yellow=lab[:,:,2]
        mask=np.where(yellow>=130,cv2.GC_PR_FGD,cv2.GC_PR_BGD).astype('uint8')
        mask[yellow>=133]=cv2.GC_FGD
        mask[yellow<=127]=cv2.GC_BGD
    if not np.any(mask==cv2.GC_FGD) or not np.any(mask==cv2.GC_BGD):
        raise ValueError('insufficient segmentation seeds')
    cv2.setRNGSeed(42)
    cv2.grabCut(small,mask,None,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),3,cv2.GC_INIT_WITH_MASK)
    alpha=cv2.resize(np.where((mask==cv2.GC_FGD)|(mask==cv2.GC_PR_FGD),255,0).astype('uint8'),(w,h),interpolation=cv2.INTER_LINEAR)
    return alpha


def run(source,out):
    out.mkdir(parents=True,exist_ok=True)
    with Image.open(source) as im: rgb=np.asarray(im.convert('RGB'))
    alpha=candidate(rgb,warm_neutral=source.stem=='1000270681')
    if alpha.min()==255 or alpha.max()==0: raise ValueError('invalid alpha candidate')
    target=out/(source.stem+'.rgba.png')
    Image.fromarray(np.dstack((rgb,alpha))).save(target)
    with Image.open(target) as check:
        assert np.array_equal(np.asarray(check)[:,:,:3],rgb)
    return dict(file=source.name,output=target.name,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),width=rgb.shape[1],height=rgb.shape[0],foreground_fraction=round(float(np.mean(alpha>127)),5),rgb_preserved=True,approved=False,method='gray studio GrabCut candidate')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('source',type=Path); p.add_argument('out',type=Path); args=p.parse_args()
    rows=[run(f,args.out) for f in sorted(args.source.glob('100*.png'))]
    (args.out/'manifest.json').write_text(json.dumps(rows,indent=2)+'\n'); print(json.dumps(rows,indent=2))
