import argparse, hashlib, json, os, shutil, struct, time, traceback
import re
import urllib.request
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
import trimesh
from gradio_client import Client, handle_file

def fixture(path):
    # Original, deterministic reference; no user images sent to third parties.
    im=Image.new("RGB",(512,512),"white")
    d=ImageDraw.Draw(im)
    d.polygon([(112,185),(256,110),(400,185),(256,260)],fill="#c2a0ed")
    d.polygon([(112,185),(256,260),(256,410),(112,335)],fill="#875cb7")
    d.polygon([(256,260),(400,185),(400,335),(256,410)],fill="#62428f")
    im.save(path)

def local_paths(value):
    if isinstance(value,str):
        if len(value)<4096 and "\n" not in value:
            try:
                p=Path(value)
                if p.is_file(): yield p
            except OSError: pass
    elif isinstance(value,dict):
        for v in value.values(): yield from local_paths(v)
    elif isinstance(value,(list,tuple)):
        for v in value: yield from local_paths(v)

def validate(path):
    raw=path.read_bytes()
    if len(raw)<20: raise ValueError("Truncated GLB")
    magic,version,length=struct.unpack("<4sII",raw[:12])
    if magic!=b"glTF" or version!=2 or length!=len(raw):
        raise ValueError("Invalid GLB header or length")
    scene=trimesh.load(str(path),force="scene",process=False)
    meshes=[m for m in scene.geometry.values() if isinstance(m,trimesh.Trimesh)]
    vertices=sum(len(m.vertices) for m in meshes)
    faces=sum(len(m.faces) for m in meshes)
    if vertices<3 or faces<1 or any(not np.isfinite(m.vertices).all() or (len(m.faces) and (m.faces.min()<0 or m.faces.max()>=len(m.vertices))) for m in meshes):
        raise ValueError("Missing or invalid mesh geometry")
    return {"bytes":len(raw),"vertices":vertices,"faces":faces,"sha256":hashlib.sha256(raw).hexdigest()}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("engine",choices=["triposg","hunyuan2","mini"])
    p.add_argument("--mini-community",action="store_true")
    a=p.parse_args()
    engine=next(x for x in json.loads(Path("engines.json").read_text())["engines"] if x["id"]==a.engine)
    if a.mini_community:
        if a.engine!="mini": p.error("--mini-community requires mini")
        engine=dict(engine,space="frogleo/Image-to-3D")
    out=Path("reports")/a.engine
    out.mkdir(parents=True,exist_ok=True)
    ref=out/"reference.png"
    fixture(ref)
    report={"engine":a.engine,"space":engine["space"],"status":"FAIL","scope":"remote shape generation only","seed":1234,"reference_sha256":hashlib.sha256(ref.read_bytes()).hexdigest()}
    start=time.monotonic()
    try:
        report["stage"]="api_discovery"
        for attempt in range(3):
            try:
                client=Client(engine["space"],hf_token=None if a.mini_community else (os.environ.get("HF_TOKEN") or None),verbose=False)
                info=client.view_api(return_format="dict",print_info=False)
                break
            except Exception as exc:
                if attempt==2 or not any(s in str(exc).lower() for s in ("internal server error","503","502","timeout","504")): raise
                time.sleep(5*(attempt+1))
        named=info["named_endpoints"]
        report["available_endpoints"]=list(named)
        if a.engine=="triposg":
            for name in ("/start_session","/run_segmentation","/image_to_3d"):
                if name not in named: raise RuntimeError("Required endpoint unavailable: "+name)
            report["stage"]="start_session"
            client.predict(api_name="/start_session")
            # The synthetic reference is already isolated on pure white, matching
            # the expected segmented RGB input. Test geometry separately from RMBG.
            report["preprocessing"]="synthetic reference; already isolated on white; segmentation not tested"
            report["stage"]="image_to_3d"
            result=client.predict(handle_file(str(ref)),1234,20,7.0,False,100000,api_name="/image_to_3d")
        elif a.mini_community:
            report["stage"]="community_gen_shape"
            report["backend_identity"]="Community source declares tencent/Hunyuan3D-2mini / hunyuan3d-dit-v2-mini-turbo; not runtime-attested"
            if "/gen_shape" not in named: raise RuntimeError("Expected community endpoint unavailable")
            result=client.predict(handle_file(str(ref)),5,5.5,1234,196,8000,100000,False,api_name="/gen_shape")
            # This backend returns a relative static GLB URL as the third output.
            rel=result[2]
            if not isinstance(rel,str) or not re.fullmatch(r"/static/[A-Za-z0-9_-]+/white_mesh\.glb",rel):
                raise RuntimeError("Unexpected community GLB path")
            downloaded=out/"community-response.glb"
            report["stage"]="community_download"
            with urllib.request.urlopen("https://frogleo-image-to-3d.hf.space"+rel,timeout=60) as response:
                data=response.read(100_000_001)
            if len(data)>100_000_000: raise RuntimeError("GLB exceeds qualification limit")
            downloaded.write_bytes(data)
            result=str(downloaded)
        else:
            if "/shape_generation" not in named: raise RuntimeError("Shape endpoint unavailable")
            report["stage"]="shape_generation"
            result=client.predict("",handle_file(str(ref)),None,None,None,None,5 if a.engine=="mini" else 30,7.5,1234,196,False,200000,False,api_name="/shape_generation")
        report["stage"]="download_and_validate"
        glb=next((f for f in local_paths(result) if f.suffix.lower()==".glb"),None)
        if glb is None: raise RuntimeError("Provider returned no downloaded GLB")
        target=out/"generated.glb"
        shutil.copyfile(glb,target)
        report.update(validate(target))
        report["status"]="PASS"
        report["stage"]="complete"
    except Exception as e:
        # Avoid leaking tokens or signed provider URLs in public-facing reports.
        msg=str(e)
        token=os.environ.get("HF_TOKEN")
        if token: msg=msg.replace(token,"[redacted]")
        report["error_type"]=type(e).__name__
        report["error"]=msg[:500]
    finally:
        report["elapsed_seconds"]=round(time.monotonic()-start,3)
        (out/"result.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))
    return 0 if report["status"]=="PASS" else 1

if __name__=="__main__":
    raise SystemExit(main())
