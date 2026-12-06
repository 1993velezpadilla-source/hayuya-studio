"""Real upstream Tencent model, no Space calls; explicit native device admission."""
import argparse,json,time,resource,hashlib,os
from pathlib import Path
import torch,trimesh
from PIL import Image,ImageDraw
from huggingface_hub import hf_hub_download,model_info
MODELS={"hunyuan2":("tencent/Hunyuan3D-2","hunyuan3d-dit-v2-0",30,7.5),"mini":("tencent/Hunyuan3D-2mini","hunyuan3d-dit-v2-mini-turbo",5,5.0)}
def main():
    p=argparse.ArgumentParser();p.add_argument("--engine",choices=MODELS,required=True);p.add_argument("--device",choices=["cpu","cuda"],required=True);p.add_argument("--probe-only",action="store_true");p.add_argument("--image",type=Path);a=p.parse_args()
    repo,subfolder,steps,guidance=MODELS[a.engine];out=Path("reports/native")/a.engine;out.mkdir(parents=True,exist_ok=True)
    t=time.monotonic();report={"engine":a.engine,"model":repo,"subfolder":subfolder,"device":a.device,"steps":steps,"status":"NOT_RUN","zerogpu_calls":0}
    def save():
        report["seconds"]=round(time.monotonic()-t,3);report["peak_rss_mib"]=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2)
        (out/"result.json").write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report),flush=True)
    try:
        info=model_info(repo,files_metadata=True,token=False)
        report["model_revision"]=info.sha
        files={s.rfilename:s.size for s in info.siblings}
        checkpoint=subfolder+"/model.fp16.safetensors";config=subfolder+"/config.yaml"
        if not files.get(checkpoint) or config not in files:raise RuntimeError("Expected official fp16 checkpoint/config unavailable")
        report["checkpoint_bytes"]=files[checkpoint]
        mem=int(next(l.split()[1] for l in Path("/proc/meminfo").read_text().splitlines() if l.startswith("MemAvailable:")))*1024
        limit=Path("/sys/fs/cgroup/memory.max")
        if limit.exists() and limit.read_text().strip()!="max":mem=min(mem,int(limit.read_text().strip()))
        report["available_ram_bytes"]=mem
        # Conservative gate: upstream constructs modules before copying and converting weights.
        required=max(12*1024**3,int(files[checkpoint]*3.5+2*1024**3))
        report["conservative_ram_gate_bytes"]=required
        if a.device=="cuda":
            if not torch.cuda.is_available():report["status"]="BLOCKED_NO_CUDA";save();return
            report["gpu"]=torch.cuda.get_device_name(0);report["gpu_memory_bytes"]=torch.cuda.get_device_properties(0).total_memory
        if mem<required:report["status"]="BLOCKED_RAM";save();return
        if a.probe_only:report["status"]="ADMISSION_ONLY";save();return
        from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline
        ckpt=hf_hub_download(repo,checkpoint,revision=info.sha,token=False)
        cfg=hf_hub_download(repo,config,revision=info.sha,token=False)
        # No inference service is contacted. Use only the official pretrained files.
        dtype=torch.float16 if a.device=="cuda" else torch.float32
        pipeline=Hunyuan3DDiTFlowMatchingPipeline.from_single_file(ckpt,cfg,device=a.device,dtype=dtype,use_safetensors=True)
        if a.image:im=Image.open(a.image).convert("RGBA")
        else:
            im=Image.new("RGBA",(512,512),(255,255,255,0));d=ImageDraw.Draw(im);d.ellipse((100,85,410,425),fill="#96ba45");d.polygon([(256,95),(190,20),(320,35)],fill="#428c32")
        mesh=pipeline(image=im,num_inference_steps=steps,guidance_scale=guidance,generator=torch.Generator(device=a.device).manual_seed(1234),octree_resolution=128,num_chunks=4000,mc_algo="mc")[0]
        if not isinstance(mesh,trimesh.Trimesh) or len(mesh.faces)<4:raise ValueError("No native mesh")
        target=out/"native.glb";mesh.export(target)
        loaded=trimesh.load(target,force="scene",process=False).to_geometry()
        if len(loaded.faces)<4:raise ValueError("Invalid GLB")
        report.update(status="PASS",faces=len(loaded.faces),vertices=len(loaded.vertices),watertight=bool(loaded.is_watertight),signed_volume=float(loaded.volume),glb_sha256=hashlib.sha256(target.read_bytes()).hexdigest())
        save()
    except Exception as e:report.update(status="FAIL",error=str(e)[:1000]);save();raise
if __name__=="__main__":main()
