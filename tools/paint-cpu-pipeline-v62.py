import json,time,torch,subprocess,sys
from pathlib import Path
from huggingface_hub import snapshot_download
from diffusers import DiffusionPipeline,LCMScheduler
from PIL import Image
out=Path("reports");out.mkdir(exist_ok=True)
torch.set_num_threads(4)
subprocess.run(["git","clone","https://github.com/Tencent-Hunyuan/Hunyuan3D-2.git","upstream-paint"],check=True)
subprocess.run(["git","-C","upstream-paint","checkout","f8db63096c8282cb27354314d896feba5ba6ff8a"],check=True)
pipeline_path=Path("upstream-paint/hy3dgen/texgen/hunyuanpaint/pipeline.py")
source=pipeline_path.read_text(encoding="utf-8")
assert ".to('cuda')" in source
source=source.replace(".to('cuda')",".to('cpu')")
pipeline_path.write_text(source,encoding="utf-8")
root=snapshot_download("tencent/Hunyuan3D-2",revision="9cd649ba6913f7a852e3286bad86bfa9a2d83dcf",allow_patterns=["hunyuan3d-paint-v2-0-turbo/*"],ignore_patterns=["*/unet/diffusion_pytorch_model.safetensors"])
p=Path(root)/"hunyuan3d-paint-v2-0-turbo"
report={"status":"STARTED","texture_generated":False}
def save():
    (out/"paint-pipeline.json").write_text(json.dumps(report,indent=2))
save()
try:
    t=time.perf_counter()
    pipe=DiffusionPipeline.from_pretrained(str(p),custom_pipeline=str(Path("upstream-paint/hy3dgen/texgen/hunyuanpaint").resolve()),torch_dtype=torch.float32,local_files_only=True)
    pipe=pipe.to("cpu")
    pipe.scheduler=LCMScheduler.from_config(pipe.scheduler.config,timestep_spacing="trailing")
    pipe.set_turbo(True)
    report.update(status="PIPELINE_LOAD_PASS",load_seconds=time.perf_counter()-t,components=list(pipe.components))
    save()
    print(json.dumps(report),flush=True)
    assert all(p.device.type=="cpu" for p in pipe.unet.parameters())
    report["unet_cpu_verified"]=True
    save()
except Exception as e:
    report.update(status="FAIL",error=repr(e));save();raise
