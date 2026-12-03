"""Fixed eight-reference family benchmark; never authorize a mesh edit."""
import base64
import hashlib
import io
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps
from semantic_family import LABELS, decide_family

GRID_SHA='9501369d47ad59fdcb076511aac3f28585fb67f75e86bc43b5aa82bebeb6136e'
WEIGHT_SHA='9339ee3d736344d0ddcaa6c03edc9f89688f08caaea5401220885233da726fcc'
TEMPLATES=('a photo of a {}','a 3D model of a {}','an isolated {}')
CASES=(('bicycle','7aa716a51e33e61d71804af029cc00ee62ab4e4dfb8d40c493d0d42774b27b3d'),('boot','f4b99a23df0153a1497f2f0c0d4c4496f1a865411748d70123ba6a941aa7ad5d'),('mug','c34819a5e95a040f1dc05e17e2c2c196baa06b59da16efd5e9052a538aceb7bc'),('mask','41f6747b58165c04701f1fd128762c1aab9b7675690fd5d538ee7afca77e1509'),('insect','f5945e29bc76c74603758173d5396db687c238d8f40ffddc70eddaab139fabaa'),('fox','ca83d4adada5c051e72e72e04265c1eb238766d8ce5996ee1031c5c87296efc9'),('robot','c399582bcfb7f79f14b823ffb6606b518e7d8a1ea09511589faf0fe5617ecb68'),('reptile','e18e7627500260b9f1ecf4151bbffe5ffcde4fa3643f5786c1c34154a5717af5'))


def load_grid(raw):
    if hashlib.sha256(raw).hexdigest()!=GRID_SHA: raise ValueError('reference grid hash mismatch')
    with Image.open(io.BytesIO(raw)) as im:
        if im.size!=(384,192): raise ValueError('reference grid size mismatch')
        return im.convert('RGB')


def evaluate(raw,predict):
    grid=load_grid(raw); rows=[]
    for i,(name,source_hash) in enumerate(CASES):
        x,y=(i%4)*96,(i//4)*96
        image=grid.crop((x,y,x+96,y+96))
        scores=np.asarray(predict([image,ImageOps.mirror(image)]),dtype=float)
        if scores.shape!=(2,3,len(LABELS)): raise ValueError('unexpected inference dimensions')
        decision=decide_family(scores)
        rows.append(dict(case=name,expected_vessel=name=='mug',original_sha256=source_hash,input_size=[96,96],decoded_rgb_sha256=hashlib.sha256(image.tobytes()).hexdigest(),scores=scores.tolist(),decision=decision))
    positive=[r for r in rows if r['expected_vessel']]; negative=[r for r in rows if not r['expected_vessel']]
    is_vessel=lambda r:r['decision']['status']=='vessel_family_candidate'
    return dict(rows=rows,positive_detected=sum(map(is_vessel,positive)),positive_total=len(positive),negative_false_proposals=sum(map(is_vessel,negative)),negative_total=len(negative),abstentions=sum(r['decision']['status']=='abstain' for r in rows),automatic_edits=0,visualApproved=False,scope='Eight full-frame 96px compressed references; mug and source characters previously used in development; one positive; not independent validation of generalization; vessel family only, not generic cavity classification')


def self_test(raw):
    def abstain(views):
        assert len(views)==2 and all(im.size==(96,96) for im in views)
        return np.zeros((2,3,len(LABELS)))
    r=evaluate(raw,abstain)
    assert len(r['rows'])==8
    assert r['positive_total']==1 and r['negative_total']==7
    assert r['abstentions']==8 and r['positive_detected']==0
    assert r['negative_false_proposals']==0 and r['automatic_edits']==0
    assert len({x['decoded_rgb_sha256'] for x in r['rows']})==8
    try: load_grid(raw+b'x')
    except ValueError: pass
    else: raise AssertionError('corrupt grid accepted')
    try: evaluate(raw,lambda _:np.zeros((1,3,len(LABELS))))
    except ValueError: pass
    else: raise AssertionError('invalid predictor shape accepted')
    print('PASS: 7 synthetic benchmark checks; no neural inference')


if __name__=='__main__':
    import sys,json
    raw=base64.b64decode(Path(sys.argv[1]).read_text().strip(),validate=True)
    if '--self-test' in sys.argv: self_test(raw)
    else:
        import os
        os.environ['HF_HUB_OFFLINE']='1'; os.environ['TRANSFORMERS_OFFLINE']='1'
        import torch
        from transformers import CLIPModel,CLIPProcessor
        folder=Path(sys.argv[2]); digest=hashlib.sha256((folder/'model.safetensors').read_bytes()).hexdigest()
        if digest!=WEIGHT_SHA: raise ValueError('model weight mismatch')
        torch.set_num_threads(2)
        model=CLIPModel.from_pretrained(str(folder),local_files_only=True,use_safetensors=True).eval()
        processor=CLIPProcessor.from_pretrained(str(folder),local_files_only=True)
        prompts=[t.format(l) for t in TEMPLATES for l in LABELS]
        def predict(views):
            inputs=processor(text=prompts,images=views,return_tensors='pt',padding=True)
            with torch.inference_mode():
                out=model(**inputs)
                return (out.image_embeds @ out.text_embeds.T).cpu().numpy().reshape(2,3,len(LABELS))
        report=evaluate(raw,predict);report.update(weights_sha256=digest,grid_sha256=GRID_SHA,labels=LABELS,templates=TEMPLATES)
        Path('semantic-reference-report.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(dict(summary={k:v for k,v in report.items() if k!='rows'},rows=[{k:v for k,v in r.items() if k!='scores'} for r in report['rows']]),indent=2))
