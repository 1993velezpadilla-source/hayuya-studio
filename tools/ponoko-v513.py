"""Hunyuan Mini Turbo ONNX CPU image-to-GLB qualification.
Source graph contract: https://huggingface.co/creador/hunyuan3d-2mini-turbo-onnx
No GPU endpoint or fallback geometry. Only public checkpoint downloads.
"""
import argparse, gc, hashlib, json, os, time, platform, psutil
from pathlib import Path
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw
from huggingface_hub import hf_hub_download, model_info
from skimage.measure import marching_cubes
import trimesh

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
def session(path,threads,arena=False,provider="CPUExecutionProvider",level="ALL"):
    o=ort.SessionOptions()
    o.graph_optimization_level=getattr(ort.GraphOptimizationLevel,"ORT_"+("ENABLE_"+level if level!="DISABLE" else "DISABLE_ALL"))
    o.intra_op_num_threads=threads
    o.inter_op_num_threads=1
    o.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    o.enable_cpu_mem_arena=arena
    o.enable_mem_pattern=arena
    return ort.InferenceSession(str(path),sess_options=o,providers=[(provider,{"device_type":"CPU","precision":"FP32","num_of_threads":str(threads)}),"CPUExecutionProvider"] if provider=="OpenVINOExecutionProvider" else [provider])
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--resolution",type=int,default=48,choices=[32,48,64,96,128,256,512])
    p.add_argument("--refine-resolution",type=int,choices=[64,96,128,256,512])
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--batch",type=int,default=2048,choices=[1024,2048,4096])
    p.add_argument("--image",type=Path)
    p.add_argument("--provider",default="CPUExecutionProvider")
    p.add_argument("--probe-only",action="store_true")
    a=p.parse_args()
    if a.provider not in ort.get_available_providers(): raise RuntimeError("Requested provider unavailable: "+a.provider)
    if a.refine_resolution is not None and a.refine_resolution<=a.resolution: p.error("Refinement must exceed base resolution")
    resolutions=[a.resolution]+([a.refine_resolution] if a.refine_resolution else [])
    out=Path("reports/mini-cpu")
    out.mkdir(parents=True,exist_ok=True)
    report={"threads":a.threads,"cpu_affinity":len(psutil.Process().cpu_affinity()),"status":"FAIL","engine":"Hunyuan3D-2mini-Turbo ONNX","provider":a.provider,"ort":ort.__version__,"resolution":a.resolution,"resolutions":resolutions,"meshes":[],"latents":3072,"seed":1234,"stages":{}}
    start=time.monotonic()
    def save(stage):
        report["stage"]=stage
        report["elapsed_seconds"]=round(time.monotonic()-start,3)
        report["peak_rss_mib"]=round(max(report.get('peak_rss_mib',0),psutil.Process().memory_info().rss/1048576),2)
        (out/"result.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps({"stage":stage,"elapsed_seconds":report["elapsed_seconds"],"peak_rss_mib":report["peak_rss_mib"]}),flush=True)
    def complete(stage,t):
        report["stages"][stage]=round(time.monotonic()-t,3)
        save(stage+"_complete")
    try:
        save("download")
        t=time.monotonic()
        revision="a7ba7383016f58d2552876244864bf5a91700eb9"
        report["model_revision"]=revision
        models={}
        for file,expected in WEIGHTS.items():
            path=hf_hub_download(REPO,file,revision=revision,token=False)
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
        s=session(models["dinov2_giant_1022_int8.onnx"],a.threads,False,a.provider)
        cond=s.run(["cond"],{"image":image})[0]
        if cond.shape!=(1,5330,1536): raise ValueError("Unexpected conditioning shape "+str(cond.shape))
        finite(cond,"conditioning")
        del s,image
        gc.collect()
        complete("encoder",t)
        save("dit")
        t=time.monotonic()
        s=session(models["dit_turbo.onnx"],a.threads,False,a.provider)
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
        s=session(models["vae_kv.onnx"],a.threads,False,a.provider)
        k,v=s.run(["k","v"],{"latents":x})
        finite(k,"keys");finite(v,"values")
        del s,x
        gc.collect()
        complete("vae_kv",t)
        save("vae_query")
        # Calibrate identical inputs on the assigned CPU.
        import subprocess
        report["requested_precision"]="FP32"
        report["available_providers"]=ort.get_available_providers()
        report["cpu_diagnostics"]=platform.platform()+" "+platform.processor()
        report["cpu_flags"]=__import__("cpuinfo").get_cpu_info().get("flags",[])
        if platform.system()=="Linux": report["cpu_diagnostics"]+=subprocess.check_output(["lscpu"],text=True)
        probe=np.random.default_rng(2026).uniform(-1.01,1.01,(1,8192,3)).astype(np.float32)
        trials=[]
        reference=None
        from concurrent.futures import ThreadPoolExecutor
        for workers,threads in ((1,4),(1,2),(2,2),(4,1)):
            sessions=[session(models["vae_query.onnx"],threads,True,"CPUExecutionProvider","ALL") for _ in range(workers)]
            for batch in (512,1024,2048,4096):
                feeds=[{"points":np.ascontiguousarray(probe[:,i:i+batch]),"k":k,"v":v} for i in range(0,8192,batch)]
                def lane(j):
                    return [(i,sessions[j].run(["logits"],feeds[i])[0].reshape(-1)) for i in range(j,len(feeds),workers)]
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    def run_probe():
                        parts=[pair for group in pool.map(lane,range(workers)) for pair in group]
                        return np.concatenate([x[1] for x in sorted(parts,key=lambda x:x[0])])
                    warm=run_probe()
                    finite(warm,"benchmark")
                    if reference is None: reference=warm.copy()
                    error=float(np.max(np.abs(warm-reference)))
                    timings=[]
                    for repeat in range(5):
                        tick=time.perf_counter()
                        result=run_probe()
                        timings.append(time.perf_counter()-tick)
                        finite(result,"benchmark")
                        error=max(error,float(np.max(np.abs(result-reference))))
                trials.append({"provider":"CPUExecutionProvider","workers":workers,"threads":threads,"arena":True,"batch":batch,"median_seconds":float(np.median(timings)),"max_logit_error":error})
            del sessions
            gc.collect()
        eligible=[q for q in trials if q["max_logit_error"]<=1e-4]
        if not eligible: raise RuntimeError("No numerically compatible CPU configuration")
        best=min(eligible,key=lambda q:q["median_seconds"])
        report["cpu_calibration"]={"trials":trials,"selected":best,"comparison":"same runner, independent attention query batches, bounded thread budget"}
        a.batch=best["batch"]
        save("cpu_calibrated")
        if a.probe_only:
            report["status"]="PASS"
            save("probe_complete")
            print(json.dumps(report,indent=2),flush=True)
            return
        sessions=[session(models["vae_query.onnx"],best["threads"],best["arena"],best["provider"]) for _ in range(best["workers"])]
        pool=ThreadPoolExecutor(max_workers=best["workers"])
        a.batch=best["batch"]*best["workers"]
        for resolution in resolutions:
            stage="decode_"+str(resolution)
            save(stage)
            t=time.monotonic()
            axis=np.linspace(-1.01,1.01,resolution,dtype=np.float32)
            # Stream the coordinate grid instead of allocating all 3D points.
            count=resolution**3
            def evaluate(indices, ax, n):
                batch=np.stack((ax[indices//(n*n)],ax[(indices//n)%n],ax[indices%n]),axis=-1)
                def lane(j):
                    chunk=batch[j*best["batch"]:(j+1)*best["batch"]]
                    return sessions[j].run(["logits"],{"points":chunk[None],"k":k,"v":v})[0].reshape(-1)
                y=np.concatenate(list(pool.map(lane,range((len(batch)+best["batch"]-1)//best["batch"]))))
                finite(y,"occupancy")
                if len(y)!=len(batch): raise ValueError("Query output length mismatch")
                return y
            queried=0
            if resolution==512:
                from scipy.ndimage import zoom, maximum_filter, minimum_filter
                n=128
                coarse_axis=np.linspace(-1.01,1.01,n,dtype=np.float32)
                coarse=np.empty(n**3,np.float32)
                for i in range(0,len(coarse),a.batch):
                    idx=np.arange(i,min(i+a.batch,len(coarse)),dtype=np.int64)
                    coarse[i:i+len(idx)]=evaluate(idx,coarse_axis,n)
                queried+=len(coarse)
                coarse=coarse.reshape((n,)*3)
                band=(minimum_filter(coarse,size=5)<=0.08)&(maximum_filter(coarse,size=5)>=-0.08)
                logits=zoom(coarse,4,order=1,prefilter=False).reshape(-1)
                assert len(logits)==count
                mask=zoom(band,4,order=0,prefilter=False).reshape(-1)
                for offset in range(0,count,262144):
                    ids=np.flatnonzero(mask[offset:offset+262144]).astype(np.int64)+offset
                    for i in range(0,len(ids),a.batch):
                        idx=ids[i:i+a.batch]
                        logits[idx]=evaluate(idx,axis,resolution)
                        queried+=len(idx)
                    report["queried_points"]=queried
                    if offset%(262144*16)==0: save(stage)
                del mask,band,coarse
                report["adaptive"]={"coarse_resolution":128,"actual_queries":queried,"dense_equivalent":count,"approximate_outside_band":True}
            else:
                logits=np.empty(count,dtype=np.float32)
                for i in range(0,count,1024):
                    idx=np.arange(i,min(i+1024,count),dtype=np.int64)
                    logits[i:i+len(idx)]=evaluate(idx,axis,resolution)
                    queried+=len(idx)
                    if i%(1024*64)==0: save(stage)
            lo,hi=float(logits.min()),float(logits.max())
            if not lo<0<hi: raise ValueError("No zero crossing at "+str(resolution))
            query_seconds=time.monotonic()-t
            t=time.monotonic()
            verts,faces,_,_=marching_cubes(logits.reshape((resolution,)*3),level=0,spacing=(2.02/(resolution-1),)*3,gradient_direction="ascent",allow_degenerate=False)
            mesh=trimesh.Trimesh(vertices=verts-1.01,faces=faces,process=False)
            if len(mesh.faces)<1 or len(mesh.vertices)<3: raise ValueError("Empty mesh")
            finite(mesh.vertices,"vertices")
            if mesh.faces.min()<0 or mesh.faces.max()>=len(mesh.vertices): raise ValueError("Invalid triangle indices")
            if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume<=0: raise ValueError("Mesh closure or orientation failed")
            target=out/("generated-"+str(resolution)+".glb")
            mesh.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(baseColorFactor=[220,220,220,255],metallicFactor=0.,roughnessFactor=.8,alphaMode="OPAQUE",doubleSided=False))
            target.write_bytes(trimesh.exchange.gltf.export_glb(mesh.scene(),include_normals=True,unitize_normals=True))
            reread=trimesh.load(target,force="scene",process=False)
            if not any(isinstance(g,trimesh.Trimesh) and len(g.faces)>0 for g in reread.geometry.values()): raise ValueError("Invalid exported GLB")
            record={"resolution":resolution,"queried_points":queried,"occupancy_range":[lo,hi],"vertices":len(mesh.vertices),"faces":len(mesh.faces),"watertight":bool(mesh.is_watertight),"winding_consistent":bool(mesh.is_winding_consistent),"signed_volume":float(mesh.volume),"bounds":mesh.bounds.tolist(),"glb_bytes":target.stat().st_size,"glb_sha256":digest(target),"query_seconds":round(query_seconds,3),"mesh_seconds":round(time.monotonic()-t,3)}
            report["meshes"].append(record)
            print(json.dumps(record),flush=True)
            save(stage+"_complete")
            del logits,mesh,verts,faces,reread
            gc.collect()
        pool.shutdown()
        del sessions,k,v
        report["status"]="PASS"
        save("complete")
        print(json.dumps(report,indent=2),flush=True)
    except Exception as exc:
        report.update(status="FAIL",error_type=type(exc).__name__,error=str(exc)[:1000])
        save(report.get("stage","failed"))
        raise
if __name__=="__main__":main()
