const REPO="1993velezpadilla-source/config-old-3";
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
function cleanB64(v){
  const s=String(v||"").replace(/^data:[^;]+;base64,/,"").replace(/\s+/g,"");
  if(!/^[A-Za-z0-9+/]*={0,2}$/.test(s))throw new Error("Invalid image base64");
  return s;
}

module.exports=async function handler(req,res){
  if(req.method!=="POST"){
    res.setHeader("Allow","POST");
    return res.status(405).json({error:"POST only"});
  }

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

  try{
    const body=req.body&&typeof req.body==="object"?req.body:{};
    const role=body.role==="primary"?"primary":body.role==="detail"?"detail":"view";
    const mime=String(body.mime||"");
    const name=String(body.name||"reference.webp").slice(0,180);
    if(!/^image\/(png|jpeg|webp)$/i.test(mime))return res.status(400).json({error:"PNG, JPG or WebP only."});
    const b64=cleanB64(body.data_b64);
    const bytes=Math.floor(b64.length*3/4);
    if(bytes<256||bytes>3_000_000)return res.status(413).json({error:"Each image must be under 3 MB after phone optimization."});
    const data=await gh(token,`/repos/${REPO}/git/blobs`,{
      method:"POST",
      body:JSON.stringify({content:b64,encoding:"base64"})
    });
    return res.status(201).json({ok:true,sha:data.sha,role,mime,name,bytes});
  }catch(err){
    const authFailure=!!(err&&(err.status===401||err.status===403));
    return res.status(authFailure?401:502).json({
      error:authFailure?"GitHub authorization failed.":"Could not stage HAYUYA reference.",
      code:authFailure?"github_auth_failed":"github_write_failed",
      detail:(err&&err.data&&err.data.message)||String(err&&err.message||err)
    });
  }
};
