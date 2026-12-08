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
source=source.replace('.half().to("cuda")','.float().to("cpu")').replace('.to("cuda")','.to("cpu")')
source=source.replace("device='cuda'","device='cpu'").replace('device="cuda"','device="cpu"')
pipeline_path.write_text(source,encoding="utf-8")
for path in pipeline_path.parent.rglob("*.py"):
    for i,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if "cuda" in line or ".half()" in line:
            print("DEVICE AUDIT",path,i,line.strip(),flush=True)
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
    from PIL import Image
    ref=Image.open("reference-source/cpu-jobs/1f04b6e3e07b1d001c92ebf8d52d8d0c/reference.png").convert("RGB").resize((128,128))
    # Synthetic geometry controls for pipeline smoke only.
    normal=Image.new("RGB",(128,128),(128,128,255))
    position=Image.new("RGB",(128,128),(128,128,128))
    t=time.perf_counter()
    with torch.inference_mode():
        result=pipe([ref],width=128,height=128,num_inference_steps=2,num_in_batch=2,camera_info_gen=[[0,1]],camera_info_ref=[[0]],normal_imgs=[[normal,normal]],position_imgs=[[position,position]],generator=torch.Generator(device="cpu").manual_seed(0))
    for i,img in enumerate(result.images):
        img.save(out/f"paint-view-{i}.png")
    assert len(result.images)==2
    report.update(status="MULTIVIEW_SMOKE_PASS",seconds=time.perf_counter()-t,views=len(result.images),synthetic_geometry=True)
    save()
except Exception as e:
    report.update(status="FAIL",error=repr(e));save();raise
