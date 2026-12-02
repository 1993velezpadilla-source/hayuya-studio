"""Offline CLIP material patch evaluation; no synthetic predictions as model results."""
import argparse, json, os
from pathlib import Path
import numpy as np
from PIL import Image

PROMPTS = {'scales':'reptile skin scales','cloth':'woven textile fabric',
           'leather':'leather surface','metal':'metal armor surface',
           'chitin':'insect chitin exoskeleton','wing':'translucent insect wing',
           'gold_trim':'decorative gold metal trim'}


def crops(image, xy, sizes=(65,129)):
    x,y=xy; w,h=image.size
    if not 0<=x<w or not 0<=y<h: raise ValueError('invalid patch center')
    return [image.crop((max(0,x-s//2),max(0,y-s//2),min(w,x+s//2+1),min(h,y+s//2+1))).convert('RGB') for s in sizes]


def decide(scores, names, margin=.15):
    a=np.asarray(scores,float)
    if a.ndim!=2 or a.shape[0]<2 or a.shape[1]!=len(names) or len(set(names))!=len(names) or len(names)<2 or not np.isfinite(a).all() or not np.isfinite(margin) or margin<=0:
        raise ValueError('invalid scores or margin')
    order=np.argsort(a,axis=1); best=order[:,-1]
    gaps=a[np.arange(len(a)),best]-a[np.arange(len(a)),order[:,-2]]
    return names[best[0]] if np.all(best==best[0]) and np.all(gaps>=margin) else 'unknown'


def load_local(folder):
    os.environ['HF_HUB_OFFLINE']='1'; os.environ['TRANSFORMERS_OFFLINE']='1'
    folder=Path(folder).resolve(strict=True)
    if not (folder/'config.json').is_file() or not (folder/'model.safetensors').is_file():
        raise ValueError('local config.json and model.safetensors required')
    import torch
    from transformers import CLIPModel, CLIPProcessor
    model=CLIPModel.from_pretrained(str(folder),local_files_only=True,use_safetensors=True).to('cpu').eval()
    processor=CLIPProcessor.from_pretrained(str(folder),local_files_only=True)
    def predict(images,names):
        inputs=processor(text=['a close-up of '+PROMPTS[n] for n in names],images=images,return_tensors='pt',padding=True)
        with torch.inference_mode(): return model(**inputs).logits_per_image.cpu().numpy()
    return predict


def evaluate(root, predict):
    from character_material_eval import CASES
    reports={}
    for name,(file,groups) in CASES.items():
        with Image.open(root/file) as im: image=im.convert('RGB')
        if image.size!=(1536,1536): raise ValueError('unexpected benchmark dimensions')
        names=list(groups); rows=[]
        for expected,points in groups.items():
            for xy in points[2:]:
                scores=predict(crops(image,xy),names)
                rows.append(dict(expected=expected,xy=xy,predicted=decide(scores,names)))
        reports[name]=rows
    return reports


def self_test():
    names=['metal','cloth']; a=np.array([[2,0],[1,0]])
    assert decide(a,names)=='metal'
    assert decide(a[:,::-1],names)=='cloth'
    assert decide([[2,0],[0,2]],names)=='unknown'
    assert decide([[1,1],[2,0]],names)=='unknown'
    assert decide([[1,.95],[2,0]],names)=='unknown'
    image=Image.new('RGB',(200,200)); assert [x.size for x in crops(image,(100,100))]==[(65,65),(129,129)]
    assert crops(image,(0,0))[0].size==(33,33)
    try: decide([[float('nan'),0],[1,0]],names)
    except ValueError: pass
    else: raise AssertionError('nonfinite accepted')
    print('PASS: 8 synthetic decision/crop assertions; no model inference')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--self-test',action='store_true'); p.add_argument('--model',type=Path); p.add_argument('--references',type=Path); a=p.parse_args()
    if a.self_test: self_test()
    elif a.model and a.references:
        predictor=load_local(a.model); print(json.dumps(dict(results=evaluate(a.references,predictor),visualApproved=False,scope='patch-level CLIP proposals; uncalibrated logits'),indent=2))
    else: p.error('--model and --references required')
