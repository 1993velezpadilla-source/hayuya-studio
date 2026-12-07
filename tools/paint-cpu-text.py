import json,time,torch
from pathlib import Path
from huggingface_hub import snapshot_download
from transformers import CLIPTextModel,CLIPTokenizer
out=Path("reports");out.mkdir(exist_ok=True)
root=snapshot_download("tencent/Hunyuan3D-2",revision="9cd649ba6913f7a852e3286bad86bfa9a2d83dcf",allow_patterns=["hunyuan3d-paint-v2-0-turbo/text_encoder/*","hunyuan3d-paint-v2-0-turbo/tokenizer/*"])
p=Path(root)/"hunyuan3d-paint-v2-0-turbo"
torch.set_num_threads(4)
torch.set_num_interop_threads(1)
model=CLIPTextModel.from_pretrained(p/"text_encoder",torch_dtype=torch.float32,local_files_only=True).eval().to("cpu")
tokenizer=CLIPTokenizer.from_pretrained(p/"tokenizer",local_files_only=True)
inputs=tokenizer(["","a colorful 3D object"],padding="max_length",max_length=tokenizer.model_max_length,truncation=True,return_tensors="pt")
t=time.perf_counter()
with torch.inference_mode(): x=model(**inputs).last_hidden_state
elapsed=time.perf_counter()-t
assert x.device.type=="cpu" and torch.isfinite(x).all() and x.shape[0]==2
report={"status":"PASS","component":"official Paint text encoder","device":"cpu","shape":list(x.shape),"seconds":elapsed,"parameters":sum(p.numel() for p in model.parameters())}
(out/"paint-text.json").write_text(json.dumps(report,indent=2))
print(json.dumps(report))
