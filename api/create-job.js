const REPO="1993velezpadilla-source/config-old-3";
const BRANCH="art/hayuya-core-generalize-v1";
const API="https://api.github.com";

function ghHeaders(token){
  return {
    "Accept":"application/vnd.github+json",
    "Authorization":"Bearer "+token,
    "X-GitHub-Api-Version":"2022-11-28",
    "Content-Type":"application/json",
    "User-Agent":"HAYUYA-Studio"
  };
}
async function gh(token,path,options={}){
  const res=await fetch(API+path,{...options,headers:{...ghHeaders(token),...(options.headers||{})}});
  const text=await res.text();
  let data={};
  if(text){try{data=JSON.parse(text);}catch(_){data={raw:text};}}
  if(!res.ok){
    const err=new Error("GitHub "+res.status);
    err.status=res.status;err.data=data;throw err;
  }
  return data;
}
function slug(v){
  return String(v||"asset").toLowerCase().normalize("NFKD")
    .replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"").slice(0,48)||"asset";
}
function extFor(mime,name){
  const n=String(name||"").toLowerCase();
  if(mime==="image/png"||n.endsWith(".png"))return "png";
  if(mime==="image/webp"||n.endsWith(".webp"))return "webp";
  return "jpg";
}
function cleanB64(v){
  const s=String(v||"").replace(/^data:[^;]+;base64,/,"").replace(/\s+/g,"");
  if(!/^[A-Za-z0-9+/]*={0,2}$/.test(s))throw new Error("Invalid image base64");
  return s;
}
async function createBlob(token,content,encoding){
  const d=await gh(token,`/repos/${REPO}/git/blobs`,{
    method:"POST",body:JSON.stringify({content,encoding})
  });
  return d.sha;
}
async function headInfo(token){
  const ref=await gh(token,`/repos/${REPO}/git/ref/heads/${BRANCH}`);
  const sha=ref.object.sha;
  const commit=await gh(token,`/repos/${REPO}/git/commits/${sha}`);
  return {sha,tree:commit.tree.sha};
}

module.exports=async function handler(req,res){
  if(req.method!=="POST"){
    res.setHeader("Allow","POST");
    return res.status(405).json({error:"POST only"});
  }
  // Prefer a server-side secret, but allow a per-session browser token fallback.
  // This keeps HAYUYA usable even when the Vercel writer secret has not been provisioned yet.
  const suppliedToken=String(req.headers["x-hayuya-github-token"]||"").trim();
  const token=process.env.HAYUYA_GITHUB_TOKEN||process.env.GITHUB_TOKEN||process.env.GH_TOKEN||suppliedToken;
  if(!token)return res.status(503).json({
    error:"HAYUYA GitHub writer is not configured.",
    code:"github_not_configured",
    needs_github_token:true
  });

  const requiredPin=process.env.HAYUYA_EDITOR_PIN||"";
  if(requiredPin){
    const supplied=String(req.headers["x-hayuya-pin"]||"");
    if(supplied!==requiredPin)return res.status(401).json({
      error:"Invalid Hayuya editor PIN.",
      code:"invalid_editor_pin"
    });
  }

  const body=req.body&&typeof req.body==="object"?req.body:{};
  const title=String(body.title||"").trim().slice(0,120);
  if(!title)return res.status(400).json({error:"Title is required."});
  const images=Array.isArray(body.images)?body.images:[];
  const uploads=Array.isArray(body.uploads)?body.uploads:[];
  if(images.length&&uploads.length)return res.status(400).json({error:"Send images or uploads, not both."});
  const sourceItems=uploads.length?uploads:images;
  const primary=sourceItems.find(x=>x&&x.role==="primary");
  if(!primary)return res.status(400).json({error:"Primary reference is required."});
  if(sourceItems.length>48)return res.status(400).json({error:"Too many images; max 48 per web job."});

  const allowedProfiles=new Set([
    "auto","character.humanoid","character.creature","weapon.firearm","weapon.melee",
    "prop.mechanical","vehicle","foliage.grass","foliage.tree","prop.static","environment.modular"
  ]);
  const assetProfile=allowedProfiles.has(body.asset_profile)?body.asset_profile:"auto";
  const allowedFamilies=new Set([
    "auto","handgun_semiauto","revolver","shotgun_pump_tube","shotgun_semiauto_tube",
    "shotgun_break_open","rifle_magazine","rifle_bolt_action","lmg_beltfed","launcher"
  ]);
  const weaponFamily=assetProfile==="weapon.firearm"&&allowedFamilies.has(body.weapon_family)
    ? body.weapon_family:"auto";
  const quality=["standard","high","ultra"].includes(body.texture_quality)?body.texture_quality:"high";
  const profile=quality==="ultra"?"ultra":quality==="high"?"monster":"game";
  const portable=quality==="ultra"?"flagship":"high";
  const mode=assetProfile==="auto"?"auto":
    assetProfile.startsWith("character.")?"character":
    assetProfile==="environment.modular"?"architecture":"prop";

  const stamp=Date.now().toString(36);
  const jobId=(slug(title)+"-"+stamp).slice(0,72);
  const root=`hayuya/assets/${jobId}`;

  let totalDecoded=0;
  const blobEntries=[];
  const refFiles=[];
  const detailFiles=[];
  let geometryPath="";

  for(let i=0;i<sourceItems.length;i++){
    const img=sourceItems[i]||{};
    const role=img.role==="primary"?"primary":img.role==="detail"?"detail":"view";
    const ext=extFor(String(img.mime||""),String(img.name||""));
    let path;
    if(role==="primary"){
      path=`${root}/geometry/primary.${ext}`;
      geometryPath=path;
    }else if(role==="detail"){
      path=`${root}/details/detail-${String(detailFiles.length+1).padStart(2,"0")}.${ext}`;
      detailFiles.push(path);
    }else{
      path=`${root}/references/view-${String(refFiles.length+1).padStart(2,"0")}.${ext}`;
      refFiles.push(path);
    }

    if(uploads.length){
      const sha=String(img.sha||"").trim().toLowerCase();
      const bytes=Number(img.bytes||0);
      if(!/^[0-9a-f]{40}$/.test(sha))return res.status(400).json({error:"Invalid staged image blob SHA."});
      if(bytes<256||bytes>3_000_000)return res.status(413).json({error:"Each staged image must be under 3 MB."});
      blobEntries.push({path,sha});
    }else{
      const b64=cleanB64(img.data_b64);
      const bytes=Math.floor(b64.length*3/4);
      totalDecoded+=bytes;
      if(bytes<256||bytes>3_000_000)return res.status(413).json({error:"Each image must be under 3 MB after phone optimization."});
      blobEntries.push({path,b64});
    }
  }
  // Legacy all-in-one uploads remain bounded. The Studio now stages each image
  // separately as a Git blob so 6-16 references do not hit one giant request.
  if(!uploads.length&&totalDecoded>7_000_000)return res.status(413).json({error:"Combined image payload is too large; update HAYUYA Studio or use fewer views."});
  if(!geometryPath)return res.status(400).json({error:"Primary reference is missing."});

  try{
    const blobs=[];
    for(const item of blobEntries){
      blobs.push({
        path:item.path,
        sha:item.sha||await createBlob(token,item.b64,"base64")
      });
    }

    const request={
      schema:2,
      job_id:jobId,
      owner:"HAYUYA_WEB",
      title,
      geometry_input:geometryPath,
      reference_dir:refFiles.length?`${root}/references`:"",
      detail_dir:detailFiles.length?`${root}/details`:"",
      profile,
      mode,
      asset_profile:assetProfile,
      weapon_family:weaponFamily,
      animation_requested:body.animation_requested!==false,
      motion_profile:"hayuya_auto",
      texture_quality:quality,
      portable_target:portable,
      gpu_vram:24,
      backends:refFiles.length
        ?"trellis,hunyuan3d_2_1,pixal3d,unique3d,hi3dgen,trellis2,triposg,spar3d,triposr"
        :"hunyuan3d_2_1,pixal3d,unique3d,hi3dgen,trellis2,triposg,spar3d,triposr",
      retry_token:"web-"+stamp
    };
    const requestPath=`hayuya/jobs/requests/${jobId}.json`;
    const requestSha=await createBlob(token,JSON.stringify(request,null,2)+"\n","utf-8");
    blobs.push({path:requestPath,sha:requestSha});

    let committed=null;
    for(let attempt=1;attempt<=4;attempt++){
      const head=await headInfo(token);
      const tree=await gh(token,`/repos/${REPO}/git/trees`,{
        method:"POST",
        body:JSON.stringify({
          base_tree:head.tree,
          tree:blobs.map(x=>({path:x.path,mode:"100644",type:"blob",sha:x.sha}))
        })
      });
      const commit=await gh(token,`/repos/${REPO}/git/commits`,{
        method:"POST",
        body:JSON.stringify({
          message:`hayuya: queue web model ${jobId}`,
          tree:tree.sha,
          parents:[head.sha]
        })
      });
      try{
        await gh(token,`/repos/${REPO}/git/refs/heads/${BRANCH}`,{
          method:"PATCH",body:JSON.stringify({sha:commit.sha,force:false})
        });
        committed=commit.sha;
        break;
      }catch(err){
        if(err.status!==422 && err.status!==409)throw err;
        if(attempt===4)throw err;
      }
    }
    return res.status(202).json({
      ok:true,job_id:jobId,commit:committed,
      message:"HAYUYA job queued. It will appear in the Hub automatically."
    });
  }catch(err){
    const authFailure=!!(err&&(err.status===401||err.status===403));
    return res.status(authFailure?401:502).json({
      error:authFailure?"GitHub authorization failed.":"Could not queue HAYUYA job.",
      code:authFailure?"github_auth_failed":"github_write_failed",
      detail:(err&&err.data&&err.data.message)||String(err&&err.message||err)
    });
  }
};
