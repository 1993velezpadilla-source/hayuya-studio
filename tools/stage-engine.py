"""Stage one upstream engine source and model, not a runnable environment."""
import argparse, json
from pathlib import Path
from huggingface_hub import HfApi, snapshot_download

p=argparse.ArgumentParser()
p.add_argument("engine", choices=["triposg","hunyuan2","mini"])
p.add_argument("--root", default="portable-engines")
a=p.parse_args()
manifest=json.loads((Path(__file__).resolve().parents[1]/"engines.json").read_text())
e=next(x for x in manifest["engines"] if x["id"]==a.engine)
root=Path(a.root)/a.engine
root.mkdir(parents=True,exist_ok=True)
lock=root/"upstream-lock.json"
api=HfApi()
if lock.exists():
    revisions=json.loads(lock.read_text())
else:
    revisions={"space":api.space_info(e["space"]).sha,"model":api.model_info(e["model"]).sha}
    lock.write_text(json.dumps(revisions,indent=2)+"\n")
for kind,repo,typ in [("space",e["space"],"space"),("model",e["model"],"model")]:
    snapshot_download(repo_id=repo,repo_type=typ,revision=revisions[kind],local_dir=root/kind)
print("STAGED SOURCE AND WEIGHTS ONLY:",root)
