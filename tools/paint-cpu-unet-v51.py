import json,time,torch,importlib.util,sys
from pathlib import Path
from huggingface_hub import snapshot_download
from safetensors import safe_open
out=Path("reports");out.mkdir(exist_ok=True)
root=snapshot_download("tencent/Hunyuan3D-2",revision="9cd649ba6913f7a852e3286bad86bfa9a2d83dcf",allow_patterns=["hunyuan3d-paint-v2-0-turbo/unet/config.json","hunyuan3d-paint-v2-0-turbo/unet/modules.py","hunyuan3d-paint-v2-0-turbo/unet/diffusion_pytorch_model.safetensors"])
p=Path(root)/"hunyuan3d-paint-v2-0-turbo/unet"
torch.set_num_threads(4)
config=json.loads((p/"config.json").read_text())
with safe_open(p/"diffusion_pytorch_model.safetensors",framework="pt",device="cpu") as f:
    keys=list(f.keys())
    inventory=[{"name":k,"shape":list(f.get_slice(k).get_shape()),"dtype":f.get_slice(k).get_dtype()} for k in keys]
    key=next(k for k in keys if len(f.get_slice(k).get_shape())>=2)
    t=time.perf_counter()
    tensor=f.get_tensor(key)
    assert tensor.device.type=="cpu" and torch.isfinite(tensor).all()
    seconds=time.perf_counter()-t
report={"status":"WEIGHTS_READ_PASS","component":"official Paint Turbo UNet","config":config,"tensor_count":len(keys),"inventory":inventory,"sample_tensor":key,"sample_read_seconds":seconds,"forward_certified":False}
(out/"paint-unet.json").write_text(json.dumps(report,indent=2))
print(json.dumps({k:v for k,v in report.items() if k!="inventory"},indent=2))
print((p/"modules.py").read_text(encoding="utf-8"))
