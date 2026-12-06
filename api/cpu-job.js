const crypto=require("node:crypto");
const REPO="1993velezpadilla-source/hayuya-studio", BRANCH="hayuya-cpu-queue";
const BASE="https://api.github.com/repos/"+REPO;
const ID=/^[a-f0-9]{32}$/; const SHA=/^[a-f0-9]{40}$/;
function authorized(req,key){
 const supplied=String(req.headers["x-hayuya-cpu-key"]||"");
 if(supplied.length>512)return false;
 const a=crypto.createHash("sha256").update(supplied).digest();
 const b=crypto.createHash("sha256").update(key).digest();
 return crypto.timingSafeEqual(a,b);
}
// Session mode is opt-in and restricted to the unique Vercel preview URL.
 // Vercel Deployment Protection is the authentication boundary, not a spoofable identity header.
function previewSession(req,env){
 if(env.HAYUYA_CPU_VERCEL_SESSION!=="1"||env.VERCEL_ENV!=="preview"||env.VERCEL_GIT_COMMIT_REF!=="feature/hayuya-mini-cpu-v2")return false;
 const host=env.VERCEL_URL;
 if(typeof host!=="string"||!/^hayuya-studio-[a-z0-9-]+-xziel-zombies\.vercel\.app$/.test(host))return false;
 if(req.headers.host!==host||req.headers["x-hayuya-client"]!=="studio-v2")return false;
 if(req.headers["sec-fetch-site"]!=="same-origin")return false;
 if(req.method==="POST"&&req.headers.origin!=="https://"+host)return false;
 return true;
}
function imageKind(b){
 if(b.length>=8&&b.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10])))return "png";
 if(b.length>=3&&b[0]===255&&b[1]===216&&b[2]===255)return "jpg";
 if(b.length>=12&&b.toString("ascii",0,4)==="RIFF"&&b.toString("ascii",8,12)==="WEBP")return "webp";
 return null;
}
function createHandler({fetcher=global.fetch,env=process.env}={}){
 async function gh(path,method="GET",body){
  const r=await fetcher(BASE+path,{method,headers:{"Accept":"application/vnd.github+json","Authorization":"Bearer "+(env.HAYUYA_CPU_GITHUB_TOKEN||env.HAYUYA_GITHUB_TOKEN),"X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"Hayuya-CPU-Queue"},...(body?{body:JSON.stringify(body)}:{})});
  if(!r.ok){const e=new Error("GitHub request failed");e.status=r.status;throw e;}return r.json();
 }
 return async function(req,res){
  res.setHeader("Cache-Control","no-store");
  if(!["POST","GET"].includes(req.method))return res.status(405).json({error:"Method not allowed"});
  const key=env.HAYUYA_CPU_ACCESS_KEY;
  const session=previewSession(req,env);
  if(!(env.HAYUYA_CPU_GITHUB_TOKEN||env.HAYUYA_GITHUB_TOKEN)||env.HAYUYA_CPU_QUEUE_ENABLED!=="1")return res.status(503).json({error:"Private CPU queue not configured or enabled"});
  if(!session&&(!key||key.length<24||!authorized(req,key)))return res.status(401).json({error:"Use the protected preview URL or enter the private access key"});
  try{
   if(req.method==="GET"&&req.query?.health==="1"){
    const info=await gh("");
    if(info.private!==true)return res.status(503).json({error:"Private repository required"});
    await gh("/actions/runs?per_page=1");
    return res.status(200).json({ready:true,authentication:session?"vercel-preview":"access-key",write_permission_reported:info.permissions?.push===true});
   }
   if(req.method==="POST"){
    const body=req.body||{}, b64=body.image;
    if(typeof b64!=="string"||b64.length>4_000_000||!/^[A-Za-z0-9+/]+={0,2}$/.test(b64))return res.status(400).json({error:"Invalid image or size"});
    const buf=Buffer.from(b64,"base64"), ext=imageKind(buf);
    if(!ext||buf.length<128||buf.length>3_000_000)return res.status(400).json({error:"PNG, JPEG or WebP required (3 MB max)"});
    const info=await gh("");
    if(info.private!==true)return res.status(503).json({error:"Private repository required"});
    const id=crypto.randomBytes(16).toString("hex"), root="cpu-jobs/"+id;
    const manifest={schema:1,id,engine:"hunyuan-mini-cpu",image:root+"/reference."+ext,image_sha256:crypto.createHash("sha256").update(buf).digest("hex"),resolution:48,refine_resolution:128};
    const image=await gh("/git/blobs","POST",{content:b64,encoding:"base64"});
    const spec=await gh("/git/blobs","POST",{content:JSON.stringify(manifest)+"\n",encoding:"utf-8"});
    for(let i=0;i<3;i++){
     const ref=await gh("/git/ref/heads/"+BRANCH), head=ref.object.sha;
     const c=await gh("/git/commits/"+head);
     const tree=await gh("/git/trees","POST",{base_tree:c.tree.sha,tree:[{path:manifest.image,mode:"100644",type:"blob",sha:image.sha},{path:root+"/job.json",mode:"100644",type:"blob",sha:spec.sha}]});
     const commit=await gh("/git/commits","POST",{message:"hayuya-cpu: queue "+id,tree:tree.sha,parents:[head]});
     try{await gh("/git/refs/heads/"+BRANCH,"PATCH",{sha:commit.sha,force:false});return res.status(202).json({id,sha:commit.sha,status:"queued"});}
     catch(e){if(![409,422].includes(e.status)||i===2)throw e;}
    }
   }else{
    const {id,sha}=req.query||{};
    if(typeof id!=="string"||typeof sha!=="string"||!ID.test(id)||!SHA.test(sha))return res.status(400).json({error:"Invalid job identity"});
    const c=await gh("/git/commits/"+sha);
    if(c.message!=="hayuya-cpu: queue "+id)return res.status(404).json({error:"Job not found"});
    const runs=await gh("/actions/runs?branch="+BRANCH+"&head_sha="+sha+"&per_page=20");
    const run=(runs.workflow_runs||[]).find(x=>x.name==="HAYUYA Private CPU Job"&&x.head_sha===sha&&x.head_branch===BRANCH);
    if(!run)return res.status(200).json({id,sha,status:"queued"});
    const out={id,sha,status:run.status==="completed"?(run.conclusion==="success"?"ready":"failed"):run.status,run_url:"https://github.com/"+REPO+"/actions/runs/"+run.id};
    if(out.status==="ready"){
      const a=await gh("/actions/runs/"+run.id+"/artifacts");
      const match=(a.artifacts||[]).find(x=>x.name==="hayuya-cpu-"+id&&!x.expired);
      if(match)out.download_url=out.run_url+"/artifacts/"+match.id;else out.status="artifact_unavailable";
    }
    return res.status(200).json(out);
   }
  }catch(e){return res.status(e.status===404?404:502).json({error:"Queue or status request failed"});}
 };
}
module.exports=createHandler();module.exports.createHandler=createHandler;
