import json,time,torch,importlib.util
from pathlib import Path
from huggingface_hub import snapshot_download
from safetensors.torch import load_file
from diffusers import UNet2DConditionModel
out=Path("reports");out.mkdir(exist_ok=True)
root=snapshot_download("tencent/Hunyuan3D-2",revision="9cd649ba6913f7a852e3286bad86bfa9a2d83dcf",allow_patterns=["hunyuan3d-paint-v2-0-turbo/unet/config.json","hunyuan3d-paint-v2-0-turbo/unet/modules.py","hunyuan3d-paint-v2-0-turbo/unet/diffusion_pytorch_model.safetensors"])
p=Path(root)/"hunyuan3d-paint-v2-0-turbo/unet"
torch.set_num_threads(4)
torch.manual_seed(1234)
spec=importlib.util.spec_from_file_location("paint_modules",p/"modules.py")
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
config=json.loads((p/"config.json").read_text(encoding="utf-8"))
t=time.perf_counter()
with torch.device("meta"):
    model=mod.UNet2p5DConditionModel(UNet2DConditionModel.from_config(config))
state=load_file(str(p/"diffusion_pytorch_model.safetensors"),device="cpu")
model.load_state_dict(state,strict=True,assign=True)
del state
model=model.float().eval()
assert all(x.device.type=="cpu" for x in model.parameters())
print("STRICT LOAD PASS",time.perf_counter()-t,flush=True)
# Reduced synthetic latent smoke, not a texture generation test.
n=2; h=16
x=torch.randn(1,n,4,h,h)
cond=dict(normal_imgs=torch.randn_like(x),position_imgs=torch.randn_like(x),ref_latents=torch.randn(1,1,4,h,h),camera_info_gen=torch.tensor([[0,1]]),camera_info_ref=torch.tensor([[0]]))
t=time.perf_counter()
with torch.inference_mode():
    y=model(x,torch.tensor(500),model.unet.learned_text_clip_gen,**cond)
y=y.sample if hasattr(y,"sample") else y[0] if isinstance(y,(tuple,list)) else y
assert isinstance(y,torch.Tensor) and y.device.type=="cpu" and torch.isfinite(y).all() and y.numel()==x.numel()
report={"status":"PASS","test":"synthetic reduced latent forward","shape":list(y.shape),"seconds":time.perf_counter()-t,"parameters":sum(x.numel() for x in model.parameters()),"texture_generated":False}
(out/"paint-forward.json").write_text(json.dumps(report,indent=2))
print(json.dumps(report))
