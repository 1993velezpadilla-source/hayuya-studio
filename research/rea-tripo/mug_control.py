"""Manually seeded foreground control for this mug only; not a generic segmenter."""
import cv2
import numpy as np
from PIL import Image


def condition(image, size=512):
    rgb=np.asarray(image.convert('RGB').resize((512,512),Image.Resampling.LANCZOS))
    mask=np.zeros((512,512),np.uint8)
    # Coarse visual priors in normalized reference coordinates; GrabCut refines the boundaries.
    cv2.rectangle(mask,(92,86),(355,431),cv2.GC_PR_FGD,-1)
    cv2.ellipse(mask,(373,250),(76,114),0,0,360,cv2.GC_PR_FGD,-1)
    cv2.rectangle(mask,(120,136),(312,376),cv2.GC_FGD,-1)
    cv2.ellipse(mask,(376,250),(28,64),0,0,360,cv2.GC_BGD,-1)
    cv2.ellipse(mask,(376,250),(36,75),0,0,360,cv2.GC_PR_BGD,-1)
    cv2.ellipse(mask,(376,250),(23,54),0,0,360,cv2.GC_BGD,-1)
    cv2.grabCut(cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR),mask,None,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),5,cv2.GC_INIT_WITH_MASK)
    a=np.where((mask==cv2.GC_FGD)|(mask==cv2.GC_PR_FGD),255,0).astype(np.uint8)
    y,x=np.where(a>0); box=(int(x.min()),int(y.min()),int(x.max()+1),int(y.max()+1))
    rgba=Image.fromarray(np.dstack([rgb,a])).crop(box)
    scale=.85*size/max(rgba.size); rgba=rgba.resize(tuple(max(1,round(v*scale)) for v in rgba.size),Image.Resampling.LANCZOS)
    canvas=Image.new('RGB',(size,size),(128,128,128)); canvas.paste(rgba,((size-rgba.width)//2,(size-rgba.height)//2),rgba)
    return Image.fromarray(a),canvas,box


if __name__=='__main__':
    import sys,json
    from pathlib import Path
    out=Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=True)
    im=Image.open(sys.argv[1]); a,c,b=condition(im)
    a.save(out/'control_alpha.png'); c.save(out/'control_conditioned.png')
    print(json.dumps(dict(source_size=im.size,mask_size=a.size,foreground_fraction=float(np.mean(np.asarray(a)>0)),bbox=b,handle_center_alpha=int(np.asarray(a)[250,376]),visualApproved=False,scope='manual seeded control, not production segmentation')))
