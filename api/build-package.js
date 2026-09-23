const REPO="1993velezpadilla-source/config-old-3";
const WORKFLOW="hayuya-character-package.yml";
const REF="art/hayuya-monster-v1";

module.exports=async function handler(req,res){
  if(req.method!=="POST"){
    res.setHeader("Allow","POST");
    return res.status(405).json({error:"POST only"});
  }

  const token=process.env.HAYUYA_GITHUB_TOKEN||process.env.GITHUB_TOKEN||process.env.GH_TOKEN||"";
  if(!token){
    return res.status(503).json({error:"HAYUYA package service is not connected to GitHub yet."});
  }

  const requiredPin=process.env.HAYUYA_EDITOR_PIN||"";
  if(requiredPin){
    const supplied=String(req.headers["x-hayuya-pin"]||"");
    if(supplied!==requiredPin)return res.status(401).json({error:"Invalid Hayuya editor PIN."});
  }

  const recipe=req.body;
  if(!recipe||typeof recipe!=="object")return res.status(400).json({error:"Invalid recipe."});
  const jobId=String(recipe.job_id||"");
  if(!/^[A-Za-z0-9._-]{1,100}$/.test(jobId))return res.status(400).json({error:"Invalid job_id."});

  const raw=JSON.stringify(recipe);
  if(Buffer.byteLength(raw,"utf8")>48000)return res.status(413).json({error:"Recipe is too large."});
  const recipeB64=Buffer.from(raw,"utf8").toString("base64");

  const gh=await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`,{
    method:"POST",
    headers:{
      "Accept":"application/vnd.github+json",
      "Authorization":`Bearer ${token}`,
      "X-GitHub-Api-Version":"2022-11-28",
      "Content-Type":"application/json",
      "User-Agent":"HAYUYA-Studio"
    },
    body:JSON.stringify({ref:REF,inputs:{recipe_b64:recipeB64}})
  });

  if(gh.status!==204){
    const body=await gh.text();
    return res.status(502).json({error:"GitHub package dispatch failed.",detail:body.slice(0,600)});
  }

  return res.status(202).json({
    ok:true,
    job_id:jobId,
    message:"Package build queued. Hayuya will save the ZIP to GitHub when the workflow passes."
  });
};
