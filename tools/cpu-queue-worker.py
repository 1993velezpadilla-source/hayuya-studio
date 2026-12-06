"""Consume exactly one immutable job from the private queue commit."""
import hashlib,json,re,subprocess,sys,os
from pathlib import Path
from PIL import Image
ROOT=Path.cwd()
def main():
    files=subprocess.check_output(["git","diff","--name-only","--diff-filter=A","HEAD^","HEAD"],text=True).splitlines()
    jobs=[p for p in files if re.fullmatch(r"cpu-jobs/[a-f0-9]{32}/job\.json",p)]
    if len(jobs)!=1: raise ValueError("Expected exactly one newly added job")
    path=Path(jobs[0]); job=json.loads(path.read_text())
    ident=path.parent.name
    if job.get("schema")!=1 or job.get("id")!=ident or job.get("engine")!="hunyuan-mini-cpu":raise ValueError("Invalid manifest")
    if job.get("resolution")!=48 or job.get("refine_resolution")!=128:raise ValueError("Unsupported resolution")
    image=job.get("image")
    if not isinstance(image,str) or not re.fullmatch(r"cpu-jobs/"+ident+r"/reference\.(png|jpg|webp)",image) or image not in files:raise ValueError("Invalid image path")
    p=Path(image)
    if p.stat().st_size>3_000_000:raise ValueError("Image too large")
    if hashlib.sha256(p.read_bytes()).hexdigest()!=job.get("image_sha256"):raise ValueError("Image checksum mismatch")
    Image.MAX_IMAGE_PIXELS=16_000_000
    with Image.open(p) as im:
        if im.width*im.height>16_000_000:raise ValueError("Image dimensions too large")
        im.verify()
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("job_id="+ident+"\n")
    cmd=[sys.executable,"-u","tools/mini-cpu-onnx.py","--image",image,"--resolution","48","--refine-resolution","128","--threads","2"]
    subprocess.run(cmd,check=True)
    result=Path("reports/mini-cpu/result.json")
    report=json.loads(result.read_text())
    if report.get("status")!="PASS" or [m.get("resolution") for m in report.get("meshes",[])]!=[48,128]:raise ValueError("Incomplete inference result")
    for res in (48,128):
        f=Path("reports/mini-cpu/generated-"+str(res)+".glb")
        if not f.is_file() or f.stat().st_size<20:raise ValueError("Missing GLB")
    report["job_id"]=ident
    result.write_text(json.dumps(report,indent=2)+"\n")
if __name__=="__main__":main()
