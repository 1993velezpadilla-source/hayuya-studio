import json,time
from pathlib import Path
import torch
from PIL import Image
from transformers import CLIPVisionModelWithProjection, CLIPImageProcessor
from huggingface_hub import snapshot_download
out=Path("reports");out.mkdir(exist_ok=True)
root=snapshot_download("tencent/Hunyuan3D-2",revision="9cd649ba6913f7a852e3286bad86bfa9a2d83dcf",allow_patterns=["hunyuan3d-paint-v2-0-turbo/image_encoder/*"])
p=Path(root)/"hunyuan3d-paint-v2-0-turbo/image_encoder"
torch.set_num_threads(4)
torch.set_num_interop_threads(1)
t=time.perf_counter()
model=CLIPVisionModelWithProjection.from_pretrained(p,torch_dtype=torch.float32,local_files_only=True).eval().to("cpu")
processor=CLIPImageProcessor.from_pretrained(p,local_files_only=True)
image=Image.open("reference-source/cpu-jobs/1f04b6e3e07b1d001c92ebf8d52d8d0c/reference.png").convert("RGB")
inputs=processor(images=image,return_tensors="pt")
load=time.perf_counter()-t
t=time.perf_counter()
with torch.inference_mode(): result=model(**inputs)
elapsed=time.perf_counter()-t
x=result.image_embeds
assert x.device.type=="cpu" and torch.isfinite(x).all() and x.numel()>0
report={"status":"PASS","component":"official Paint Turbo image encoder","device":str(x.device),"dtype":str(x.dtype),"shape":list(x.shape),"load_seconds":load,"inference_seconds":elapsed,"parameters":sum(p.numel() for p in model.parameters())}
(out/"paint-encoder.json").write_text(json.dumps(report,indent=2))
print(json.dumps(report))
