"""Evaluate swatch similarity on manually selected held-out character patches."""
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw

# Coordinates in the 1536-square benchmark uploads. Labels are visual hypotheses.
CASES = {
    'reptile': ('1000270686.png', {
        'scales': [(760,205),(595,1010),(940,1390),(1040,925)],
        'cloth': [(765,755),(925,424),(755,1055),(870,944)],
        'leather': [(585,657),(680,560),(608,894),(590,1194)],
        'metal': [(930,272),(1205,340),(915,1100),(577,1274)]}),
    'insect': ('1000270683.png', {
        'chitin': [(764,435),(605,972),(925,975),(920,1355)],
        'cloth': [(475,365),(1038,360),(763,835),(663,1115)],
        'wing': [(385,835),(1150,842),(337,975),(1190,975)],
        'gold_trim': [(769,321),(856,622),(486,430),(763,895)]})}


def evaluate(image, groups, window=9):
    rgb=np.asarray(image.convert('RGB'))
    if rgb.shape!=(1536,1536,3): raise ValueError('expected benchmark dimensions')
    lab=cv2.cvtColor(rgb.astype(np.float32)/255,cv2.COLOR_RGB2LAB)
    def mean(a): return cv2.boxFilter(a,-1,(window,window),normalize=True)
    l=lab[:,:,0]; std=np.sqrt(np.maximum(0,mean(l*l)-mean(l)**2))
    feat=np.dstack([mean(lab),2*std])
    names=list(groups); centers=[]; tests=[]
    for label,points in groups.items():
        if len(points)!=4 or len(set(points))!=4: raise ValueError('four distinct patches required')
        patches=[np.median(feat[y-4:y+5,x-4:x+5].reshape(-1,4),axis=0) for x,y in points]
        centers.append(patches[:2]); tests.extend((label,xy,p) for xy,p in zip(points[2:],patches[2:]))
    centers=np.array(centers); result=[]
    for label,xy,p in tests:
        row={'expected':label,'xy':xy}
        for mode,n in [('color',3),('texture',4)]:
            d=np.min(np.linalg.norm(centers[:,:,:n]-p[:n],axis=2),axis=1); order=np.argsort(d)
            row[mode]=names[order[0]] if d[order[0]]<=12 and d[order[1]]-d[order[0]]>=4 else 'unknown'
        result.append(row)
    scores={m:{'correct':sum(r[m]==r['expected'] for r in result),'wrong':sum(r[m] not in (r['expected'],'unknown') for r in result),'unknown':sum(r[m]=='unknown' for r in result)} for m in ('color','texture')}
    return {'patches':result,'scores':scores,'visualApproved':False,'scope':'manual visual labels, eight held-out patches per character; not pixel-level ground truth'}


def run(root,out):
    out.mkdir(parents=True,exist_ok=True); reports={}
    for name,(file,groups) in CASES.items():
        image=Image.open(root/file).convert('RGB'); r=evaluate(image,groups); reports[name]=r
        canvas=image.resize((768,768)); draw=ImageDraw.Draw(canvas)
        for i,row in enumerate(r['patches'],1):
            x,y=[v//2 for v in row['xy']]; color='#22dd66' if row['texture']==row['expected'] else '#ffbd33' if row['texture']=='unknown' else '#ff3344'
            draw.rectangle((x-7,y-7,x+7,y+7),outline=color,width=3); draw.text((x+9,y-10),str(i),fill=color,stroke_width=1,stroke_fill='black')
        canvas.save(out/(name+'_review.png'))
    (out/'report.json').write_text(json.dumps(reports,indent=2)+'\n'); print(json.dumps({k:v['scores'] for k,v in reports.items()},indent=2))


if __name__=='__main__':
    import sys
    run(Path(sys.argv[1]),Path(sys.argv[2]))
