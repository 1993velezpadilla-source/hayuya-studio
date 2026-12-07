import json,time,torch
from pathlib import Path
from huggingface_hub import snapshot_download
from diffusers import AutoencoderKL
from PIL import Image
import numpy as np
out=Path("reports");out.mkdir(exist_ok=True)
root=snapshot_download("tencent/Hunyuan3D-2",revision="9cd649ba6913f7a852e3286bad86bfa9a2d83dcf",allow_patterns=["hunyuan3d-paint-v2-0-turbo/vae/*"])
p=Path(root)/"hunyuan3d-paint-v2-0-turbo/vae"
torch.set_num_threads(4)
torch.set_num_interop_threads(1)
model=AutoencoderKL.from_pretrained(p,torch_dtype=torch.float32,local_files_only=True,use_safetensors=False).eval().to("cpu")
im=Image.open("reference-source/cpu-jobs/1f04b6e3e07b1d001c92ebf8d52d8d0c/reference.png").convert("RGB").resize((512,512))
x=torch.from_numpy(np.array(im).copy()).permute(2,0,1)[None].float()/127.5-1
t=time.perf_counter()
with torch.inference_mode():
    z=model.encode(x).latent_dist.mode()
    y=model.decode(z).sample
elapsed=time.perf_counter()-t
assert y.device.type=="cpu" and torch.isfinite(y).all() and y.shape==x.shape
rgb=((y[0].permute(1,2,0).clamp(-1,1)+1)*127.5).byte().numpy()
Image.fromarray(rgb).save(out/"paint-vae-reconstruction.png")
report={"status":"PASS","component":"official Paint VAE","device":"cpu","latent_shape":list(z.shape),"output_shape":list(y.shape),"seconds":elapsed,"mae":float((x-y).abs().mean()),"parameters":sum(p.numel() for p in model.parameters())}
(out/"paint-vae.json").write_text(json.dumps(report,indent=2))
print(json.dumps(report))
