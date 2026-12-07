import json, re, urllib.request
from pathlib import Path
from huggingface_hub import HfApi
api=HfApi()
model="tencent/Hunyuan3D-2"
info=api.model_info(model,files_metadata=True)
prefixes=("hunyuan3d-paint-v2-0-turbo/","hunyuan3d-delight-v2-0/")
files=[{"path":f.rfilename,"bytes":f.size} for f in info.siblings if f.rfilename.startswith(prefixes)]
assert files and any(f["path"].startswith(prefixes[0]) for f in files)
base="https://api.github.com/repos/Tencent-Hunyuan/Hunyuan3D-2"
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"Hayuya-Paint-Audit"}),timeout=60) as r: return r.read()
commit=json.loads(get(base+"/commits/main"))["sha"]
tree=json.loads(get(base+"/git/trees/"+commit+"?recursive=1"))["tree"]
paths=[x["path"] for x in tree if x["path"].startswith("hy3dgen/texgen/") and x["path"].endswith((".py",".cpp",".cu"))]
hits=[]
for p in paths:
    src=get("https://raw.githubusercontent.com/Tencent-Hunyuan/Hunyuan3D-2/"+commit+"/"+p).decode()
    for n,line in enumerate(src.splitlines(),1):
        if re.search(r"cuda|float16|\.half\(|rasteriz|xformers",line,re.I):
            hits.append({"path":p,"line":n,"code":line.strip()[:300]})
report={"status":"AUDIT_COMPLETE","model_revision":info.sha,"source_revision":commit,"weights":files,"bytes_by_component":{p:sum(f["bytes"] or 0 for f in files if f["path"].startswith(p)) for p in prefixes},"source_files":paths,"device_and_renderer_hits":hits}
Path("reports").mkdir(exist_ok=True)
Path("reports/paint-audit.json").write_text(json.dumps(report,indent=2))
print(json.dumps({k:v for k,v in report.items() if k!="device_and_renderer_hits"},indent=2))
print("Device/renderer references:",len(hits))
