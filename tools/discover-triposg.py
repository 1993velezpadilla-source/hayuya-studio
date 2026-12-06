"""Read public provider metadata and source; do not execute remote code or submit jobs."""
import json, urllib.request, urllib.error, urllib.parse, re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

BASE="https://huggingface.co"
MODEL="VAST-AI/TripoSG"
CANDIDATES=["VAST-AI/TripoSG","crabsuffix/TripoSG","DrStrangel0ve/3dprintpic","soiz1/img-3d-for-sc","sacruise/ai-3d-generator","jkorstad/daggr-studio","SabelaLogic/shipcheck-forge","hugging-apps/flexpart","RobledoGoncalves/N-Zero"]
def read(url, limit=2_000_000):
    request=urllib.request.Request(url,headers={"User-Agent":"Hayuya-public-provider-audit/1.0"})
    with urllib.request.urlopen(request,timeout=15) as r:
        data=r.read(limit+1)
        if len(data)>limit: raise ValueError("Response too large")
        return data.decode("utf-8")
def probe(space):
    entry={"space":space}
    try:
        data=json.loads(read(BASE+"/api/spaces/"+space))
        runtime=data.get("runtime") or {}
        entry.update(stage=runtime.get("stage"),hardware=runtime.get("hardware"),sdk=data.get("sdk"),revision=data.get("sha"),declared_models=data.get("models",[]))
        filenames=[x.get("rfilename","") for x in data.get("siblings",[])]
        # Inspect bounded, explicitly named source files only. Do not import them.
        app_files=[x for x in filenames if x.endswith(".py") and (x.split("/")[-1] in ("app.py","main.py","pipeline.py","triposg.py","inference.py","server.py"))][:8]
        revision=data.get("sha") or "main"
        evidence=[]
        for file in app_files:
            try:
                src=read(BASE+"/spaces/"+space+"/raw/"+revision+"/"+urllib.parse.quote(file,safe="/"),350_000)
                matches=[{"line":i+1,"text":line.strip()[:200]} for i,line in enumerate(src.splitlines()) if re.search(r"VAST-AI/TripoSG|TripoSGPipeline|@spaces\.GPU|api_name\s*=",line)][:20]
                if matches:evidence.append({"file":file,"matches":matches})
            except Exception as e: evidence.append({"file":file,"error":type(e).__name__})
        entry["source_evidence"]=evidence
        entry["model_identity_declared"]=MODEL in entry["declared_models"] or any(MODEL in match["text"] for e in evidence for match in e.get("matches",[]))
        entry["candidate_only"]=True
    except Exception as exc:entry["error"]=str(exc)[:250]
    return entry
def main():
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(probe,CANDIDATES))
    out=Path("reports/triposg-discovery")
    out.mkdir(parents=True,exist_ok=True)
    report={"scope":"read-only metadata and source discovery; no inference; no attestation","candidates":results}
    (out/"providers.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
