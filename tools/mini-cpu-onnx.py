"""Hunyuan Mini Turbo ONNX CPU image-to-GLB qualification.
Source graph contract: https://huggingface.co/creador/hunyuan3d-2mini-turbo-onnx
No GPU endpoint or fallback geometry. Only public checkpoint downloads.
"""
import argparse, gc, hashlib, json, os, resource, time
from pathlib import Path
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw
from skimage.measure import marching_cubes
import trimesh
from scipy.ndimage import map_coordinates

REPO="creador/hunyuan3d-2mini-turbo-onnx"
WEIGHTS={
    "dinov2_giant_1022_int8.onnx":"8429fb4bde0bccf4ed87429cd457f18993bcbc88a090512ea93192c8931c0de2",
    "dit_turbo.onnx":"c86df6cba75bb91874d521004a650d3d5ac7ce6b2406955e62ca6d54a9b6be7a",
    "vae_kv.onnx":"e508ca1b332394f0c996fd0157f4f0b4a4f76178e8fcbaa13e3e4a51b9de217e",
    "vae_query.onnx":"22c85052811c07ebac315b55a2c94a767723105767ed257832167d1a5838f310",
}
def digest(p):
    with open(p,"rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def fixture(p):
    im=Image.new("RGB",(512,512),"white")
    d=ImageDraw.Draw(im)
    d.polygon([(112,185),(256,110),(400,185),(256,260)],fill="#c2a0ed")
    d.polygon([(112,185),(256,260),(256,410),(112,335)],fill="#875cb7")
    d.polygon([(256,260),(400,185),(400,335),(256,410)],fill="#62428f")
    im.save(p)
def finite(arr, label):
    if not np.isfinite(arr).all(): raise ValueError(label+" contains nonfinite values")
def session(path,threads):
    o=ort.SessionOptions()
    o.intra_op_num_threads=threads
    o.inter_op_num_threads=1
    o.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    o.enable_cpu_mem_arena=False
    o.enable_mem_pattern=False
    return ort.InferenceSession(str(path),sess_options=o,providers=["CPUExecutionProvider"])
def reconstruct_outward(field, extent):
    # Establish exterior polarity from the six domain faces, never from mesh volume.
    boundary=np.concatenate([np.take(field,i,axis=a).ravel() for a in range(3) for i in (0,-1)])
    if np.all(boundary<0): polarity=1
    elif np.all(boundary>0): polarity=-1
    else: raise ValueError("Surface intersects sampling boundary; cannot certify exterior")
    field=np.asarray(field*polarity,dtype=np.float32)
    step=2*extent/(field.shape[0]-1)
    verts,faces,_,_=marching_cubes(field,level=0,spacing=(step,)*3,gradient_direction="descent",allow_degenerate=False)
    mesh=trimesh.Trimesh(vertices=verts-extent,faces=faces,process=False)
    before=float(mesh.volume)
    trimesh.repair.fix_winding(mesh)
    shells=mesh.split(only_watertight=False)
    corrected=[]
    for shell in shells:
        centers=(shell.triangles_center+extent)/step
        normals=shell.face_normals
        def sample(points):
            return map_coordinates(field,points.T,order=1,mode="nearest")
        delta=sample(centers-0.25*normals)-sample(centers+0.25*normals)
        score=float(np.average(delta,weights=shell.area_faces))
        if score<0:
            shell.invert()
            delta=-delta
            score=-score
        agreement=float(np.sum(shell.area_faces[delta>0])/shell.area)
        if score<=0 or agreement<0.95: raise ValueError("Exterior field orientation ambiguous: "+str(agreement))
        if not shell.is_watertight or not shell.is_winding_consistent: raise ValueError("Invalid shell topology")
        corrected.append(shell)
    mesh=trimesh.util.concatenate(corrected)
    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume<=0: raise ValueError("Invalid reconstructed solid")
    return mesh,before,polarity

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--resolution",type=int,default=48,choices=[32,48,64,96,128])
    p.add_argument("--refine-resolution",type=int,choices=[64,96,128])
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--image",type=Path)
    p.add_argument("--weights-dir",type=Path,help="Verified local ONNX weights; no network access or HF client required")
    a=p.parse_args()
    if a.refine_resolution is not None and a.refine_resolution<=a.resolution: p.error("Refinement must exceed base resolution")
    resolutions=[a.resolution]+([a.refine_resolution] if a.refine_resolution else [])
    out=Path("reports/mini-cpu")
    out.mkdir(parents=True,exist_ok=True)
    report={"status":"FAIL","engine":"Hunyuan3D-2mini-Turbo ONNX","provider":"CPUExecutionProvider","ort":ort.__version__,"resolution":a.resolution,"resolutions":resolutions,"meshes":[],"latents":3072,"seed":1234,"stages":{}}
    start=time.monotonic()
    def save(stage):
        report["stage"]=stage
        report["elapsed_seconds"]=round(time.monotonic()-start,3)
        report["peak_rss_mib"]=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2)
        (out/"result.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps({"stage":stage,"elapsed_seconds":report["elapsed_seconds"],"peak_rss_mib":report["peak_rss_mib"]}),flush=True)
    def complete(stage,t):
        report["stages"][stage]=round(time.monotonic()-t,3)
        save(stage+"_complete")
    try:
        save("download")
        t=time.monotonic()
        models={}
        if a.weights_dir is None:
            from huggingface_hub import hf_hub_download, model_info
            revision=model_info(REPO,token=False).sha
        else:
            revision="local-sha256-pinned"
        report["model_revision"]=revision
        report["weight_source"]="local" if a.weights_dir is not None else "hub"
        for file,expected in WEIGHTS.items():
            path=a.weights_dir/file if a.weights_dir is not None else Path(hf_hub_download(REPO,file,revision=revision,token=False))
            if digest(path)!=expected: raise RuntimeError("Weight SHA256 mismatch: "+file)
            models[file]=Path(path)
        report["verified_weights"]=WEIGHTS
        complete("download",t)
        ref=out/"reference.png"
        if a.image:
            Image.open(a.image).convert("RGBA").save(ref)
        else: fixture(ref)
        report["image_sha256"]=digest(ref)
        im=Image.open(ref).convert("RGBA")
        # Center the isolated object on white at approximately 85% frame occupancy.
        white=Image.new("RGBA",im.size,"white");white.alpha_composite(im)
        rgb=white.convert("RGB")
        mask=np.any(np.asarray(rgb)<245,axis=2)
        yy,xx=np.where(mask)
        if not len(xx): raise ValueError("No foreground")
        obj=rgb.crop((int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1))
        obj.thumbnail((869,869),Image.Resampling.LANCZOS)
        # Enlarge small inputs too, preserving aspect ratio.
        scale=869/max(obj.size)
        if scale>1: obj=obj.resize(tuple(max(1,round(v*scale)) for v in obj.size),Image.Resampling.LANCZOS)
        frame=Image.new("RGB",(1022,1022),"white")
        frame.paste(obj,((1022-obj.width)//2,(1022-obj.height)//2))
        image=np.ascontiguousarray((np.asarray(frame,dtype=np.float32)/255).transpose(2,0,1)[None])
        save("encoder")
        t=time.monotonic()
        s=session(models["dinov2_giant_1022_int8.onnx"],a.threads)
        cond=s.run(["cond"],{"image":image})[0]
        if cond.shape!=(1,5330,1536): raise ValueError("Unexpected conditioning shape "+str(cond.shape))
        finite(cond,"conditioning")
        del s,image
        gc.collect()
        complete("encoder",t)
        save("dit")
        t=time.monotonic()
        s=session(models["dit_turbo.onnx"],a.threads)
        x=np.random.default_rng(1234).standard_normal((1,3072,64),dtype=np.float32)
        sigmas=np.asarray([0,199/999,399/999,599/999,799/999,1],dtype=np.float32)
        for i in range(5):
            st=time.monotonic()
            v=s.run(["v"],{"x":x,"t":sigmas[i:i+1],"cond":cond,"guidance":np.array([5.0],np.float32)})[0]
            finite(v,"velocity")
            x=np.ascontiguousarray(x+(sigmas[i+1]-sigmas[i])*v,dtype=np.float32)
            finite(x,"latents")
            complete("dit_step_"+str(i+1),st)
        del s,cond,v
        gc.collect()
        complete("dit",t)
        checkpoint=out/"latents.npy"
        np.save(checkpoint,x,allow_pickle=False)
        report["latent_checkpoint"]={"sha256":digest(checkpoint),"shape":list(x.shape),"dtype":str(x.dtype),"image_sha256":report["image_sha256"],"model_revision":revision,"seed":1234,"guidance":5.0,"sigmas":sigmas.tolist()}
        save("vae_kv")
        t=time.monotonic()
        s=session(models["vae_kv.onnx"],a.threads)
        k,v=s.run(["k","v"],{"latents":x})
        finite(k,"keys");finite(v,"values")
        del s,x
        gc.collect()
        complete("vae_kv",t)
        save("vae_query")
        s=session(models["vae_query.onnx"],a.threads)
        for resolution in resolutions:
            stage="decode_"+str(resolution)
            save(stage)
            t=time.monotonic()
            axis=np.linspace(-1.15,1.15,resolution,dtype=np.float32)
            # Stream the coordinate grid instead of allocating all 3D points.
            count=resolution**3
            logits=np.empty(count,dtype=np.float32)
            for i in range(0,count,1024):
                idx=np.arange(i,min(i+1024,count),dtype=np.int64)
                batch=np.stack((axis[idx//(resolution**2)],axis[(idx//resolution)%resolution],axis[idx%resolution]),axis=-1)
                y=s.run(["logits"],{"points":batch[None],"k":k,"v":v})[0].reshape(-1)
                finite(y,"occupancy")
                if len(y)!=len(batch): raise ValueError("Query output length mismatch")
                logits[i:i+len(batch)]=y
                if i%(1024*64)==0:
                    report["queried_points"]=i+len(batch)
                    save(stage)
            lo,hi=float(logits.min()),float(logits.max())
            if not lo<0<hi: raise ValueError("No zero crossing at "+str(resolution))
            query_seconds=time.monotonic()-t
            t=time.monotonic()
            mesh,signed_volume_before,field_polarity=reconstruct_outward(logits.reshape((resolution,)*3),1.15)
            target=out/("generated-"+str(resolution)+".glb")
            mesh.export(target,include_normals=True)
            reread=trimesh.load(target,force="scene",process=False)
            if not any(isinstance(g,trimesh.Trimesh) and len(g.faces)>0 for g in reread.geometry.values()): raise ValueError("Invalid exported GLB")
            for g in reread.geometry.values():
                if isinstance(g,trimesh.Trimesh):
                    if not g.is_winding_consistent or not g.is_watertight or g.volume<=0: raise ValueError("Exported winding invalid")
            record={"field_polarity":field_polarity,"signed_volume_before":signed_volume_before,"signed_volume_after":float(mesh.volume),"winding_consistent":bool(mesh.is_winding_consistent),"resolution":resolution,"queried_points":count,"occupancy_range":[lo,hi],"vertices":len(mesh.vertices),"faces":len(mesh.faces),"watertight":bool(mesh.is_watertight),"bounds":mesh.bounds.tolist(),"glb_bytes":target.stat().st_size,"glb_sha256":digest(target),"query_seconds":round(query_seconds,3),"mesh_seconds":round(time.monotonic()-t,3)}
            report["meshes"].append(record)
            print(json.dumps(record),flush=True)
            save(stage+"_complete")
            del logits,mesh,reread
            gc.collect()
        del s,k,v
        report["status"]="PASS"
        save("complete")
        print(json.dumps(report,indent=2),flush=True)
    except Exception as exc:
        report.update(status="FAIL",error_type=type(exc).__name__,error=str(exc)[:1000])
        save(report.get("stage","failed"))
        raise
if __name__=="__main__":main()
