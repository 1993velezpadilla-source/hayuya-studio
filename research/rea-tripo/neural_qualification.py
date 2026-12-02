"""Evaluate local neural material predictions against frozen held-out patch labels."""
import argparse, hashlib, json
from pathlib import Path
import numpy as np
from PIL import Image
from neural_material import crops, decide, load_local
from character_material_eval import CASES


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def score(rows):
    if not rows: raise ValueError('empty benchmark')
    correct = sum(r['predicted'] == r['expected'] for r in rows)
    unknown = sum(r['predicted'] == 'unknown' for r in rows)
    wrong = len(rows) - correct - unknown
    return dict(total=len(rows), correct=correct, wrong=wrong, unknown=unknown,
                coverage=(correct+wrong)/len(rows), accuracy=correct/len(rows),
                accepted_accuracy=correct/(correct+wrong) if correct+wrong else None)


def evaluate(root, predictor, margin=.15):
    report = {}
    for name, (file, groups) in CASES.items():
        path = root/file
        with Image.open(path) as im: image = im.convert('RGB')
        if image.size != (1536,1536): raise ValueError('reference dimensions changed')
        names = list(groups); rows = []
        for expected, points in groups.items():
            for xy in points[2:]:
                views = crops(image, xy)
                logits = np.asarray(predictor(views,names),float)
                if logits.shape != (2,len(names)): raise ValueError('wrong logits shape')
                rows.append(dict(expected=expected, xy=list(xy), predicted=decide(logits,names,margin),
                                 logits=logits.tolist(), classes=names))
        report[name] = dict(reference_sha256=sha(path), rows=rows, metrics=score(rows))
    return dict(characters=report, metrics=score([r for v in report.values() for r in v['rows']]),
                margin=margin, visualApproved=False, scope='held-out manual patch labels; not pixel-level truth')


def self_test(root):
    a=score([dict(expected='metal',predicted='metal'),dict(expected='cloth',predicted='metal'),dict(expected='wing',predicted='unknown')])
    assert a['total']==3 and a['correct']==a['wrong']==a['unknown']==1
    assert a['coverage']==2/3 and a['accuracy']==1/3 and a['accepted_accuracy']==.5
    assert score([dict(expected='metal',predicted='unknown')])['accepted_accuracy'] is None
    calls=[]
    def fake(views,names):
        calls.append([v.size for v in views]); return np.zeros((2,len(names)))
    r=evaluate(root,fake)
    assert len(calls)==16 and all(x==[(65,65),(129,129)] for x in calls)
    assert r['metrics']['unknown']==16 and r['metrics']['coverage']==0
    assert r['metrics']['accepted_accuracy'] is None and not r['visualApproved']
    assert all(len(x['reference_sha256'])==64 for x in r['characters'].values())
    try: evaluate(root,lambda views,names: np.zeros((1,len(names))))
    except ValueError: pass
    else: raise AssertionError('invalid logits accepted')
    print('PASS: 8 assertion groups; 16 real input patches; injected zero logits are not neural inference')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--references',type=Path,required=True); p.add_argument('--model',type=Path); p.add_argument('--self-test',action='store_true'); a=p.parse_args()
    if a.self_test: self_test(a.references)
    elif a.model:
        predict=load_local(a.model); report=evaluate(a.references,predict)
        report['weights_sha256']=sha(a.model/'model.safetensors'); print(json.dumps(report,indent=2))
    else: p.error('--model or --self-test required')
