"""Hunyuan Mini Turbo ONNX CPU image-to-GLB qualification.
Source graph contract: https://huggingface.co/creador/hunyuan3d-2mini-turbo-onnx
No GPU endpoint or fallback geometry. Only public checkpoint downloads.
"""
import argparse, gc, hashlib, json, os, resource, time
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
def session(path,threads):
    o=ort.SessionOptions()
    o.intra_op_num_threads=threads
    o.inter_op_num_threads=1
    o.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    o.enable_cpu_mem_arena=False
    o.enable_mem_pattern=False
    return ort.InferenceSession(str(path),sess_options=o,providers=["CPUExecutionProvider"])
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--resolution",type=int,default=48,choices=[32,48,64,96,128,256,512,1024])
    p.add_argument("--refine-resolution",type=int,choices=[64,96,128,256,512])
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--image",type=Path)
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
        revision=model_info(REPO,token=False).sha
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
            axis=np.linspace(-1.01,1.01,resolution,dtype=np.float32)
            # Stream the coordinate grid instead of allocating all 3D points.
            count=resolution**3
            from scipy.ndimage import minimum_filter, maximum_filter
            n=128
            ca=np.linspace(-1.01,1.01,n,dtype=np.float32)
            def evaluate(points):
                length=len(points)
                if length<1024: points=np.concatenate((points,np.repeat(points[-1:],1024-length,axis=0)))
                y=s.run(["logits"],{"points":points[None],"k":k,"v":v})[0].reshape(-1)[:length]
                finite(y,"occupancy")
                assert len(y)==length
                return y
            coarse=np.empty(n**3,np.float32)
            for i in range(0,len(coarse),1024):
                idx=np.arange(i,min(i+1024,len(coarse)))
                coarse[i:i+len(idx)]=evaluate(np.stack((ca[idx//(n*n)],ca[(idx//n)%n],ca[idx%n]),axis=-1))
            coarse=coarse.reshape((n,)*3)
            band=(minimum_filter(coarse,size=5)<=.08)&(maximum_filter(coarse,size=5)>=-.08)
            from scipy.ndimage import map_coordinates
            verts_all=[]; faces_all=[]; offset=0; queried=n**3; tiles=0
            spacing=2.02/(resolution-1)
            for x0 in range(0,resolution-1,64):
                for y0 in range(0,resolution-1,64):
                    for z0 in range(0,resolution-1,64):
                        starts=np.array([x0,y0,z0])
                        ends=np.minimum(starts+64,resolution-1)
                        low=np.maximum(0,np.floor(starts*(n-1)/(resolution-1)).astype(int)-1)
                        high=np.minimum(n,np.ceil(ends*(n-1)/(resolution-1)).astype(int)+2)
                        if not band[low[0]:high[0],low[1]:high[1],low[2]:high[2]].any(): continue
                        grid=np.stack(np.meshgrid(*[np.arange(l,h+1) for l,h in zip(starts,ends)],indexing="ij"),axis=-1)
                        coords=grid.reshape(-1,3).T*(n-1)/(resolution-1)
                        vals=map_coordinates(coarse,coords,order=1,prefilter=False)
                        mask=map_coordinates(band.astype(np.uint8),coords,order=0,prefilter=False).astype(bool)
                        ids=np.flatnonzero(mask)
                        flat=grid.reshape(-1,3)
                        for i in range(0,len(ids),1024):
                            ix=ids[i:i+1024]
                            vals[ix]=evaluate(axis[flat[ix]])
                        queried+=len(ids); tiles+=1
                        if vals.min()<0<vals.max():
                            vv,ff,_,_=marching_cubes(vals.reshape(grid.shape[:3]),level=0,spacing=(1.,)*3,gradient_direction="ascent",allow_degenerate=False)
                            verts_all.append((vv.astype(np.float64)+starts));faces_all.append(ff+offset);offset+=len(vv)
                        if tiles%32==0:
                            report.update(queried_points=queried,tiles=tiles);save(stage)
            mesh=trimesh.Trimesh(vertices=np.concatenate(verts_all),faces=np.concatenate(faces_all),process=False)
            mesh.merge_vertices(digits_vertex=7)
            mesh.vertices=mesh.vertices*spacing-1.01
            mesh.update_faces(mesh.nondegenerate_faces())
            mesh.update_faces(mesh.unique_faces())
            mesh.remove_unreferenced_vertices()
            # Preserve the decoded geometry before any qualification or repair.
            raw=out/("geometry-"+str(resolution)+".npz")
            np.savez_compressed(raw,vertices=mesh.vertices,faces=mesh.faces)
            mesh.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(baseColorFactor=[220,220,220,255],metallicFactor=0.,roughnessFactor=.8,alphaMode="OPAQUE",doubleSided=False))
            diagnostic=out/("diagnostic-"+str(resolution)+".glb")
            diagnostic.write_bytes(trimesh.exchange.gltf.export_glb(mesh.scene(),include_normals=True,unitize_normals=True))
            report["geometry_checkpoint"]={"sha256":digest(raw),"bytes":raw.stat().st_size,"diagnostic_glb_sha256":digest(diagnostic)}
            save("geometry_checkpoint")
            trimesh.repair.fix_winding(mesh)
            if mesh.is_watertight:
                trimesh.repair.fix_normals(mesh,multibody=True)
            counts=np.bincount(mesh.edges_unique_inverse)
            report["seam_diagnostics"]={"weld_grid_digits":7,"marching_cubes_spacing":"unit_grid","boundary_edges":int((counts==1).sum()),"nonmanifold_edges":int((counts>2).sum()),"watertight":bool(mesh.is_watertight),"winding_consistent":bool(mesh.is_winding_consistent),"volume":float(mesh.volume)}
            save("seam_diagnostics")
            assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume>0,"Tile seam qualification failed"
            mesh.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(baseColorFactor=[220,220,220,255],metallicFactor=0.,roughnessFactor=.8,alphaMode="OPAQUE",doubleSided=False))
            target=out/("generated-"+str(resolution)+".glb")
            target.write_bytes(trimesh.exchange.gltf.export_glb(mesh.scene(),include_normals=True,unitize_normals=True))
            report["meshes"].append({"resolution":resolution,"queried_points":queried,"tiles":tiles,"vertices":len(mesh.vertices),"faces":len(mesh.faces),"watertight":bool(mesh.is_watertight),"winding_consistent":bool(mesh.is_winding_consistent),"signed_volume":float(mesh.volume),"glb_bytes":target.stat().st_size,"glb_sha256":digest(target)})
            save(stage+"_complete")
        del s,k,v
        report["status"]="PASS"
        save("complete")
        print(json.dumps(report,indent=2),flush=True)
    except Exception as exc:
        report.update(status="FAIL",error_type=type(exc).__name__,error=str(exc)[:1000])
        save(report.get("stage","failed"))
        raise
if __name__=="__main__":main()
