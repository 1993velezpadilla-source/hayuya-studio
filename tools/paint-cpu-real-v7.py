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
    import numpy as np
    import trimesh
    import pyrender
    from OpenGL import GL
    meshpath=next(Path("geometry").rglob("*.glb"))
    mesh=trimesh.load(meshpath,force="mesh",process=False)
    vertices=np.asarray(mesh.vertices)
    center=(vertices.max(0)+vertices.min(0))/2
    vertices=(vertices-center)/np.ptp(vertices,axis=0).max()*1.6
    mesh=trimesh.Trimesh(vertices=vertices,faces=mesh.faces,process=False)
    normals=np.asarray(mesh.vertex_normals)
    normal_colors=np.uint8(np.clip(normals*.5+.5,0,1)*255)
    position_colors=np.uint8(np.clip(vertices/1.6+.5,0,1)*255)
    renderer=pyrender.OffscreenRenderer(128,128)
    normal=[];position=[]
    for azim in [0,180]:
        angle=np.deg2rad(azim)
        eye=np.array([np.sin(angle),0,np.cos(angle)])*3
        z=eye/np.linalg.norm(eye); x=np.cross([0,1,0],z); y=np.cross(z,x)
        pose=np.eye(4);pose[:3,:3]=np.stack([x,y,z],axis=1);pose[:3,3]=eye
        for colors,collection,label in [(normal_colors,normal,"normal"),(position_colors,position,"position")]:
            mesh.visual.vertex_colors=colors
            scene=pyrender.Scene(bg_color=[0,0,0,0])
            scene.add(pyrender.Mesh.from_trimesh(mesh,smooth=True))
            scene.add(pyrender.OrthographicCamera(xmag=1,ymag=1),pose=pose)
            rgb,depth=renderer.render(scene,flags=pyrender.RenderFlags.FLAT)
            assert np.count_nonzero(depth)>100
            img=Image.fromarray(rgb[:,:,:3]);collection.append(img);img.save(out/f"{label}-{azim}.png")
    renderer.delete()
    t=time.perf_counter()
    with torch.inference_mode():
        result=pipe([ref],width=128,height=128,num_inference_steps=2,num_in_batch=2,camera_info_gen=[[21,15]],camera_info_ref=[[0]],normal_imgs=[normal],position_imgs=[position],generator=torch.Generator(device="cpu").manual_seed(0))
    for i,img in enumerate(result.images):
        img.save(out/f"paint-view-{i}.png")
    assert len(result.images)==2
    report.update(status="MULTIVIEW_SMOKE_PASS",seconds=time.perf_counter()-t,views=len(result.images),synthetic_geometry=False)
    save()
    print(json.dumps(report),flush=True)
except Exception as e:
    report.update(status="FAIL",error=repr(e));save();raise
