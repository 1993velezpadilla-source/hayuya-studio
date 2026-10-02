const REPO="1993velezpadilla-source/config-old-3";
const WORKFLOW="hayuya-queue.yml";
const BRANCH="art/hayuya-core-generalize-v1";
const ACTIONS_API=`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/runs?branch=${encodeURIComponent(BRANCH)}&per_page=40`;
const HUB_API=`https://api.github.com/repos/${REPO}/issues/55/comments`;
const RAW_ROOT=`https://raw.githubusercontent.com/${REPO}/refs/heads/${BRANCH}`;
const MODEL_ROOT=`${RAW_ROOT}/hayuya/models`;

let jobs=[];
let activeFilter="all";
let activeJob=null;
let activeManifest=null;
let pendingAnimationClip=null;
let activeAnimationSafe=false;

function safeRigPreview(manifest){
  if(!manifest||!manifest.preview_model)return false;
  const ch=manifest.character||null;
  const version=Number(manifest.rig_quality_version||(ch&&ch.rig_quality_version)||0);
  const deform=ch&&ch.deformation_qa||null;
  return !!(version>=3&&ch&&ch.rig_ready===true&&ch.animation_ready===true&&ch.preview_animation_ready!==false&&deform&&deform.passed===true);
}
function safeAnimationBank(bank){return !!(bank&&bank.model&&bank.quality_passed===true&&Number(bank.rig_quality_version||0)>=2);}
function compatibleAnimationClips(manifest){const ch=manifest&&manifest.character;return new Set(Array.isArray(ch&&ch.animation_clips)?ch.animation_clips:[]);}


function parseTitle(run){
  let text=(run.display_title||"").replace(/^HAYUYA\s*•\s*/i,"").trim();
  const match=text.match(/^HAYUYA_JOB\s+(.+?)\s*::\s*([^:]+?)\s*::\s*(.+)$/i);
  if(match) return {owner:match[1].trim(),jobId:match[2].trim(),title:match[3].trim()};

  const queued=text.match(/^hayuya:\s*queue web model\s+([A-Za-z0-9._-]+)/i);
  if(queued)return {owner:"HAYUYA_WEB",jobId:queued[1],title:queued[1]};

  const rerun=text.match(/^hayuya:\s*rerun\s+([A-Za-z0-9._-]+)\s+on\s+generalized\s+core/i);
  if(rerun)return {owner:"HAYUYA_WEB",jobId:rerun[1],title:rerun[1]};

  return {owner:"HAYUYA",jobId:`run-${run.run_number}`,title:text||"Model job"};
}
function stateOf(run){
  if(run.status==="queued"||run.status==="waiting"||run.status==="pending") return "waiting";
  if(run.status==="in_progress"||run.status==="requested") return "running";
  if(run.status==="completed"&&run.conclusion==="success") return "done";
  if(run.status==="completed") return "failed";
  return "waiting";
}
function parseHubComment(c){
  const body=c.body||"";
  const m=body.match(/(?:🟡|🟢|✅|❌|🧪)?\s*\*\*(WAITING|RUNNING|SOURCE READY|DONE|FAILED)\*\*\s*—\s*\*\*(.+?)\*\*\s*\/\s*`([A-Za-z0-9._-]+)`\s*—\s*([^\n]+)/i);
  if(!m) return null;
  const reasonMatch=body.match(/\n\s*Reason:\s*([^\n]+)/i);
  return {
    state:m[1].toLowerCase()==="source ready"?"ready":m[1].toLowerCase(),
    owner:m[2].trim(),
    jobId:m[3].trim(),
    title:m[4].trim(),
    reason:reasonMatch?reasonMatch[1].trim():"",
    url:c.html_url||`https://github.com/${REPO}/issues/55`,
    runNumber:"hub",
    createdAt:c.updated_at||c.created_at||new Date().toISOString()
  };
}
function age(iso){
  const sec=Math.max(0,(Date.now()-new Date(iso).getTime())/1000);
  if(sec<60)return `${Math.floor(sec)}s ago`;
  if(sec<3600)return `${Math.floor(sec/60)}m ago`;
  if(sec<86400)return `${Math.floor(sec/3600)}h ago`;
  return `${Math.floor(sec/86400)}d ago`;
}
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));}
function modelPathFor(job){
  return `hayuya/models/${job.jobId}/model.glb`;
}
function manifestPathFor(job){
  return `hayuya/models/${job.jobId}/manifest.json`;
}
function requestPathFor(job){
  return `hayuya/jobs/requests/${job.jobId}.json`;
}
function modelUrlFor(job){
  return `${MODEL_ROOT}/${encodeURIComponent(job.jobId)}/model.glb`;
}
function manifestUrlFor(job){
  return `${MODEL_ROOT}/${encodeURIComponent(job.jobId)}/manifest.json`;
}
function requestUrlFor(job){
  return `${RAW_ROOT}/hayuya/jobs/requests/${encodeURIComponent(job.jobId)}.json`;
}
function repoFileUrl(path){
  return `${RAW_ROOT}/${String(path||"").replace(/^\/+/, "")}`;
}
function githubContentsUrl(path){
  const clean=String(path||"").replace(/^\/+/, "");
  const encoded=clean.split("/").map(encodeURIComponent).join("/");
  return `https://api.github.com/repos/${REPO}/contents/${encoded}?ref=${encodeURIComponent(BRANCH)}`;
}
function githubReadHeaders(accept="application/vnd.github+json"){
  const headers={"Accept":accept};
  const token=getPersistentGithubToken();
  if(token)headers["Authorization"]="Bearer "+token;
  return headers;
}
async function fetchRepoBlob(path){
  const res=await fetch(githubContentsUrl(path),{
    headers:githubReadHeaders("application/vnd.github.raw+json"),
    cache:"no-store"
  });
  if(!res.ok)throw new Error(`GitHub file ${res.status}: ${path}`);
  return res.blob();
}
async function fetchRepoJson(path){
  const blob=await fetchRepoBlob(path);
  return JSON.parse(await blob.text());
}
let activeRepoObjectUrls=[];
function rememberRepoObjectUrl(url){
  activeRepoObjectUrls.push(url);
  return url;
}
function clearRepoObjectUrls(){
  activeRepoObjectUrls.forEach(url=>{try{URL.revokeObjectURL(url);}catch(_){}});
  activeRepoObjectUrls=[];
}
async function repoObjectUrl(path){
  return rememberRepoObjectUrl(URL.createObjectURL(await fetchRepoBlob(path)));
}
async function setRepoImage(img,path,onMissing){
  try{
    const url=await repoObjectUrl(path);
    img.onload=()=>{img.hidden=false;if(onMissing)onMissing.hidden=true;};
    img.onerror=()=>{img.hidden=true;if(onMissing){onMissing.hidden=false;onMissing.textContent="Referencia no disponible.";}};
    img.src=url;
  }catch(_){
    img.hidden=true;
    if(onMissing){onMissing.hidden=false;onMissing.textContent="Referencia no disponible.";}
  }
}
function render(){
  const list=document.getElementById("jobs");
  const counts={running:0,waiting:0,ready:0,done:0,failed:0};
  jobs.forEach(j=>{if(Object.prototype.hasOwnProperty.call(counts,j.state))counts[j.state]++;});
  Object.keys(counts).forEach(k=>document.getElementById(k+"Count").textContent=counts[k]);

  const visible=jobs.filter(j=>activeFilter==="all"||j.state===activeFilter);
  list.innerHTML=visible.length?visible.map(j=>`
    <button class="job" type="button" data-jobid="${esc(j.jobId)}">
      <div class="job-top">
        <div style="min-width:0">
          <div class="owner">${esc(j.owner)}</div>
          <div class="title">${esc(j.title)}</div>
          <div class="jobid">${esc(j.jobId)}</div>
        </div>
        <span class="badge ${j.state}">${j.state.toUpperCase()}</span>
      </div>
      ${j.reason?`<div class="job-reason">${esc(j.reason)}</div>`:""}
      <div class="meta">
        <span>${j.runNumber==="hub"?"HAYUYA Hub":"Action #"+j.runNumber}</span>
        <span>${j.state==="done"?"Tap → 3D Preview":j.state==="ready"?"Source verified":age(j.createdAt)}</span>
      </div>
    </button>`).join(""):`<div class="empty">No hay trabajos en esta vista.</div>`;
}
async function fetchJson(url){
  const res=await fetch(url,{
    headers:githubReadHeaders("application/vnd.github+json"),
    cache:"no-store"
  });
  if(!res.ok) throw new Error(`GitHub API ${res.status}`);
  return res.json();
}
async function fetchHubComments(){
  const all=[];
  for(let page=1;page<=10;page++){
    const batch=await fetchJson(`${HUB_API}?per_page=100&page=${page}`);
    all.push(...batch);
    if(batch.length<100) break;
  }
  return all;
}
async function load(){
  const btn=document.getElementById("refresh");
  btn.disabled=true;
  try{
    const [actionResult,hubResult]=await Promise.allSettled([fetchJson(ACTIONS_API),fetchHubComments()]);
    const byId=new Map();

    if(actionResult.status==="fulfilled"){
      (actionResult.value.workflow_runs||[])
        .filter(r=>{
          if(!(r.event==="push"||r.event==="workflow_dispatch"))return false;
          const title=String(r.display_title||"");
          return /HAYUYA_JOB/i.test(title)
            || /hayuya:\s*queue web model\s+[A-Za-z0-9._-]+/i.test(title)
            || /hayuya:\s*rerun\s+[A-Za-z0-9._-]+\s+on\s+generalized\s+core/i.test(title);
        })
        .map(r=>{
          const meta=parseTitle(r);
          return {...meta,state:stateOf(r),url:r.html_url,runNumber:r.run_number,createdAt:r.updated_at||r.created_at};
        })
        .forEach(j=>byId.set(j.jobId,j));
    }

    if(hubResult.status==="fulfilled"){
      (hubResult.value||[]).map(parseHubComment).filter(Boolean).forEach(j=>{
        const old=byId.get(j.jobId);
        if(!old || new Date(j.createdAt)>=new Date(old.createdAt)) byId.set(j.jobId,j);
      });
    }

    if(actionResult.status==="rejected" && hubResult.status==="rejected") throw actionResult.reason;
    const allJobs=[...byId.values()].sort((a,b)=>new Date(b.createdAt)-new Date(a.createdAt));
    // Hide only stale transient cloud-quota failures when an immediate retry of
    // the same titled asset is already waiting/running/done. Real failures stay visible.
    jobs=allJobs.filter(j=>{
      if(j.state!=="failed" || !/zerogpu|quota|try again in/i.test(j.reason||""))return true;
      const jt=new Date(j.createdAt).getTime();
      const recovered=allJobs.find(n=>{
        if(n===j || n.owner!==j.owner || n.title!==j.title)return false;
        if(!["waiting","running","done"].includes(n.state))return false;
        const nt=new Date(n.createdAt).getTime();
        return nt>jt && nt-jt<=10*60*1000;
      });
      return !recovered;
    });
    document.getElementById("updated").textContent="Updated "+new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});
    render();
  }catch(err){
    document.getElementById("jobs").innerHTML=`<div class="empty">No pude leer GitHub ahora mismo: ${esc(err.message)}</div>`;
  }finally{btn.disabled=false}
}

const modal=document.getElementById("viewerModal");
const viewer=document.getElementById("modelViewer");
const qualityViewer=document.getElementById("qualityModelViewer");
const loading=document.getElementById("viewerLoading");
const errorBox=document.getElementById("viewerError");
const download=document.getElementById("viewerDownload");
const characterBox=document.getElementById("viewerCharacter");
const animationSelect=document.getElementById("viewerAnimation");
const playButton=document.getElementById("viewerPlay");
const qaOverlay=document.getElementById("viewerQaOverlay");
const qaCard=document.getElementById("viewerQa");
let animationPlaying=false;

function syncQaOverlay(){
  if(!qaOverlay||!qaCard)return;
  const modelPass=qaCard.classList.contains("pass");
  const modelFail=qaCard.classList.contains("fail");
  const hasCharacter=!!(activeManifest&&activeManifest.character);
  if(modelPass&&hasCharacter&&!activeAnimationSafe){
    qaOverlay.className="viewer-qa-overlay legacy";
    qaOverlay.textContent="MODEL QA PASS · RIG QA BLOCKED";
    return;
  }
  if(modelPass&&hasCharacter&&activeAnimationSafe){
    qaOverlay.className="viewer-qa-overlay pass";
    qaOverlay.textContent="MODEL + RIG QA PASS";
    return;
  }
  const state=modelPass?"pass":modelFail?"fail":qaCard.classList.contains("legacy")?"legacy":"";
  qaOverlay.className="viewer-qa-overlay"+(state?" "+state:"");
  const strong=qaCard.querySelector("strong");
  const text=(strong?strong.textContent:qaCard.textContent||"").trim();
  qaOverlay.textContent="QUALITY GATE · "+(text||"loading…");
}
new MutationObserver(syncQaOverlay).observe(qaCard,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:["class"]});

async function loadPreviewMetadata(job){
  const refImg=document.getElementById("viewerReference");
  const refEmpty=document.getElementById("viewerReferenceEmpty");
  const qa=document.getElementById("viewerQa");
  refImg.hidden=true;refImg.removeAttribute("src");refEmpty.hidden=false;refEmpty.textContent="Buscando referencia…";
  qa.className="qa-card";qa.textContent="Leyendo QA…";characterBox.className="character-card";characterBox.textContent="Leyendo rig…";
  try{
    const request=await fetchJson(requestUrlFor(job));const input=request.geometry_input||"";
    if(input&&!request.source_repo){refImg.onload=()=>{refImg.hidden=false;refEmpty.hidden=true;};refImg.onerror=()=>{refImg.hidden=true;refEmpty.hidden=false;refEmpty.textContent="Referencia no disponible.";};refImg.src=repoFileUrl(input);}
    else refEmpty.textContent=input?"Referencia externa.":"Sin referencia registrada.";
  }catch(_){refEmpty.textContent="Referencia no disponible.";}
  try{
    const manifest=await fetchJson(manifestUrlFor(job));activeManifest=manifest;activeAnimationSafe=safeRigPreview(manifest);
    const cleanUrl=modelUrlFor(job);
    if(activeAnimationSafe){
      const previewUrl=MODEL_ROOT+"/"+encodeURIComponent(job.jobId)+"/"+encodeURIComponent(manifest.preview_model);
      if(viewer.src!==previewUrl){loading.hidden=false;viewer.src=previewUrl;if(qualityViewer)qualityViewer.src=previewUrl;}
      download.href=previewUrl;download.download=job.jobId+"-animated.glb";
    }else{
      if(viewer.src!==cleanUrl){loading.hidden=false;viewer.src=cleanUrl;if(qualityViewer)qualityViewer.src=cleanUrl;}
      download.href=cleanUrl;download.download=job.jobId+".glb";
      animationSelect.innerHTML="<option value=\"\">Static · rig QA required</option>";animationSelect.disabled=true;playButton.disabled=true;playButton.textContent="▶ Play";animationPlaying=false;
    }
    if(refImg.hidden&&manifest.source&&!/^https?:/i.test(manifest.source)){refImg.onload=()=>{refImg.hidden=false;refEmpty.hidden=true;};refImg.onerror=()=>{};refImg.src=repoFileUrl(manifest.source);}
    const gate=manifest.quality_gate,tex=manifest.texture_gate||null;
    if(gate&&gate.passed===true){
      qa.className="qa-card pass";const faces=Number(gate.faces||0).toLocaleString(),comps=Number(gate.components||0).toLocaleString();
      const texLine=tex?"<span>Texture "+esc(tex.max_edge||"?")+"px · detail "+esc(Number(tex.mean_edge_variance||0).toFixed(1))+"</span>":"";
      qa.innerHTML="<strong>MODEL QA PASS</strong><span>"+faces+" faces · "+comps+" components</span><span>Degenerate "+Number(gate.degenerate_ratio||0).toFixed(4)+"</span>"+texLine;
    }else if(gate&&gate.passed===false){qa.className="qa-card fail";qa.innerHTML="<strong>MODEL QA REJECTED</strong><span>"+esc((gate.reasons||[]).join(" · "))+"</span>";}
    else{qa.className="qa-card legacy";qa.innerHTML="<strong>LEGACY MODEL</strong><span>Static preview only until current quality gates pass.</span>";}
    const ch=manifest.character||null;
    if(ch){
      const facial=ch.facial||{},secondary=ch.secondary_motion||{},deform=ch.deformation_qa||{},rigSafe=safeRigPreview(manifest);
      const chips=[["Rig",!!ch.rig_ready],["Animation",!!ch.animation_ready],["Deform QA",deform.passed===true],["Jaw",!!facial.jaw],["Blink",!!(facial.blink_l&&facial.blink_r)],["Hair",!!secondary.hair_ready],["Cloth",!!secondary.cloth_ready]];
      const clips=(ch.animation_clips||[]).map(x=>esc(x)).join(", ");
      const chipHtml=chips.map(pair=>"<span class=\"status-chip "+(pair[1]?"on":"off")+"\">"+esc(pair[0])+"</span>").join("");
      characterBox.className="character-card "+(rigSafe?"pass":"pending");
      characterBox.innerHTML=(rigSafe?"":"<div class=\"character-meta rig-blocked\"><strong>ANIMATION PREVIEW BLOCKED</strong> · clean static model preserved until Rig QA v2 passes.</div>")+"<div class=\"character-status-row\">"+chipHtml+"</div><div class=\"character-meta\"><strong>"+esc(ch.skeleton_type||"hayuya_humanoid_v1")+"</strong></div><div class=\"character-meta\">"+(clips?"QA clips: "+clips:"No QA-approved clips yet.")+"</div>"+(ch.weighted_joint_count?"<div class=\"character-meta\">Weighted joints: "+esc(ch.weighted_joint_count)+"</div>":"")+(deform.action_count?"<div class=\"character-meta\">Animation QA: "+esc(deform.action_count)+" clips sampled</div>":"");
    }else if(manifest.asset){
      const asset=manifest.asset,systems=(asset.animation_systems||[]).join(", ");characterBox.className="character-card "+(asset.requires_profile_postprocess?"pending":"pass");characterBox.innerHTML="<div class=\"character-meta\"><strong>"+esc(asset.profile||manifest.asset_profile||"asset")+"</strong></div><div class=\"character-meta\">Motion systems: "+esc(systems||"none selected")+"</div>";
    }else{characterBox.className="character-card legacy";characterBox.innerHTML="<strong>STATIC / LEGACY</strong><span>No current Rig QA metadata.</span>";}
  }catch(_){activeAnimationSafe=false;qa.className="qa-card legacy";qa.innerHTML="<strong>QA INFO N/A</strong><span>Static preview preserved.</span>";characterBox.className="character-card legacy";characterBox.innerHTML="<strong>RIG INFO N/A</strong><span>Animation stays blocked.</span>";}
}
function openViewer(job){
  if(job.state!=="done") return;
  activeJob=job;
  activeManifest=null;
  activeAnimationSafe=false;
  pendingAnimationClip=null;
  const url=modelUrlFor(job);
  document.getElementById("viewerTitle").textContent=job.title;
  document.getElementById("viewerJobId").textContent=job.jobId;
  loading.hidden=false;
  errorBox.hidden=true;
  viewer.removeAttribute("src");
  animationSelect.innerHTML="<option value=\"\">Static</option>";
  animationSelect.disabled=true;
  playButton.disabled=true;
  playButton.textContent="Play animation";
  animationPlaying=false;
  viewer.src=url;
  if(qualityViewer)qualityViewer.src=url;
  download.href=url;
  download.download=`${job.jobId}.glb`;
  modal.classList.add("open");
  modal.setAttribute("aria-hidden","false");
  document.body.classList.add("modal-open");
  loadPreviewMetadata(job);
}
function closeViewer(){
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden","true");
  document.body.classList.remove("modal-open");
  try{viewer.pause();}catch(_){}
  try{qualityViewer&&qualityViewer.pause();}catch(_){}
  viewer.removeAttribute("src");
  if(qualityViewer)qualityViewer.removeAttribute("src");
  animationSelect.innerHTML="<option value=\"\">Static</option>";
  animationSelect.disabled=true;
  playButton.disabled=true;
  animationPlaying=false;
  activeManifest=null;
  activeAnimationSafe=false;
  pendingAnimationClip=null;
  const refImg=document.getElementById("viewerReference");
  refImg.hidden=true;
  refImg.removeAttribute("src");
  activeJob=null;
}
viewer.addEventListener("load",()=>{
  loading.hidden=true;errorBox.hidden=true;
  const allClips=Array.isArray(viewer.availableAnimations)?viewer.availableAnimations:[],allowed=compatibleAnimationClips(activeManifest);
  const clips=activeAnimationSafe?allClips.filter(name=>allowed.size===0||allowed.has(name)):[];
  animationSelect.innerHTML="<option value=\"\">"+(activeAnimationSafe?"Static":"Static · rig QA required")+"</option>"+clips.map(name=>"<option value=\""+esc(name)+"\">"+esc(name)+"</option>").join("");
  animationSelect.disabled=clips.length===0;playButton.disabled=clips.length===0;
  if(clips.length){
    const requested=pendingAnimationClip&&clips.includes(pendingAnimationClip)?pendingAnimationClip:null;const preferred=requested||clips.find(x=>/zombie.*idle/i.test(x))||clips.find(x=>/idle|breath/i.test(x))||clips[0];pendingAnimationClip=null;animationSelect.value=preferred;viewer.animationName=preferred;
    if(qualityViewer){qualityViewer.animationName=preferred;try{qualityViewer.play({repetitions:Infinity});}catch(_){}}
    try{viewer.play({repetitions:Infinity});animationPlaying=true;playButton.textContent="Pause";}catch(_){animationPlaying=false;playButton.textContent="▶ Play";}
  }else{try{viewer.pause();}catch(_){}try{qualityViewer&&qualityViewer.pause();}catch(_){}animationPlaying=false;playButton.textContent="▶ Play";}
});
viewer.addEventListener("error",()=>{loading.hidden=true;errorBox.hidden=false;});

document.getElementById("jobs").addEventListener("click",e=>{
  const card=e.target.closest(".job[data-jobid]");
  if(!card)return;
  const job=jobs.find(j=>j.jobId===card.dataset.jobid);
  if(job) openViewer(job);
});
document.getElementById("viewerClose").addEventListener("click",closeViewer);
modal.addEventListener("click",e=>{if(e.target===modal)closeViewer();});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&modal.classList.contains("open"))closeViewer();});

animationSelect.addEventListener("change",()=>{
  const name=animationSelect.value;
  if(!name){
    try{viewer.pause();}catch(_){}
    try{qualityViewer&&qualityViewer.pause();}catch(_){}
    animationPlaying=false;playButton.textContent="Play animation";return;
  }
  viewer.animationName=name;
  if(qualityViewer){
    qualityViewer.animationName=name;
    try{qualityViewer.play({repetitions:Infinity});}catch(_){}
  }
  try{viewer.play({repetitions:Infinity});animationPlaying=true;playButton.textContent="Pause animation";}catch(_){}
});
playButton.addEventListener("click",()=>{
  if(!animationSelect.value)return;
  if(animationPlaying){
    try{viewer.pause();}catch(_){}
    try{qualityViewer&&qualityViewer.pause();}catch(_){}
    animationPlaying=false;playButton.textContent="Play animation";
  }else{
    try{viewer.play({repetitions:Infinity});}catch(_){}
    try{qualityViewer&&qualityViewer.play({repetitions:Infinity});}catch(_){}
    animationPlaying=true;playButton.textContent="Pause animation";
  }
});

document.getElementById("viewerReset").addEventListener("click",()=>{
  viewer.cameraOrbit="auto auto auto";
  viewer.cameraTarget="auto auto auto";
  if(typeof viewer.jumpCameraToGoal==="function") viewer.jumpCameraToGoal();
  if(qualityViewer){
    qualityViewer.cameraOrbit="auto auto auto";
    qualityViewer.cameraTarget="auto auto auto";
    if(typeof qualityViewer.jumpCameraToGoal==="function")qualityViewer.jumpCameraToGoal();
  }
});
document.getElementById("viewerRotate").addEventListener("click",e=>{
  if(viewer.hasAttribute("auto-rotate")){
    viewer.removeAttribute("auto-rotate");
    e.currentTarget.textContent="Start rotate";
  }else{
    viewer.setAttribute("auto-rotate","");
    e.currentTarget.textContent="Auto rotate";
  }
});
document.getElementById("viewerFullscreen").addEventListener("click",async()=>{
  const stage=document.getElementById("viewerStage");
  try{
    if(!document.fullscreenElement) await stage.requestFullscreen();
    else await document.exitFullscreen();
  }catch(_){}
});
document.getElementById("viewerPhoto").addEventListener("click",async()=>{
  if(!activeJob)return;
  try{
    const data=viewer.toDataURL("image/png");
    const a=document.createElement("a");
    a.href=data;
    a.download=`${activeJob.jobId}-preview.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }catch(err){
    errorBox.hidden=false;
    errorBox.textContent="No pude guardar la foto en este navegador. Usa el screenshot del teléfono.";
  }
});


const editorModal=document.getElementById("editorModal");
const editorTabs=document.getElementById("editorTabs");
const editorViewer=document.getElementById("editorModelViewer");
const editorPreviewSelect=document.getElementById("editorPreviewAnimation");
const editorPreviewPlay=document.getElementById("editorPreviewPlay");
const editorPreviewReset=document.getElementById("editorPreviewReset");
const editorPreviewStatus=document.getElementById("editorPreviewStatus");
const editorQuickApply=document.getElementById("editorQuickApply");
const editorQuickTitle=document.getElementById("editorQuickTitle");
const editorQuickMeta=document.getElementById("editorQuickMeta");
const editorQuickState=document.getElementById("editorQuickState");
const editorPreviewMinimize=document.getElementById("editorPreviewMinimize");
const editorLivePreview=document.getElementById("editorLivePreview");
const editorQuickAudio=document.getElementById("editorQuickAudio");
const editorQuickAudioPlayer=document.getElementById("editorQuickAudioPlayer");
const editorQuickAudioPrev=document.getElementById("editorQuickAudioPrev");
const editorQuickAudioNext=document.getElementById("editorQuickAudioNext");
const audioPreview=document.getElementById("audioPreview");
const audioPreviewLabel=document.getElementById("audioPreviewLabel");
const audioPrev=document.getElementById("audioPrev");
const audioNext=document.getElementById("audioNext");
const editorSearch=document.getElementById("editorSearch");
const editorOnlyReady=document.getElementById("editorOnlyReady");
const editorMobileSection=document.getElementById("editorMobileSection");
const editorShell=editorModal.querySelector(".editor-shell");
const libraryIndex=new Map();
let libraryCache=null;
let editorRecipe=null;
let activeAudioFiles=[];
let activeAudioIndex=0;
let activeAudioPoolLabel="";
let editorPreviewPlaying=false;
let editorPendingAnimationClip=null;
let editorPendingAutoFirst=false;
let editorQuickSection="asset";
let editorQuickAudioFiles=[];
let editorQuickAudioIndex=0;
let editorQuickAudioLabel="";
let editorQuickAudioFailures=0;
let fxPreviewFrame=0;
let fxPreviewStarted=0;

function setEditorPreviewStatus(text){
  if(editorPreviewStatus)editorPreviewStatus.textContent=text||"Ready.";
}
function editorModelUrl(){
  if(!activeJob)return "";
  if(safeRigPreview(activeManifest))return MODEL_ROOT+"/"+encodeURIComponent(activeJob.jobId)+"/"+encodeURIComponent(activeManifest.preview_model);
  return modelUrlFor(activeJob);
}
function syncEditorPreviewFromViewer(){
  const url=editorModelUrl();
  if(!url||!editorViewer)return;
  editorPendingAnimationClip=animationSelect&&animationSelect.value?animationSelect.value:null;
  editorPendingAutoFirst=!editorPendingAnimationClip;
  if(editorViewer.src!==url){
    setEditorPreviewStatus("Loading current model…");
    editorViewer.src=url;
  }else if(editorPendingAnimationClip){
    const clips=Array.isArray(editorViewer.availableAnimations)?editorViewer.availableAnimations:[];
    if(clips.includes(editorPendingAnimationClip)){
      editorViewer.animationName=editorPendingAnimationClip;
      try{editorViewer.play({repetitions:Infinity});editorPreviewPlaying=true;editorPreviewPlay.textContent="Pause";}catch(_){}
    }
  }
}

function playEditorAnimation(item){
  if(!item||!item.clip)return false;
  if(!safeRigPreview(activeManifest)){setEditorPreviewStatus("Animation blocked · this model has not passed Rig QA v2. Static model preserved.");return false;}
  const clip=item.clip,allowed=compatibleAnimationClips(activeManifest),clips=Array.isArray(editorViewer.availableAnimations)?editorViewer.availableAnimations:[];
  if(clips.includes(clip)&&(allowed.size===0||allowed.has(clip))){editorViewer.animationName=clip;try{editorViewer.play({repetitions:Infinity});editorPreviewPlaying=true;editorPreviewPlay.textContent="Pause";}catch(_){}setEditorPreviewStatus("Live preview · "+(item.label||clip));return true;}
  const bank=animationBankFor(item);
  if(bank&&Array.isArray(bank.clips)&&bank.clips.includes(clip)&&activeJob){editorPendingAnimationClip=clip;editorPendingAutoFirst=false;editorViewer.src=MODEL_ROOT+"/"+encodeURIComponent(activeJob.jobId)+"/"+encodeURIComponent(bank.model);setEditorPreviewStatus("Loading verified real-model motion · "+(item.label||clip)+"…");return true;}
  setEditorPreviewStatus("Motion is not QA-approved for this model. Static model preserved.");return false;
}
function quickLocalAvailability(item){
  const a=String(item&&item.availability||"local");
  return ["local","local_library"].includes(a);
}
function zombieMotionFamily(item,hit){
  const clip=String(item&&item.clip||"").toLowerCase(),category=String(hit&&hit.categoryLabel||"").toLowerCase();
  if(/zombie_(idle|walk|scratch)/.test(clip))return "Zombie · Recommended";
  if(/crouch|crawl/.test(clip)||/crawler/.test(category))return "Crawlers";
  if(/death|die|collapse/.test(clip)||/death/.test(category))return "Deaths";
  if(/hit|knockback|pain/.test(clip)||/hit/.test(category))return "Hit Reactions";
  if(/attack|scratch|punch|melee|hook/.test(clip)||/attack/.test(category))return "Attacks";
  if(/sprint|jog|run/.test(clip)||/run|chase/.test(category))return "Chase";
  if(/walk/.test(clip)||/walking/.test(category))return "Walk / Shamble";
  if(/idle/.test(clip))return "Idles";
  return "Generic / Utility";
}
function friendlyMotionLabel(item,hit){
  const clip=String(item&&item.clip||"");
  const direct={
    "Zombie_Idle_Loop":"Zombie Idle",
    "Zombie_Walk_Fwd_Loop":"Zombie Shamble Forward",
    "Zombie_Scratch":"Zombie Scratch Attack",
    "Crouch_Fwd_Loop":"Crawler Forward",
    "Crouch_Idle_Loop":"Crawler Idle",
    "Death01":"Zombie Death / Collapse",
    "Hit_Chest":"Hit Reaction · Chest",
    "Hit_Head":"Hit Reaction · Head",
    "Hit_Knockback":"Hit Reaction · Knockback",
    "Hit_Knockback_RM":"Hit Reaction · Knockback (Root Motion)",
    "Sprint_Loop":"Chase · Sprint",
    "Jog_Fwd_Loop":"Chase · Jog Forward",
    "Walk_Loop":"Shamble / Walk"
  };
  if(direct[clip])return direct[clip];
  const base=String(item&&item.label||clip||item&&item.id||"Motion").replace(/\s*·\s*Loop$/i,"").replace(/\bFwd\b/gi,"Forward").replace(/([a-z])([A-Z])/g,"$1 $2");
  return base+(clip.toLowerCase().includes("loop")?" · Loop":"");
}
function zombieFamilyOrder(name){
  const order=["Zombie · Recommended","Crawlers","Walk / Shamble","Chase","Attacks","Hit Reactions","Deaths","Idles","Generic / Utility"];
  const i=order.indexOf(name);return i<0?99:i;
}
function quickEntriesFor(section){
  const rows=[];
  if(section==="asset"){
    rows.push({key:"profile:auto",kind:"profile",item:{id:"auto",label:"Auto Detect",profile:"auto"}});
    const profiles=(libraryCache&&libraryCache.assetProfiles&&libraryCache.assetProfiles.profiles)||[];
    profiles.forEach(p=>rows.push({key:"profile:"+p.id,kind:"profile",item:{...p,profile:p.id}}));
    return rows;
  }
  if(section==="zombie"){
    for(const [key,hit] of libraryIndex){
      if(hit.kind!=="animation"||!hit.item||!hit.item.clip)continue;
      if(hit.item.availability!=="local")continue;
      rows.push({key,kind:"animation",item:hit.item,hit,family:zombieMotionFamily(hit.item,hit)});
    }
  }else if(section==="weapon"){
    for(const [key,hit] of libraryIndex){
      if(hit.kind!=="weapon"||!hit.item||!quickLocalAvailability(hit.item))continue;
      rows.push({key,kind:"weapon",item:hit.item,hit});
    }
  }else if(section==="audio"){
    for(const [key,hit] of libraryIndex){
      if(hit.kind!=="audio"||!hit.item)continue;
      rows.push({key,kind:"audio",item:hit.item,hit});
    }
  }else if(section==="motion"){
    for(const [key,hit] of libraryIndex){
      if(hit.kind!=="motion"||!hit.item||!quickLocalAvailability(hit.item))continue;
      rows.push({key,kind:"motion",item:hit.item,hit});
    }
  }else if(section==="environment"){
    for(const [key,hit] of libraryIndex){
      if(hit.kind!=="motion"||!hit.item||!quickLocalAvailability(hit.item))continue;
      const profiles=hit.item.profiles||[];
      if(profiles.some(p=>/foliage|environment|prop|vehicle/.test(String(p)))) rows.push({key,kind:"motion",item:hit.item,hit});
    }
  }else if(section==="addons"){
    for(const [key,hit] of libraryIndex){
      if(hit.kind!=="addon"||!hit.item)continue;
      rows.push({key,kind:"addon",item:hit.item,hit});
    }
  }else if(section==="sources"){
    const sourceItems=[
      {id:"quaternius_uam1_source",label:"Universal Animation Library 1 · ZIP",archive:"hayuya/source_archives/quaternius_uam1_source.zip",meta:"CC0 · 14.5 MB · installed"},
      {id:"quaternius_uam2_source",label:"Universal Animation Library 2 · ZIP",archive:"hayuya/source_archives/quaternius_uam2_source.zip",meta:"CC0 · 10.3 MB · installed"},
      {id:"quaternius_animated_characters",label:"Animated Characters Pack · ZIP",archive:"hayuya/source_archives/quaternius_animated_characters.zip",meta:"CC0 · 48.4 MB · installed"},
      {id:"quaternius_animated_monsters",label:"Animated Monsters Pack · ZIP",archive:"hayuya/source_archives/quaternius_animated_monsters.zip",meta:"CC0 · 1.4 MB · installed"},
      {id:"quaternius_animated_guns_source",label:"Animated Guns Pack · ZIP",archive:"hayuya/source_archives/quaternius_animated_guns_source.zip",meta:"CC0 · installed"},
      {id:"oga_revolver_game_asset",label:"Revolver Game Asset · ZIP",archive:"hayuya/source_archives/oga_revolver_game_asset.zip",meta:"CC0 · installed"},
      {id:"oga_flat_guns_east",label:"Flat Guns East · ZIP",archive:"hayuya/source_archives/oga_flat_guns_east.zip",meta:"CC0 · installed"},
      {id:"oga_flat_guns_west",label:"Flat Guns West · ZIP",archive:"hayuya/source_archives/oga_flat_guns_west.zip",meta:"CC0 · installed"},
      {id:"quaternius_animated_zombie",label:"Animated Zombie Pack · ZIP",archive:"hayuya/source_archives/quaternius_animated_zombie/quaternius_animated_zombie.zip",meta:"CC0 · installed"},
      {id:"quaternius_zombie_apocalypse",label:"Zombie Apocalypse Kit · ZIP",archive:"hayuya/source_archives/quaternius_zombie_apocalypse/quaternius_zombie_apocalypse.zip",meta:"CC0 · 294 files · installed"}
    ];
    sourceItems.forEach(x=>rows.push({key:"source:"+x.id,kind:"source",item:x}));
  }
  rows.sort((a,b)=>{
    if(section==="zombie"){const f=zombieFamilyOrder(a.family)-zombieFamilyOrder(b.family);if(f)return f;return friendlyMotionLabel(a.item,a.hit).localeCompare(friendlyMotionLabel(b.item,b.hit));}
    return String(a.item.label||a.item.id).localeCompare(String(b.item.label||b.item.id));
  });
  return rows;
}
function currentQuickEntry(){
  const value=editorPreviewSelect.value||"";
  if(!value)return null;
  if(value.startsWith("profile:")){
    const id=value.slice(8);
    return quickEntriesFor("asset").find(x=>x.item.profile===id)||null;
  }
  if(value.startsWith("source:")){
    return quickEntriesFor("sources").find(x=>x.key===value)||null;
  }
  const hit=libraryIndex.get(value);
  return hit?{key:value,kind:hit.kind,item:hit.item,hit}:null;
}
function updateQuickCopy(){
  const labels={
    asset:["Model Setup","Choose the real model type. Auto stays Auto until HAYUYA classifies the asset."],
    zombie:["Character / Zombie Motion","Only installed local clips appear here. Preview uses this model's own rig/animation bank."],
    weapon:["Weapon Motion","Only local weapon assets/templates appear here."],
    audio:["Audio Studio","Choose a local sound pool, preview it, then Apply it to the build recipe."],
    motion:["Motion / FX","Procedural wind, transform and ambient motion for the selected model profile."],
    environment:["Environment / Props","Foliage, doors, wheels, vehicles and ambient prop motion."],
    addons:["Character Add-ons","Face, blink, jaw, cloth/hair motion and event bindings."],
    sources:["Installed Sources","Only source archives that actually exist in HAYUYA storage are shown."],
    package:["Build / Export","Review the recipe and build the game-ready package."]
  };
  const pair=labels[editorQuickSection]||labels.asset;
  editorQuickTitle.textContent=pair[0];
  editorQuickMeta.textContent=pair[1];
  editorQuickState.textContent=editorQuickSection==="sources"?"LOCAL ARCHIVES":"LOCAL-FIRST";
}
function populateQuickSelector(section){
  editorQuickSection=section||"asset";updateQuickCopy();
  const entries=quickEntriesFor(editorQuickSection),previous=editorPreviewSelect.value;
  let options="<option value=\"\">"+(editorQuickSection==="package"?"Build controls below…":"Choose available item…")+"</option>";
  if(editorQuickSection==="zombie"){
    const families=new Map();
    for(const entry of entries){const family=entry.family||"Generic / Utility";if(!families.has(family))families.set(family,[]);families.get(family).push(entry);}
    for(const [family,items] of families){options+="<optgroup label=\""+esc(family)+"\">"+items.map(x=>"<option value=\""+esc(x.key)+"\">"+esc(friendlyMotionLabel(x.item,x.hit))+"</option>").join("")+"</optgroup>";}
  }else options+=entries.map(x=>"<option value=\""+esc(x.key)+"\">"+esc(x.item.label||x.item.id)+"</option>").join("");
  editorPreviewSelect.innerHTML=options;
  if(entries.some(x=>x.key===previous))editorPreviewSelect.value=previous;else if(entries.length)editorPreviewSelect.value=entries[0].key;
  editorPreviewSelect.disabled=editorQuickSection==="package"||entries.length===0;
  updateQuickSelectionUi();
}
function updateQuickSelectionUi(){
  const entry=currentQuickEntry();
  const section=editorQuickSection;
  editorQuickAudio.hidden=section!=="audio";
  const sourceDownload=entry&&entry.kind==="source"&&entry.item&&entry.item.archive;
  editorQuickApply.disabled=!entry||(entry.kind==="source"&&!sourceDownload)||section==="package";
  editorPreviewPlay.disabled=!entry||["profile","source","addon"].includes(entry.kind)||section==="package";
  editorPreviewPlay.textContent=section==="audio"?"▶ Play sound":section==="motion"||section==="environment"?"▶ Preview FX":"▶ Preview";
  editorQuickApply.textContent=sourceDownload?"Download ZIP":entry&&entry.kind==="profile"?"Use type":entry&&selectedHasSafe(entry.kind,entry.item.id)?"Added ✓":"Apply";
  if(!entry){
    setEditorPreviewStatus(section==="package"?"Build controls ready.":"Choose an item.");
    return;
  }
  const displayLabel=entry.kind==="animation"?friendlyMotionLabel(entry.item,entry.hit):(entry.item.label||entry.item.id);
  const meta=[
    entry.kind==="animation"?(entry.family||"Motion"):"",
    entry.item.source||"",
    entry.item.clip||"",
    entry.hit&&entry.hit.categoryLabel||"",
    entry.item.system||"",
    entry.item.meta||"",
    entry.item.license||""
  ].filter(Boolean).join(" · ");
  editorQuickMeta.textContent=meta||"Ready.";
}
function selectedHasSafe(kind,id){
  if(!editorRecipe||!["animation","mocap","weapon","motion","audio","addon"].includes(kind))return false;
  return selectedHas(kind,id);
}
function quickPayload(entry){
  const item=entry.item;
  const hit=entry.hit||{};
  return {
    kind:entry.kind,id:item.id,label:item.label,category:hit.category||"",category_label:hit.categoryLabel||"",
    source:item.source||item.performer||"",clip:item.clip||null,files:item.files||null,directory:item.directory||null,
    availability:item.availability||"local",family:item.family||null,families:item.families||null,actions:item.actions||null,
    profiles:item.profiles||null,system:item.system||null,params:item.params||null,requires_components:item.requires_components||null,
    family_compatible:!!item.family_compatible,compatibility_passed:!!item.compatibility_passed,added_at:new Date().toISOString()
  };
}
function playQuickAudio(item){
  editorQuickAudioFiles=Array.isArray(item&&item.files)?item.files.filter(Boolean):[];editorQuickAudioIndex=0;editorQuickAudioLabel=item&&item.label||"Audio";editorQuickAudioFailures=0;playQuickAudioIndex();
}
function humanAudioFile(file){return String(file||"").split("/").pop().replace(/\.[^.]+$/,"").replace(/[_-]+/g," ").replace(/\s+/g," ").trim();}
function playQuickAudioIndex(){
  const total=editorQuickAudioFiles.length;editorQuickAudioPrev.disabled=total<2;editorQuickAudioNext.disabled=total<2;
  if(!total){editorQuickAudioPlayer.pause();editorQuickAudioPlayer.removeAttribute("src");setEditorPreviewStatus(editorQuickAudioLabel+" · no local preview file.");return;}
  editorQuickAudioIndex=(editorQuickAudioIndex+total)%total;const file=editorQuickAudioFiles[editorQuickAudioIndex];
  editorQuickAudioPlayer.pause();editorQuickAudioPlayer.src=repoFileUrl(file);editorQuickAudioPlayer.load();
  setEditorPreviewStatus("Audio · "+editorQuickAudioLabel+" · Sample "+(editorQuickAudioIndex+1)+" of "+total);
  const p=editorQuickAudioPlayer.play();if(p&&typeof p.catch==="function")p.catch(err=>{if(err&&err.name==="NotAllowedError")setEditorPreviewStatus("Audio ready · tap Play in the audio control if browser autoplay is blocked.");});
}
function handleQuickAudioError(){
  const total=editorQuickAudioFiles.length;if(!total)return;editorQuickAudioFailures+=1;
  if(editorQuickAudioFailures<total){editorQuickAudioIndex=(editorQuickAudioIndex+1)%total;setEditorPreviewStatus("Audio file unavailable · trying next sound…");playQuickAudioIndex();}
  else{setEditorPreviewStatus("Audio preview unavailable for this pool in this browser.");editorQuickAudioFailures=0;}
}
editorQuickAudioPlayer.addEventListener("loadeddata",()=>{editorQuickAudioFailures=0;});
editorQuickAudioPlayer.addEventListener("error",handleQuickAudioError);

function stopFxPreview(){
  if(fxPreviewFrame){cancelAnimationFrame(fxPreviewFrame);fxPreviewFrame=0;}
  // Do not write orientation during model-viewer's scene teardown/update cycle.
  // model-viewer 4.x can briefly have no active scene after toggling auto-rotate,
  // and a same-tick orientation write can throw inside onUpdateScene.
  editorViewer.removeAttribute("auto-rotate");
  fxPreviewStarted=0;
}
function runFxPreview(item){
  stopFxPreview();const id=String(item&&item.id||""),system=String(item&&item.system||""),params=item&&item.params||{};
  if(/spin|rotate/.test(id)){editorViewer.setAttribute("auto-rotate","");setEditorPreviewStatus("FX preview · "+item.label+" · live rotation");return;}
  const intensity=Math.max(0.01,Number(params.intensity||params.branch||params.amplitude||0.12)),speed=Math.max(0.2,Number(params.speed||0.7));
  const hinge=/hinge/.test(id),wind=system==="vertex_wind"||/breeze|wind|sway/.test(id),floating=/float|suspension/.test(id);
  if(!(hinge||wind||floating)){setEditorPreviewStatus("FX ready · "+item.label+" · runtime parameters attached.");return;}
  fxPreviewStarted=performance.now();
  const tick=now=>{const t=(now-fxPreviewStarted)/1000;let x=0,y=0,z=0;if(hinge)y=Math.sin(t*speed)*Math.min(35,Number(params.degrees||25));else if(wind)z=Math.sin(t*speed*2.2)*Math.min(12,intensity*24);else if(floating)x=Math.sin(t*speed*2)*Math.min(5,intensity*45);editorViewer.orientation=x.toFixed(2)+"deg "+y.toFixed(2)+"deg "+z.toFixed(2)+"deg";fxPreviewFrame=requestAnimationFrame(tick);};
  fxPreviewFrame=requestAnimationFrame(tick);setEditorPreviewStatus("FX preview · "+item.label+" · simulated on this model");
}
function previewQuickSelection(){
  const entry=currentQuickEntry();
  if(!entry)return;
  if(entry.kind==="animation"){
    playEditorAnimation(entry.item);
  }else if(entry.kind==="audio"){
    playQuickAudio(entry.item);
  }else if(entry.kind==="motion"){
    runFxPreview(entry.item);
  }else if(entry.kind==="weapon"){
    setEditorPreviewStatus("Weapon motion selected · "+entry.item.label+" · preview stays on the real asset.");
  }
}
function applyQuickSelection(){
  const entry=currentQuickEntry();
  if(!entry||!editorRecipe)return;
  if(entry.kind==="source"){
    const archive=entry.item&&entry.item.archive;
    if(!archive)return;
    const a=document.createElement("a");
    a.href=repoFileUrl(archive);
    a.download=archive.split("/").pop()||"hayuya-source.zip";
    a.target="_blank";
    a.rel="noreferrer";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setEditorPreviewStatus("ZIP · "+entry.item.label);
    return;
  }
  if(entry.kind==="profile"){
    editorRecipe.asset_profile=entry.item.profile||"auto";
    if(editorRecipe.asset_profile!=="weapon.firearm")editorRecipe.weapon_family="";
    persistRecipe();
    renderRecipeSummary();
    setEditorPreviewStatus("Model type · "+entry.item.label);
    return;
  }
  if(!["animation","weapon","motion","audio","addon"].includes(entry.kind))return;
  if(selectedHas(entry.kind,entry.item.id)){
    removeSelection(entry.kind,entry.item.id);
    setEditorPreviewStatus("Removed · "+entry.item.label);
  }else{
    upsertSelection(entry.kind,quickPayload(entry));
    setEditorPreviewStatus("Applied · "+entry.item.label);
    if(entry.kind==="animation")playEditorAnimation(entry.item);
    if(entry.kind==="audio")playQuickAudio(entry.item);
  }
  updateQuickSelectionUi();
}
editorViewer.addEventListener("load",()=>{
  const allClips=Array.isArray(editorViewer.availableAnimations)?editorViewer.availableAnimations:[],allowed=compatibleAnimationClips(activeManifest);
  const clips=safeRigPreview(activeManifest)?allClips.filter(x=>allowed.size===0||allowed.has(x)):[];
  if(editorPendingAnimationClip&&clips.includes(editorPendingAnimationClip)){const requested=editorPendingAnimationClip;editorPendingAnimationClip=null;editorViewer.animationName=requested;try{editorViewer.play({repetitions:Infinity});editorPreviewPlaying=true;editorPreviewPlay.textContent="Pause";}catch(_){}setEditorPreviewStatus("Live preview · "+requested);}
  else if(clips.length)setEditorPreviewStatus("Verified real model · "+clips.length+" QA-approved motion(s).");
  else{try{editorViewer.pause();}catch(_){}editorPreviewPlaying=false;editorPreviewPlay.textContent="▶ Preview";setEditorPreviewStatus("Clean static model · motion stays blocked until Rig QA v2 passes.");}
});
editorViewer.addEventListener("error",()=>setEditorPreviewStatus("Preview file could not be loaded."));
editorPreviewSelect.addEventListener("change",updateQuickSelectionUi);
editorPreviewPlay.addEventListener("click",()=>{
  if(editorPreviewPlaying&&editorQuickSection==="zombie"){
    try{editorViewer.pause();}catch(_){}
    editorPreviewPlaying=false;
    editorPreviewPlay.textContent="▶ Preview";
    return;
  }
  previewQuickSelection();
});
editorQuickApply.addEventListener("click",applyQuickSelection);
editorPreviewReset.addEventListener("click",()=>{
  stopFxPreview();
  editorViewer.removeAttribute("auto-rotate");
  editorViewer.cameraOrbit="auto auto auto";
  editorViewer.cameraTarget="auto auto auto";
  if(typeof editorViewer.jumpCameraToGoal==="function")editorViewer.jumpCameraToGoal();
});
editorPreviewMinimize.addEventListener("click",()=>{
  const minimized=editorLivePreview.classList.toggle("minimized");
  editorPreviewMinimize.textContent=minimized?"□":"—";
  editorPreviewMinimize.setAttribute("aria-label",minimized?"Restore model preview":"Minimize model preview");
});
editorQuickAudioPrev.addEventListener("click",()=>{editorQuickAudioIndex--;playQuickAudioIndex();});
editorQuickAudioNext.addEventListener("click",()=>{editorQuickAudioIndex++;playQuickAudioIndex();});

function recipeKey(jobId){return "hayuya_recipe_"+jobId;}
function inferredAssetProfile(){
  if(activeManifest&&activeManifest.asset_profile&&activeManifest.asset_profile!=="auto")return activeManifest.asset_profile;
  if(activeManifest&&activeManifest.asset&&activeManifest.asset.profile&&activeManifest.asset.profile!=="auto")return activeManifest.asset.profile;
  if(activeManifest&&activeManifest.character)return "character.humanoid";
  return "auto";
}
function inferredWeaponFamily(){
  if(!activeManifest)return "";
  const value=activeManifest.weapon_family||(activeManifest.asset&&activeManifest.asset.weapon_family)||"";
  return value==="auto"?"":value;
}
function normalizeRecipe(recipe){
  recipe.schema=2;
  recipe.asset_profile=recipe.asset_profile||inferredAssetProfile();
  recipe.motion_profile=recipe.motion_profile||"hayuya_auto";
  recipe.weapon_family=recipe.weapon_family||inferredWeaponFamily()||"";
  recipe.selected=recipe.selected||{};
  for(const key of ["animations","real_mocap","weapon_animations","procedural_motion","audio","addons"]){
    if(!Array.isArray(recipe.selected[key]))recipe.selected[key]=[];
  }
  return recipe;
}
function emptyRecipe(job){
  return normalizeRecipe({
    schema:2,
    job_id:job.jobId,
    title:job.title,
    owner:job.owner,
    model_path:"hayuya/models/"+job.jobId+"/model.glb",
    asset_profile:inferredAssetProfile(),
    motion_profile:"hayuya_auto",
    weapon_family:inferredWeaponFamily(),
    skeleton_type:"hayuya_humanoid_v1",
    selected:{
      animations:[],
      real_mocap:[],
      weapon_animations:[],
      procedural_motion:[],
      audio:[],
      addons:[]
    },
    package:{
      include_source_reference:true,
      include_manifest:true,
      include_licenses:true,
      output_format:"zip"
    },
    updated_at:new Date().toISOString()
  });
}
function loadRecipe(job){
  try{
    const saved=localStorage.getItem(recipeKey(job.jobId));
    if(saved){
      const parsed=JSON.parse(saved);
      if(parsed && parsed.job_id===job.jobId)return normalizeRecipe(parsed);
    }
  }catch(_){}
  return emptyRecipe(job);
}
function persistRecipe(){
  if(!editorRecipe)return;
  editorRecipe.updated_at=new Date().toISOString();
  localStorage.setItem(recipeKey(editorRecipe.job_id),JSON.stringify(editorRecipe));
}
function selectedBucket(kind){
  if(kind==="animation")return editorRecipe.selected.animations;
  if(kind==="mocap")return editorRecipe.selected.real_mocap;
  if(kind==="weapon")return editorRecipe.selected.weapon_animations;
  if(kind==="motion")return editorRecipe.selected.procedural_motion;
  if(kind==="audio")return editorRecipe.selected.audio;
  return editorRecipe.selected.addons;
}
function selectedHas(kind,id){
  const bucket=selectedBucket(kind);
  return bucket.some(x=>x.id===id);
}
function upsertSelection(kind,payload){
  const bucket=selectedBucket(kind);
  const i=bucket.findIndex(x=>x.id===payload.id);
  if(i>=0)bucket[i]=payload;
  else bucket.push(payload);
  persistRecipe();
  renderRecipeSummary();
  refreshLibrarySelectedStates();
}
function removeSelection(kind,id){
  const bucket=selectedBucket(kind);
  const i=bucket.findIndex(x=>x.id===id);
  if(i>=0)bucket.splice(i,1);
  persistRecipe();
  renderRecipeSummary();
  refreshLibrarySelectedStates();
}
function refreshLibrarySelectedStates(){
  document.querySelectorAll("[data-library-kind][data-library-id]").forEach(btn=>{
    const on=selectedHas(btn.dataset.libraryKind,btn.dataset.libraryId);
    btn.classList.toggle("selected",on);
    btn.setAttribute("aria-pressed",String(on));
    btn.textContent=on?"Added ✓":(btn.dataset.defaultLabel||"Add");
  });
}
async function fetchJsonOptional(url,fallback){
  try{return await fetchJson(url);}catch(_){return fallback;}
}
async function loadLibraries(){
  if(libraryCache)return libraryCache;
  const [animations,audio,addons,assetProfiles,weapons,motion,weaponInventory,freeWeaponInventory,zombiePreviewInventory,weaponSpec,autoMotion,researchSpec]=await Promise.all([
    fetchJson(repoFileUrl("hayuya/library/zombie_animations.json")),
    fetchJson(repoFileUrl("hayuya/library/zombie_audio.json")),
    fetchJson(repoFileUrl("hayuya/library/character_addons.json")),
    fetchJson(repoFileUrl("hayuya/standards/hayuya_asset_profiles_v1.json")),
    fetchJson(repoFileUrl("hayuya/library/weapon_animations.json")),
    fetchJson(repoFileUrl("hayuya/library/procedural_motion.json")),
    fetchJsonOptional(repoFileUrl("hayuya/weapon_library/quaternius-animated-guns/inventory.json"),{assets:[]}),
    fetchJsonOptional(repoFileUrl("hayuya/weapon_library/free-source-previews/inventory.json"),{assets:[]}),
    fetchJsonOptional(repoFileUrl("hayuya/animation_library/zombie-preview-models/inventory.json"),{assets:[]}),
    fetchJson(repoFileUrl("hayuya/standards/hayuya_weapon_animation_v1.json")),
    fetchJson(repoFileUrl("hayuya/standards/hayuya_auto_motion_v1.json")),
    fetchJson(repoFileUrl("hayuya/standards/hayuya_research_sources_v1.json"))
  ]);
  libraryCache={animations,audio,addons,assetProfiles,weapons,motion,weaponInventory,freeWeaponInventory,zombiePreviewInventory,weaponSpec,autoMotion,researchSpec};
  return libraryCache;
}
function animationBankFor(item){
  if(!activeManifest||!item||!safeRigPreview(activeManifest))return null;
  const banks=activeManifest.animation_banks||{},bank=banks[item.source]||null;
  return safeAnimationBank(bank)?bank:null;
}
function playOrSwitchAnimation(item){
  if(!item||!item.clip)return false;
  const clips=Array.isArray(viewer.availableAnimations)?viewer.availableAnimations:[];
  if(clips.includes(item.clip)){
    animationSelect.value=item.clip;
    viewer.animationName=item.clip;
    try{viewer.play({repetitions:Infinity});animationPlaying=true;playButton.textContent="Pause animation";}catch(_){}
    return true;
  }
  const bank=animationBankFor(item);
  if(bank&&bank.model&&activeJob){
    pendingAnimationClip=item.clip;
    const url=`${MODEL_ROOT}/${encodeURIComponent(activeJob.jobId)}/${encodeURIComponent(bank.model)}`;
    loading.hidden=false;
    viewer.src=url;
    download.href=url;
    download.download=`${activeJob.jobId}-${item.source||"animation-bank"}.glb`;
    return true;
  }
  return false;
}
function availabilityBadge(item){
  const a=item.availability||"local";
  if(a==="local")return '<span class="lib-badge local">LOCAL / ONE TAP</span>';
  if(a==="local_library")return '<span class="lib-badge local">LOCAL LIBRARY</span>';
  if(a==="local_archive")return '<span class="lib-badge local">LOCAL SOURCE</span>';
  if(a==="local_mapping_pending")return '<span class="lib-badge review">LOCAL / RETARGET</span>';
  if(a==="external_download_required")return '<span class="lib-badge external">FREE / EXTERNAL</span>';
  if(a==="external_license_review")return '<span class="lib-badge review">LICENSE REVIEW</span>';
  if(a==="paid_external")return '<span class="lib-badge paid">PAID / EXTERNAL</span>';
  return '<span class="lib-badge">'+esc(a.toUpperCase())+'</span>';
}
function registerLibraryItem(kind,item,extra={}){
  const key=kind+":"+item.id;
  libraryIndex.set(key,{kind,item,...extra});
  return key;
}
function searchableText(...values){
  return values.flat(Infinity).filter(Boolean).join(" ").toLowerCase();
}
function prepareEditorAccordions(){
  const mobile=window.matchMedia("(max-width:680px)").matches;
  document.querySelectorAll(".editor-panel").forEach(panel=>{
    const sections=[...panel.querySelectorAll(".library-section")];
    sections.forEach((section,index)=>{
      section.classList.add("editor-accordion");
      const heading=section.querySelector(":scope > h3");
      if(heading){
        heading.setAttribute("role","button");
        heading.setAttribute("tabindex","0");
        heading.setAttribute("aria-expanded",String(!section.classList.contains("collapsed")));
      }
      if(!mobile){
        section.classList.remove("collapsed");
      }else if(!section.dataset.accordionInit){
        section.classList.toggle("collapsed",index!==0);
        section.dataset.accordionInit="1";
      }
      if(heading)heading.setAttribute("aria-expanded",String(!section.classList.contains("collapsed")));
    });
  });
}
function toggleEditorAccordion(section){
  if(!section)return;
  const mobile=window.matchMedia("(max-width:680px)").matches;
  const opening=section.classList.contains("collapsed");
  if(mobile&&opening){
    const panel=section.closest(".editor-panel");
    if(panel){
      panel.querySelectorAll(".library-section.editor-accordion").forEach(other=>{
        if(other!==section){
          other.classList.add("collapsed");
          const h=other.querySelector(":scope > h3");
          if(h)h.setAttribute("aria-expanded","false");
        }
      });
    }
  }
  section.classList.toggle("collapsed");
  const heading=section.querySelector(":scope > h3");
  if(heading)heading.setAttribute("aria-expanded",String(!section.classList.contains("collapsed")));
}
function applyEditorFilter(){
  const panel=document.querySelector(".editor-panel.active");
  if(!panel)return;
  const q=(editorSearch.value||"").trim().toLowerCase();
  const onlyReady=editorOnlyReady.checked;
  panel.querySelectorAll(".library-card").forEach(card=>{
    const match=!q||(card.dataset.search||"").includes(q);
    const ready=!onlyReady||card.dataset.ready==="1";
    card.hidden=!(match&&ready);
  });
  panel.querySelectorAll(".library-section").forEach(section=>{
    const cards=[...section.querySelectorAll(".library-card")];
    if(cards.length)section.hidden=!cards.some(card=>!card.hidden);
  });
  prepareEditorAccordions();
}
function setAudioPool(item){
  activeAudioFiles=Array.isArray(item&&item.files)?item.files.filter(Boolean):[];
  activeAudioIndex=0;
  activeAudioPoolLabel=item&&item.label?item.label:"";
  playActiveAudio();
}
function playActiveAudio(){
  const total=activeAudioFiles.length;
  audioPrev.disabled=total<2;
  audioNext.disabled=total<2;
  if(!total){
    audioPreview.removeAttribute("src");
    audioPreviewLabel.textContent=activeAudioPoolLabel?activeAudioPoolLabel+" · no preview files":"Pick a sound pool.";
    return;
  }
  activeAudioIndex=(activeAudioIndex+total)%total;
  const file=activeAudioFiles[activeAudioIndex];
  audioPreview.src=repoFileUrl(file);
  audioPreviewLabel.textContent=activeAudioPoolLabel+" · Sample "+(activeAudioIndex+1)+" of "+total;
  const p=audioPreview.play();if(p&&typeof p.catch==="function")p.catch(err=>{if(err&&err.name!=="NotAllowedError")audioPreviewLabel.textContent=activeAudioPoolLabel+" · preview error";});
}
function renderAnimationCatalog(data,previewInventory){
  libraryIndex.clear();
  const basic=(data.groups||[]).find(g=>g.id==="basic");
  const mocap=(data.groups||[]).find(g=>g.id==="real_mocap");
  const cc0=(data.groups||[]).find(g=>g.id==="cc0_expansion");

  const renderGroup=(group,kind)=>{
    if(!group)return "";
    return (group.categories||[]).map(cat=>{
      const items=(cat.items||[]).map(item=>{
        registerLibraryItem(kind,item,{category:cat.id,categoryLabel:cat.label,group:group.id});
        const meta=[
          item.source||item.performer||"",
          item.clip||"",
          item.count?String(item.count)+" clips":"",
          item.format?(Array.isArray(item.format)?item.format.join("/"):item.format):""
        ].filter(Boolean).join(" · ");
        const oneTap=item.availability==="local" && !!item.clip && item.one_tap_ready!==false;
        const canSelect=!!item.clip || kind==="mocap";
        const buttonLabel=oneTap?"One tap apply":"Add to plan";
        const search=searchableText(item.label,item.source,item.performer,item.clip,item.categories,cat.label,group.label);
        return '<article class="library-card" data-search="'+esc(search)+'" data-ready="'+(oneTap?"1":"0")+'">'
          +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong>'+availabilityBadge(item)+'</div>'
          +(meta?'<div class="library-meta">'+esc(meta)+'</div>':"")
          +(item.license?'<div class="library-license">'+esc(item.license)+'</div>':"")
          +(item.license_note?'<div class="library-note">'+esc(item.license_note)+'</div>':"")
          +(item.note?'<div class="library-note">'+esc(item.note)+'</div>':"")
          +'<div class="library-card-actions">'
          +((item.clip||item.local_path)?'<button class="animation-preview-button" data-animation-preview-kind="'+kind+'" data-animation-preview-id="'+esc(item.id)+'">▶ Preview</button>':"")
          +(canSelect?'<button data-library-kind="'+kind+'" data-library-id="'+esc(item.id)+'" data-default-label="'+buttonLabel+'">'+buttonLabel+'</button>':"")
          +(item.source_url?'<a href="'+esc(item.source_url)+'" target="_blank" rel="noreferrer">Source</a>':"")
          +'</div></article>';
      }).join("");
      return '<section class="library-section"><h3>'+esc(cat.label)+'</h3>'
        +(items||'<div class="library-empty">No clips ingested in this category yet.</div>')
        +'</section>';
    }).join("");
  };

  const localZombiePreviews=((previewInventory&&previewInventory.assets)||[]).map(asset=>{
    const id="zpreview_"+asset.id;
    const item={
      id,
      label:asset.label||asset.id,
      source:asset.source_pack||"CC0",
      availability:"local",
      preview_model:asset.preview_model,
      actions:asset.actions||[],
      one_tap_ready:false
    };
    registerLibraryItem("animation",item,{category:"local_model_previews",categoryLabel:"Local animated model previews"});
    return '<article class="library-card" data-search="'+esc(searchableText(item.label,item.source,item.actions))+'" data-ready="1">'
      +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong><span class="lib-badge local">LOCAL MODEL</span></div>'
      +'<div class="library-meta">'+esc(item.source)+(item.actions.length?' · '+esc(item.actions.length)+' clips':"")+'</div>'
      +(item.actions.length?'<div class="library-note">'+esc(item.actions.slice(0,10).join(", "))+(item.actions.length>10?"…":"")+'</div>':"")
      +'<div class="library-card-actions"><button class="animation-preview-button" data-zombie-preview-model="'+esc(item.preview_model)+'">▶ Preview model</button></div>'
      +'</article>';
  }).join("");

  document.getElementById("zombieAnimationLibrary").innerHTML=
    renderGroup(basic,"animation")
    +'<section class="library-section"><h3>Local Animated Model Previews</h3>'+(localZombiePreviews||'<div class="library-empty">Building local zombie previews…</div>')+'</section>'
    +'<section class="library-section"><h3>CC0 Expansion</h3><div class="library-note-block">Free expansion packs selected for ingestion into the one-tap library.</div></section>'
    +renderGroup(cc0,"animation");
  document.getElementById("mocapLibrary").innerHTML=renderGroup(mocap,"mocap");
}
function renderHayuyaAuto(spec,research){
  const enabled=editorRecipe&&editorRecipe.motion_profile==="hayuya_auto";
  const manifestPlan=activeManifest&&(activeManifest.auto_motion||activeManifest.hayuya_auto)||null;
  const evidence=(spec.evidence_priority||[]).map(x=>'<span class="status-chip">'+esc(x.replaceAll("_"," "))+'</span>').join("");
  const profile=editorRecipe&&editorRecipe.asset_profile||inferredAssetProfile()||"auto";
  const currentFamily=editorRecipe&&editorRecipe.weapon_family||inferredWeaponFamily()||"auto";
  let planText="HAYUYA will classify the asset, inspect structure and choose profile-compatible motion.";
  let planStatus=enabled?"AUTO ON":"MANUAL";
  if(manifestPlan){
    planStatus=String(manifestPlan.status||planStatus).toUpperCase();
    planText="Motion system: "+String(manifestPlan.motion_system||"auto")
      +(manifestPlan.weapon_family&&manifestPlan.weapon_family!=="auto"?" · "+manifestPlan.weapon_family:"")
      +(manifestPlan.motion_strategy?" · "+manifestPlan.motion_strategy.replaceAll("_"," "):"")
      +(manifestPlan.preview_set&&manifestPlan.preview_set.length?" · Preview: "+manifestPlan.preview_set.join(", "):"");
    if(manifestPlan.learned_examples&&manifestPlan.learned_examples.length){
      planText+=" · Learned examples: "+manifestPlan.learned_examples.map(x=>x.source_file).join(", ");
    }
  }else if(profile==="weapon.firearm"){
    planText="Firearm family: "+currentFamily+". If ambiguous, HAYUYA researches identity/mechanism online, then requires model-part proof before GAME READY.";
  }
  const liveResearch=activeManifest&&activeManifest.research||null;
  const partSummary=activeManifest&&activeManifest.part_map_summary||null;
  const mechanicalFit=activeManifest&&activeManifest.mechanical_part_fit||null;
  let partEvidenceHtml='<div class="library-note-block">No persisted part evidence yet.</div>';
  if(partSummary||mechanicalFit){
    const mapped=mechanicalFit&&mechanicalFit.components?Object.keys(mechanicalFit.components):[];
    const missing=mechanicalFit&&mechanicalFit.missing_components||[];
    const status=mechanicalFit&&mechanicalFit.status||"mapped";
    const confidence=mechanicalFit?Math.round(Number(mechanicalFit.confidence||0)*100):0;
    partEvidenceHtml='<article class="library-card">'
      +'<div class="library-card-top"><strong>3D Part Evidence</strong><span class="lib-badge '+(mechanicalFit&&mechanicalFit.mechanical_ready?"local":"review")+'">'+esc(String(status).toUpperCase())+'</span></div>'
      +(partSummary?'<div class="library-meta">'+esc(partSummary.components||0)+' connected components · '+esc(partSummary.mode||"asset")+'</div>':"")
      +(mechanicalFit?'<div class="library-meta">Fit confidence: '+confidence+'%</div>':"")
      +(mapped.length?'<div class="library-note">Mapped: '+esc(mapped.join(", "))+'</div>':"")
      +(missing.length?'<div class="library-note">Still needed: '+esc(missing.join(", "))+'</div>':"")
      +'</article>';
  }
  let liveResearchHtml='<div class="library-note-block">'+esc((research.online_adapters||[]).map(x=>x.id+" · "+x.role).join(" · "))+'</div>';
  if(liveResearch){
    const sources=(liveResearch.sources||[]).map(src=>src.url
      ? '<a href="'+esc(src.url)+'" target="_blank" rel="noreferrer">'+esc(src.title||src.url)+'</a>'
      : esc(src.title||"source")
    ).join(" · ");
    liveResearchHtml='<article class="library-card">'
      +'<div class="library-card-top"><strong>Latest Research</strong><span class="lib-badge '+(Number(liveResearch.confidence||0)>=0.72?"local":"review")+'">'+Math.round(Number(liveResearch.confidence||0)*100)+'%</span></div>'
      +'<div class="library-meta">Family: '+esc(liveResearch.inferred_weapon_family||"n/a")+'</div>'
      +(sources?'<div class="library-card-actions">'+sources+'</div>':"")
      +((liveResearch.warnings||[]).length?'<div class="library-note">'+esc((liveResearch.warnings||[]).join(" · "))+'</div>':"")
      +'</article>';
  }
  document.getElementById("hayuyaAutoPanel").innerHTML=
    '<section class="library-section"><h3>Auto Motion Brain</h3>'
    +'<article class="library-card profile-card '+(enabled?"profile-selected":"")+'" data-search="hayuya auto automatic research self evaluate" data-ready="1">'
    +'<div class="library-card-top"><strong>HAYUYA Auto</strong><span class="lib-badge '+(enabled?"local":"review")+'">'+esc(planStatus)+'</span></div>'
    +'<div class="library-meta">'+esc(planText)+'</div>'
    +'<div class="library-note">Internet evidence can help identify a real mechanism, but detected model structure wins. Weak/contradictory evidence stays unapproved until you confirm it.</div>'
    +'<div class="library-card-actions">'
    +'<button data-motion-mode="hayuya_auto">'+(enabled?"Selected ✓":"Use HAYUYA Auto")+'</button>'
    +'<button data-motion-mode="manual">'+(!enabled?"Selected ✓":"Manual override")+'</button>'
    +'</div></article></section>'
    +'<section class="library-section"><h3>Evidence Priority</h3><div class="library-note-block"><div class="character-status-row">'+evidence+'</div></div></section>'
    +'<section class="library-section"><h3>3D Part Detection</h3>'+partEvidenceHtml+'</section>'
    +'<section class="library-section"><h3>Online Research</h3>'+liveResearchHtml+'</section>';
}
function renderAssetProfiles(data){
  const current=editorRecipe&&editorRecipe.asset_profile||"auto";
  const autoCard='<article class="library-card profile-card '+(current==="auto"?"profile-selected":"")+'" data-search="auto automatic detect model type" data-ready="1">'
    +'<div class="library-card-top"><strong>Auto Detect</strong><span class="lib-badge local">DEFAULT</span></div>'
    +'<div class="library-meta">HAYUYA chooses the correct pipeline from the asset structure and job intent.</div>'
    +'<div class="library-card-actions"><button data-profile-id="auto">Use Auto</button></div></article>';
  const cards=(data.profiles||[]).map(p=>{
    const selected=current===p.id;
    const systems=(p.animation_systems||[]).join(" · ");
    const qa=(p.required_qa||[]).join(" · ");
    return '<article class="library-card profile-card '+(selected?"profile-selected":"")+'" data-search="'+esc(searchableText(p.id,p.label,p.animation_systems,p.required_qa))+'" data-ready="1">'
      +'<div class="library-card-top"><strong>'+esc(p.label)+'</strong><span class="lib-badge '+(selected?"local":"")+'">'+(selected?"SELECTED":"PROFILE")+'</span></div>'
      +'<div class="library-meta">'+esc(p.id)+'</div>'
      +'<div class="library-note">Motion: '+esc(systems)+'</div>'
      +'<div class="library-meta">QA: '+esc(qa)+'</div>'
      +'<div class="library-card-actions"><button data-profile-id="'+esc(p.id)+'">'+(selected?"Selected ✓":"Use profile")+'</button></div></article>';
  }).join("");
  let weaponFamilies="";
  if(current==="weapon.firearm" && libraryCache && libraryCache.weaponSpec){
    const selectedFamily=editorRecipe.weapon_family||"";
    weaponFamilies='<section class="library-section"><h3>Firearm Family</h3>'
      +Object.entries(libraryCache.weaponSpec.families||{}).map(([id,v])=>{
        const on=selectedFamily===id;
        const desc=(v.allowed_events||[]).join(" · ");
        return '<article class="library-card '+(on?"profile-selected":"")+'" data-search="'+esc(searchableText(id,v.aliases,v.allowed_events))+'" data-ready="1">'
          +'<div class="library-card-top"><strong>'+esc(id.replaceAll("_"," "))+'</strong><span class="lib-badge '+(on?"local":"")+'">'+(on?"SELECTED":"MECHANISM")+'</span></div>'
          +'<div class="library-meta">'+esc(desc)+'</div>'
          +'<div class="library-card-actions"><button data-weapon-family="'+esc(id)+'">'+(on?"Selected ✓":"Use family")+'</button></div></article>';
      }).join("")
      +'</section>';
  }
  document.getElementById("assetProfileLibrary").innerHTML='<section class="library-section"><h3>Model Type</h3>'+autoCard+cards+'</section>'+weaponFamilies;
}
function renderWeaponCatalog(data,inventory,spec,freeInventory){
  const selectedFamily=editorRecipe&&editorRecipe.weapon_family||"";
  const local=(inventory.assets||[]).map((asset,idx)=>{
    const id="local_weapon_"+String(asset.family_guess||"unknown")+"_"+idx;
    const family=asset.family_guess||"unknown";
    const familyMatch=!!selectedFamily && family===selectedFamily;
    const blocked=!!selectedFamily && family!==selectedFamily;
    const item={
      id,
      label:(asset.source_file||"Animated weapon").replace(/\.(blend|fbx|glb)$/i,""),
      source:"quaternius-animated-guns",
      availability:"local_library",
      family,
      actions:asset.actions||[],
      one_tap_ready:familyMatch,
      family_compatible:familyMatch,
      compatibility_passed:false
    };
    registerLibraryItem("weapon",item,{category:"local_templates",categoryLabel:"Local animated weapon templates"});
    const badge=familyMatch
      ? '<span class="lib-badge local">FAMILY MATCH</span>'
      : blocked
        ? '<span class="lib-badge paid">BLOCKED</span>'
        : '<span class="lib-badge review">CHOOSE FAMILY</span>';
    const button=familyMatch
      ? '<button data-library-kind="weapon" data-library-id="'+esc(id)+'" data-default-label="One tap apply">One tap apply</button>'
      : '<button disabled>'+(blocked?"Wrong mechanism":"Choose firearm family first")+'</button>';
    return '<article class="library-card" data-search="'+esc(searchableText(item.label,item.family,item.actions))+'" data-ready="'+(familyMatch?"1":"0")+'">'
      +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong>'+badge+'</div>'
      +'<div class="library-meta">'+esc(item.family)+' · '+esc((item.actions||[]).join(", "))+'</div>'
      +'<div class="library-note">Family match is only the first gate; final package also verifies the generated model\'s moving components before GAME READY.</div>'
      +'<div class="library-card-actions">'+button+'</div></article>';
  }).join("");

  const freePreviews=((freeInventory&&freeInventory.assets)||[]).map(asset=>{
    const id="free_preview_"+asset.id;
    const family=asset.family_guess||"unknown";
    const familyMatch=!!selectedFamily&&family===selectedFamily;
    const actions=asset.actions||[];
    const item={
      id,
      label:asset.label||asset.id,
      source:asset.source_pack||"free-source",
      availability:"local",
      family,
      actions,
      preview_model:asset.preview_model,
      family_compatible:familyMatch,
      compatibility_passed:false
    };
    registerLibraryItem("weapon",item,{category:"free_local_previews",categoryLabel:"Free local source previews"});
    return '<article class="library-card" data-search="'+esc(searchableText(item.label,item.family,item.actions,item.source))+'" data-ready="1">'
      +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong><span class="lib-badge local">LOCAL PREVIEW</span></div>'
      +'<div class="library-meta">'+esc(item.family)+' · '+esc(item.source)+(actions.length?' · '+esc(actions.join(", ")):"")+'</div>'
      +'<div class="library-card-actions">'
      +'<button class="animation-preview-button" data-weapon-preview-model="'+esc(item.preview_model)+'" data-weapon-preview-id="'+esc(id)+'">▶ Preview model</button>'
      +(familyMatch?'<button data-library-kind="weapon" data-library-id="'+esc(id)+'" data-default-label="Add source">Add source</button>':"")
      +'</div></article>';
  }).join("");

  const sources=(data.groups||[]).map(group=>{
    const items=(group.items||[]).map(item=>{
      registerLibraryItem("weapon",item,{category:group.id,categoryLabel:group.label});
      const ready=item.availability==="local";
      return '<article class="library-card" data-search="'+esc(searchableText(item.label,item.models,item.family,item.notes,group.label))+'" data-ready="'+(ready?"1":"0")+'">'
        +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong>'+availabilityBadge(item)+'</div>'
        +(item.family?'<div class="library-meta">Family: '+esc(item.family)+'</div>':"")
        +(item.notes?'<div class="library-note">'+esc(item.notes)+'</div>':"")
        +'<div class="library-card-actions"><button data-library-kind="weapon" data-library-id="'+esc(item.id)+'" data-default-label="Add to plan">Add to plan</button>'
        +(item.source_url?'<a href="'+esc(item.source_url)+'" target="_blank" rel="noreferrer">Source</a>':"")
        +'</div></article>';
    }).join("");
    return '<section class="library-section"><h3>'+esc(group.label)+'</h3>'+items+'</section>';
  }).join("");

  const families=Object.entries((spec&&spec.families)||{}).map(([id,v])=>'<span class="status-chip">'+esc(id)+'</span>').join("");
  document.getElementById("weaponAnimationLibrary").innerHTML=
    '<section class="library-section"><h3>Compatibility Families</h3><div class="library-note-block">HAYUYA blocks incompatible mechanisms automatically.<div class="character-status-row" style="margin-top:8px">'+families+'</div></div></section>'
    +'<section class="library-section"><h3>Local Animated Templates</h3>'+(local||'<div class="library-empty">Weapon library ingest is still running.</div>')+'</section>'
    +'<section class="library-section"><h3>Downloaded Free Source Previews</h3>'+(freePreviews||'<div class="library-empty">Free source preview build is still running.</div>')+'</section>'
    +sources;
}
function renderMotionCatalog(data){
  document.getElementById("motionLibrary").innerHTML=(data.categories||[]).map(cat=>{
    const items=(cat.items||[]).map(item=>{
      registerLibraryItem("motion",item,{category:cat.id,categoryLabel:cat.label});
      const compatible=!editorRecipe||editorRecipe.asset_profile==="auto"||(item.profiles||[]).includes(editorRecipe.asset_profile);
      return '<article class="library-card" data-search="'+esc(searchableText(item.label,item.profiles,item.system,cat.label))+'" data-ready="'+(item.one_tap_ready?"1":"0")+'">'
        +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong><span class="lib-badge '+(compatible?"local":"review")+'">'+(compatible?"ONE TAP":"OTHER PROFILE")+'</span></div>'
        +'<div class="library-meta">'+esc(item.system)+' · '+esc((item.profiles||[]).join(", "))+'</div>'
        +'<div class="library-card-actions"><button data-library-kind="motion" data-library-id="'+esc(item.id)+'" data-default-label="One tap add">One tap add</button></div>'
        +'</article>';
    }).join("");
    return '<section class="library-section"><h3>'+esc(cat.label)+'</h3>'+items+'</section>';
  }).join("");
}
function renderAudioCatalog(data){
  const html=(data.categories||[]).map(cat=>{
    const items=(cat.subcategories||[]).map(item=>{
      registerLibraryItem("audio",item,{category:cat.id,categoryLabel:cat.label});
      const count=Array.isArray(item.files)?item.files.length:(item.directory?"pool":"");
      const search=searchableText(item.label,item.source,cat.label,item.notes,item.files);
      return '<article class="library-card" data-search="'+esc(search)+'" data-ready="1">'
        +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong><span class="lib-badge local">LOCAL CC0</span></div>'
        +'<div class="library-meta">'+esc(item.source||"")+(count?' · '+esc(count)+" sounds":"")+'</div>'
        +(item.notes?'<div class="library-note">'+esc(item.notes)+'</div>':"")
        +'<div class="library-card-actions">'
        +'<button class="audio-listen" data-audio-id="'+esc(item.id)+'">▶ Play sound</button>'
        +'<button data-library-kind="audio" data-library-id="'+esc(item.id)+'" data-default-label="One tap add">One tap add</button>'
        +'</div></article>';
    }).join("");
    return '<section class="library-section"><h3>'+esc(cat.label)+'</h3>'+items+'</section>';
  }).join("");
  document.getElementById("audioLibrary").innerHTML=html;
}
function renderAddonCatalog(data){
  document.getElementById("addonLibrary").innerHTML=(data.categories||[]).map(cat=>{
    const items=(cat.items||[]).map(item=>{
      registerLibraryItem("addon",item,{category:cat.id,categoryLabel:cat.label});
      const search=searchableText(item.label,item.type,cat.label,item.requires,item.target_patterns,item.events);
      return '<article class="library-card" data-search="'+esc(search)+'" data-ready="1">'
        +'<div class="library-card-top"><strong>'+esc(item.label)+'</strong><span class="lib-badge local">HAYUYA</span></div>'
        +'<div class="library-meta">'+esc(item.type||"")+'</div>'
        +'<div class="library-card-actions"><button data-library-kind="addon" data-library-id="'+esc(item.id)+'" data-default-label="One tap add">One tap add</button></div>'
        +'</article>';
    }).join("");
    return '<section class="library-section"><h3>'+esc(cat.label)+'</h3>'+items+'</section>';
  }).join("");
}
function renderRecipeSummary(){
  if(!editorRecipe)return;
  const s=editorRecipe.selected;
  const sources=[...new Set((s.animations||[]).filter(x=>x.availability==="local"&&x.source&&x.clip).map(x=>x.source))];
  const unresolved=(s.animations||[]).filter(x=>x.availability!=="local").length+(s.real_mocap||[]).filter(x=>x.availability!=="local").length;
  let bankClass="pass";
  let bankText="No animation bank selected";
  if(sources.length===1)bankText="Animation bank: "+sources[0];
  if(sources.length>1){bankClass="warn";bankText="Mixed animation banks — preview works, final merged bank still pending";}
  if(unresolved){bankClass="warn";bankText+=" · "+unresolved+" external/retarget item(s)";}
  const rows=[
    ["Animations",s.animations],
    ["Real Mocap",s.real_mocap],
    ["Weapon Animations",s.weapon_animations],
    ["Motion FX",s.procedural_motion],
    ["Audio",s.audio],
    ["Add-ons",s.addons]
  ];
  document.getElementById("recipeSummary").innerHTML=
    '<div class="recipe-head"><div><div class="owner">CURRENT BUILD RECIPE</div><strong>'+esc(editorRecipe.title)+'</strong><div class="library-meta">'+esc(editorRecipe.asset_profile||"auto")+(editorRecipe.weapon_family?" · "+esc(editorRecipe.weapon_family):"")+'</div></div><span>'+esc(editorRecipe.job_id)+'</span></div>'
    +'<div class="recipe-bank '+bankClass+'">'+esc(bankText)+'</div>'
    +rows.map(([label,items])=>'<div class="recipe-row"><strong>'+label+'</strong><span>'+items.length+'</span><div class="recipe-items">'
      +(items.length?items.map(x=>'<button class="recipe-token" data-remove-kind="'+esc(x.kind||label.toLowerCase())+'" data-remove-id="'+esc(x.id)+'">'+esc(x.label||x.id)+' ×</button>').join(""):'<em>None</em>')
      +'</div></div>').join("");
}

async function openEditor(initialSection="asset"){
  if(!activeJob)return;
  editorRecipe=loadRecipe(activeJob);
  document.getElementById("editorTitle").textContent=activeJob.title;
  document.getElementById("editorSubtitle").textContent=activeJob.jobId;
  document.getElementById("packageStatus").textContent="Ready.";
  editorModal.classList.add("open");
  editorModal.setAttribute("aria-hidden","false");
  document.body.classList.add("modal-open");
  editorLivePreview.classList.remove("minimized");
  editorPreviewMinimize.textContent="—";
  try{
    activeManifest=await fetchJson(manifestUrlFor(activeJob));
  }catch(_){}
  syncEditorPreviewFromViewer();
  try{
    const libs=await loadLibraries();
    renderAssetProfiles(libs.assetProfiles);
    renderHayuyaAuto(libs.autoMotion,libs.researchSpec);
    renderAnimationCatalog(libs.animations,libs.zombiePreviewInventory);
    renderWeaponCatalog(libs.weapons,libs.weaponInventory,libs.weaponSpec,libs.freeWeaponInventory);
    renderMotionCatalog(libs.motion);
    renderAudioCatalog(libs.audio);
    renderAddonCatalog(libs.addons);
    renderRecipeSummary();
    refreshLibrarySelectedStates();
    switchEditorTab(initialSection);
  }catch(err){
    document.getElementById("packageStatus").textContent="Library load failed: "+err.message;
  }
}
function closeEditor(){
  stopFxPreview();
  try{editorViewer.pause();}catch(_){}
  try{editorQuickAudioPlayer.pause();}catch(_){}
  editorPreviewPlaying=false;
  editorModal.classList.remove("open");
  editorModal.setAttribute("aria-hidden","true");
}
function switchEditorTab(name){
  stopFxPreview();
  const valid=new Set(["asset","zombie","weapon","audio","motion","environment","addons","sources","package"]);
  if(!valid.has(name))name="asset";
  editorQuickSection=name;
  document.querySelectorAll("#editorTabs button").forEach(b=>b.classList.toggle("active",b.dataset.editorTab===name));
  document.querySelectorAll("[data-editor-panel]").forEach(p=>p.classList.toggle("active",p.dataset.editorPanel===name));
  if(editorMobileSection&&editorMobileSection.value!==name)editorMobileSection.value=name;
  const owner=editorModal.querySelector(".editor-header .owner");
  const owners={asset:"HAYUYA MODEL EDITOR",zombie:"HAYUYA MOTION STUDIO",weapon:"HAYUYA WEAPON MOTION",audio:"HAYUYA AUDIO STUDIO",motion:"HAYUYA FX STUDIO",environment:"HAYUYA ENVIRONMENT STUDIO",addons:"HAYUYA ADD-ONS",sources:"HAYUYA LOCAL SOURCES",package:"HAYUYA BUILD"};
  if(owner)owner.textContent=owners[name]||"HAYUYA ASSET EDITOR";
  document.querySelectorAll("#editorBottomDock [data-studio-section]").forEach(b=>b.classList.toggle("active",b.dataset.studioSection===name));
  populateQuickSelector(name);
  const body=document.querySelector(".editor-body");
  if(body)body.scrollTop=0;
}
editorSearch.addEventListener("input",applyEditorFilter);
editorOnlyReady.addEventListener("change",applyEditorFilter);
audioPrev.addEventListener("click",()=>{if(activeAudioFiles.length){activeAudioIndex--;playActiveAudio();}});
audioNext.addEventListener("click",()=>{if(activeAudioFiles.length){activeAudioIndex++;playActiveAudio();}});
audioPreview.addEventListener("ended",()=>{if(activeAudioFiles.length>1){activeAudioIndex++;playActiveAudio();}});
document.getElementById("viewerEdit").addEventListener("click",()=>openEditor("asset"));
document.getElementById("viewerMotion").addEventListener("click",()=>openEditor("zombie"));
document.getElementById("viewerAudioStudio").addEventListener("click",()=>openEditor("audio"));
document.getElementById("viewerFxStudio").addEventListener("click",()=>openEditor("motion"));
document.getElementById("viewerEnvironmentStudio").addEventListener("click",()=>openEditor("environment"));
document.getElementById("viewerBuildStudio").addEventListener("click",()=>openEditor("package"));
document.getElementById("editorClose").addEventListener("click",closeEditor);
editorModal.addEventListener("click",e=>{if(e.target===editorModal)closeEditor();});
editorTabs.addEventListener("click",e=>{
  const b=e.target.closest("button[data-editor-tab]");
  if(b)switchEditorTab(b.dataset.editorTab);
});
editorMobileSection.addEventListener("change",()=>switchEditorTab(editorMobileSection.value));
const editorBottomDock=document.getElementById("editorBottomDock");
editorBottomDock.addEventListener("click",e=>{const button=e.target.closest("[data-studio-section]");if(!button)return;switchEditorTab(button.dataset.studioSection);const more=button.closest("details");if(more)more.open=false;});
document.querySelector(".editor-body").addEventListener("keydown",e=>{
  const heading=e.target.closest(".editor-accordion > h3");
  if(heading&&(e.key==="Enter"||e.key===" ")){
    e.preventDefault();
    toggleEditorAccordion(heading.parentElement);
  }
});
document.querySelector(".editor-body").addEventListener("click",e=>{
  const accordionHeading=e.target.closest(".editor-accordion > h3");
  if(accordionHeading){
    toggleEditorAccordion(accordionHeading.parentElement);
    return;
  }
  const motionButton=e.target.closest("[data-motion-mode]");
  if(motionButton&&editorRecipe){
    editorRecipe.motion_profile=motionButton.dataset.motionMode==="manual"?"manual":"hayuya_auto";
    persistRecipe();
    if(libraryCache)renderHayuyaAuto(libraryCache.autoMotion,libraryCache.researchSpec);
    renderRecipeSummary();
    document.getElementById("packageStatus").textContent=editorRecipe.motion_profile==="hayuya_auto"
      ?"HAYUYA Auto selected. It will research/inspect, generate a motion plan and self-evaluate before GAME READY."
      :"Manual motion override selected.";
    return;
  }
  const familyButton=e.target.closest("[data-weapon-family]");
  if(familyButton&&editorRecipe){
    editorRecipe.asset_profile="weapon.firearm";
    editorRecipe.weapon_family=familyButton.dataset.weaponFamily||"";
    persistRecipe();
    if(libraryCache){
      renderAssetProfiles(libraryCache.assetProfiles);
      renderWeaponCatalog(libraryCache.weapons,libraryCache.weaponInventory,libraryCache.weaponSpec,libraryCache.freeWeaponInventory);
    }
    renderRecipeSummary();
    applyEditorFilter();
    document.getElementById("packageStatus").textContent="Weapon family locked: "+editorRecipe.weapon_family;
    return;
  }
  const profileButton=e.target.closest("[data-profile-id]");
  if(profileButton&&editorRecipe){
    editorRecipe.asset_profile=profileButton.dataset.profileId||"auto";
    if(editorRecipe.asset_profile!=="weapon.firearm")editorRecipe.weapon_family="";
    persistRecipe();
    if(libraryCache){
      renderAssetProfiles(libraryCache.assetProfiles);
      renderWeaponCatalog(libraryCache.weapons,libraryCache.weaponInventory,libraryCache.weaponSpec);
      renderMotionCatalog(libraryCache.motion);
    }
    renderRecipeSummary();
    applyEditorFilter();
    document.getElementById("packageStatus").textContent="Asset profile: "+editorRecipe.asset_profile;
    return;
  }
  const zombieModelPreview=e.target.closest("[data-zombie-preview-model]");
  if(zombieModelPreview){
    editorPendingAnimationClip=null;
    editorPendingAutoFirst=true;
    setEditorPreviewStatus("Loading zombie model preview…");
    editorViewer.src=repoFileUrl(zombieModelPreview.dataset.zombiePreviewModel);
    return;
  }
  const weaponPreview=e.target.closest("[data-weapon-preview-model]");
  if(weaponPreview){
    editorPendingAnimationClip=null;
    editorPendingAutoFirst=true;
    setEditorPreviewStatus("Loading weapon preview…");
    editorViewer.src=repoFileUrl(weaponPreview.dataset.weaponPreviewModel);
    return;
  }
  const animationPreview=e.target.closest("[data-animation-preview-id]");
  if(animationPreview){
    const kind=animationPreview.dataset.animationPreviewKind||"animation";
    const hit=libraryIndex.get(kind+":"+animationPreview.dataset.animationPreviewId);
    if(hit&&hit.item){
      animationPreview.textContent="Loading…";
      const ok=playEditorAnimation(hit.item);
      setTimeout(()=>{animationPreview.textContent="▶ Preview";},700);
      if(!ok)document.getElementById("packageStatus").textContent="Preview unavailable: "+(hit.item.label||hit.item.id);
    }
    return;
  }
  const preview=e.target.closest(".audio-listen[data-audio-id]");
  if(preview){
    const hit=libraryIndex.get("audio:"+preview.dataset.audioId);
    const item=hit&&hit.item;
    if(item)setAudioPool(item);
    return;
  }
  const btn=e.target.closest("[data-library-kind][data-library-id]");
  if(btn){
    const kind=btn.dataset.libraryKind;
    const id=btn.dataset.libraryId;
    const hit=libraryIndex.get(kind+":"+id);
    if(!hit)return;
    if(selectedHas(kind,id)){
      removeSelection(kind,id);
      return;
    }
    const item=hit.item;
    const payload={
      kind,
      id:item.id,
      label:item.label,
      category:hit.category||"",
      category_label:hit.categoryLabel||"",
      source:item.source||item.performer||"",
      clip:item.clip||null,
      files:item.files||null,
      directory:item.directory||null,
      source_url:item.source_url||null,
      availability:item.availability||"local",
      family:item.family||null,
      families:item.families||null,
      actions:item.actions||null,
      profiles:item.profiles||null,
      system:item.system||null,
      params:item.params||null,
      requires_components:item.requires_components||null,
      family_compatible:!!item.family_compatible,
      compatibility_passed:!!item.compatibility_passed,
      added_at:new Date().toISOString()
    };
    upsertSelection(kind,payload);
    if(kind==="animation" && item.availability!=="local"){
      document.getElementById("packageStatus").textContent="Added to plan. This clip still needs skeleton mapping/ingest, so Hayuya will not mark the package game-ready yet.";
    }else if(kind==="animation" && item.clip){
      if(playEditorAnimation(item)){
        document.getElementById("packageStatus").textContent="Applied ✓ "+item.label;
      }else{
        document.getElementById("packageStatus").textContent="Added ✓ "+item.label+" · preview unavailable.";
      }
    }else if(kind==="mocap" && item.availability!=="local"){
      document.getElementById("packageStatus").textContent="Added to plan. External motion must be ingested/licensed before package build.";
    }else if(kind==="weapon"){
      if(editorRecipe.weapon_family && item.family && item.family!==editorRecipe.weapon_family){
        removeSelection(kind,id);
        document.getElementById("packageStatus").textContent="BLOCKED: "+item.family+" motion cannot be applied to "+editorRecipe.weapon_family+".";
        return;
      }
      document.getElementById("packageStatus").textContent=item.family_compatible
        ?"Family matched. Mechanical component QA remains required before GAME READY."
        :"Weapon template added to plan; compatibility is not proven yet.";
    }else if(kind==="motion"){
      document.getElementById("packageStatus").textContent="Motion FX added: "+item.label;
    }else{
      document.getElementById("packageStatus").textContent="Added: "+item.label;
    }
    return;
  }
  const remove=e.target.closest("[data-remove-id]");
  if(remove){
    const id=remove.dataset.removeId;
    const all=[
      ["animation",editorRecipe.selected.animations],
      ["mocap",editorRecipe.selected.real_mocap],
      ["weapon",editorRecipe.selected.weapon_animations],
      ["motion",editorRecipe.selected.procedural_motion],
      ["audio",editorRecipe.selected.audio],
      ["addon",editorRecipe.selected.addons]
    ];
    const pair=all.find(([,arr])=>arr.some(x=>x.id===id));
    if(pair)removeSelection(pair[0],id);
  }
});
document.getElementById("saveRecipe").addEventListener("click",()=>{
  if(!editorRecipe)return;
  persistRecipe();
  document.getElementById("packageStatus").textContent="Recipe saved on this device.";
});
document.getElementById("downloadRecipe").addEventListener("click",()=>{
  if(!editorRecipe)return;
  persistRecipe();
  const blob=new Blob([JSON.stringify(editorRecipe,null,2)],{type:"application/json"});
  const a=document.createElement("a");
  a.href=URL.createObjectURL(blob);
  a.download=editorRecipe.job_id+"-hayuya-recipe.json";
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
});
document.getElementById("buildPackage").addEventListener("click",async()=>{
  if(!editorRecipe)return;
  persistRecipe();
  const status=document.getElementById("packageStatus");
  status.textContent="Queueing game-ready package…";
  try{
    const data=await postPackageBuild(editorRecipe);
    status.textContent=data.message||"Package queued.";
  }catch(err){
    status.textContent="Package API: "+err.message;
  }
});


// ---- HAYUYA universal model creator ---------------------------------------
const creatorModal=document.getElementById("creatorModal");
const creatorStatus=document.getElementById("creatorStatus");
const createAssetProfile=document.getElementById("createAssetProfile");
const createWeaponFamilyWrap=document.getElementById("createWeaponFamilyWrap");
const createPrimary=document.getElementById("createPrimary");
const createViews=document.getElementById("createViews");
const createDetails=document.getElementById("createDetails");
const creatorPreviewList=document.getElementById("creatorPreviewList");
const creatorImageViewer=document.getElementById("creatorImageViewer");
const creatorImageViewerImg=document.getElementById("creatorImageViewerImg");
const creatorImageViewerLabel=document.getElementById("creatorImageViewerLabel");
const creatorGithubStatus=document.getElementById("creatorGithubStatus");
const creatorForgetGithub=document.getElementById("creatorForgetGithub");
const HAYUYA_GITHUB_STORAGE_KEY="hayuya_github_token";
let creatorPreviewUrls=[];
let creatorViewerUrl="";

function getPersistentGithubToken(){
  let token="";
  try{token=localStorage.getItem(HAYUYA_GITHUB_STORAGE_KEY)||"";}catch(_){}
  if(!token){
    try{
      token=sessionStorage.getItem(HAYUYA_GITHUB_STORAGE_KEY)||"";
      if(token){
        try{localStorage.setItem(HAYUYA_GITHUB_STORAGE_KEY,token);}catch(_){}
        sessionStorage.removeItem(HAYUYA_GITHUB_STORAGE_KEY);
      }
    }catch(_){}
  }
  return token;
}
function savePersistentGithubToken(token){
  const clean=String(token||"").trim();
  if(!clean)return "";
  try{localStorage.setItem(HAYUYA_GITHUB_STORAGE_KEY,clean);}
  catch(_){try{sessionStorage.setItem(HAYUYA_GITHUB_STORAGE_KEY,clean);}catch(__){}}
  updateCreatorGithubStatus();
  return clean;
}
function clearPersistentGithubToken(){
  try{localStorage.removeItem(HAYUYA_GITHUB_STORAGE_KEY);}catch(_){}
  try{sessionStorage.removeItem(HAYUYA_GITHUB_STORAGE_KEY);}catch(_){}
  updateCreatorGithubStatus();
}
function updateCreatorGithubStatus(){
  if(!creatorGithubStatus||!creatorForgetGithub)return;
  const connected=!!getPersistentGithubToken();
  creatorGithubStatus.textContent=connected
    ?"GitHub connected · remembered on this device"
    :"GitHub connection will be requested once if the server needs it.";
  creatorForgetGithub.hidden=!connected;
}
function requestPersistentGithubToken(){
  const token=window.prompt(
    "Connect HAYUYA to GitHub once\n\n"+
    "Paste a GitHub token with Contents: Read and write access to "+
    "1993velezpadilla-source/config-old-3.\n\n"+
    "HAYUYA will remember it on this device so you do not have to paste it every time."
  );
  return token&&token.trim()?savePersistentGithubToken(token):"";
}
function savedEditorPin(){
  try{return sessionStorage.getItem("hayuya_editor_pin")||"";}catch(_){return "";}
}
async function postPackageBuild(recipe,retryGithub=true){
  const headers={"Content-Type":"application/json"};
  const pin=savedEditorPin();
  const token=getPersistentGithubToken();
  if(pin)headers["X-HAYUYA-PIN"]=pin;
  if(token)headers["X-HAYUYA-GITHUB-TOKEN"]=token;
  const res=await fetch("/api/build-package",{method:"POST",headers,body:JSON.stringify(recipe)});
  const data=await res.json().catch(()=>({}));
  const needsGithub=(res.status===503&&data.code==="github_not_configured")||
    (res.status===401&&data.code==="github_auth_failed");
  if(needsGithub&&retryGithub){
    if(data.code==="github_auth_failed")clearPersistentGithubToken();
    const fresh=requestPersistentGithubToken();
    if(fresh)return postPackageBuild(recipe,false);
  }
  if(!res.ok)throw new Error((data.error||("HTTP "+res.status))+(data.detail?" · "+data.detail:""));
  return data;
}
const creatorPicked=new Map([
  [createPrimary,[]],
  [createViews,[]],
  [createDetails,[]]
]);

function acceptedCreatorImages(files){
  return [...(files||[])].filter(file=>
    file && (
      /^image\/(png|jpeg|webp)$/i.test(file.type||"") ||
      /\.(png|jpe?g|webp)$/i.test(file.name||"")
    )
  );
}
function creatorLimitFor(input){
  if(input===createPrimary)return 1;
  if(input===createViews)return 31;
  return 16;
}
function creatorInputFiles(input){
  if(creatorPicked.has(input))return creatorPicked.get(input)||[];
  return [...(input.files||[])];
}
function setCreatorFiles(input,files,{append=false}={}){
  const current=append?creatorInputFiles(input):[];
  const merged=[...current,...acceptedCreatorImages(files)];
  const unique=[];
  const seen=new Set();
  for(const file of merged){
    const key=[file.name,file.size,file.lastModified].join(":");
    if(seen.has(key))continue;
    seen.add(key);
    unique.push(file);
    if(unique.length>=creatorLimitFor(input))break;
  }
  creatorPicked.set(input,unique);
  try{
    const dt=new DataTransfer();
    unique.forEach(file=>dt.items.add(file));
    input.files=dt.files;
  }catch(_){}
  updateCreatorPreview();
}
function setupCreatorDrop(input){
  const zone=input.closest(".creator-drop");
  if(!zone)return;
  const clear=()=>zone.classList.remove("drag-over");
  zone.addEventListener("dragenter",event=>{
    event.preventDefault();
    zone.classList.add("drag-over");
  });
  zone.addEventListener("dragover",event=>{
    event.preventDefault();
    if(event.dataTransfer)event.dataTransfer.dropEffect="copy";
    zone.classList.add("drag-over");
  });
  zone.addEventListener("dragleave",event=>{
    if(!zone.contains(event.relatedTarget))clear();
  });
  zone.addEventListener("drop",event=>{
    event.preventDefault();
    clear();
    const dropped=acceptedCreatorImages(event.dataTransfer&&event.dataTransfer.files);
    if(!dropped.length){
      creatorStatus.textContent="Drop PNG, JPG or WebP images only.";
      return;
    }
    setCreatorFiles(input,dropped,{append:input.multiple});
    creatorStatus.textContent=input===createPrimary
      ?"Primary reference ready."
      : creatorInputFiles(input).length+" image(s) ready.";
  });
}

function openCreator(){
  creatorModal.classList.add("open");
  creatorModal.setAttribute("aria-hidden","false");
  document.body.classList.add("modal-open");
  creatorStatus.textContent="Ready.";
  updateCreatorGithubStatus();
  updateCreatorPreview();
}
function closeCreator(){
  creatorModal.classList.remove("open");
  creatorModal.setAttribute("aria-hidden","true");
  if(!modal.classList.contains("open")&&!editorModal.classList.contains("open")){
    document.body.classList.remove("modal-open");
  }
}
function updateWeaponFamilyVisibility(){
  createWeaponFamilyWrap.hidden=createAssetProfile.value!=="weapon.firearm";
}
function creatorFiles(){
  const primary=creatorInputFiles(createPrimary);
  const views=creatorInputFiles(createViews);
  const details=creatorInputFiles(createDetails);
  return [
    ...primary.slice(0,1).map((file,index)=>({file,role:"primary",input:createPrimary,index})),
    ...views.slice(0,31).map((file,index)=>({file,role:"view",input:createViews,index})),
    ...details.slice(0,16).map((file,index)=>({file,role:"detail",input:createDetails,index}))
  ];
}
function releaseCreatorPreviewUrls(){
  creatorPreviewUrls.forEach(url=>{try{URL.revokeObjectURL(url);}catch(_){}});
  creatorPreviewUrls=[];
}
function updateCreatorPreview(){
  const files=creatorFiles();
  releaseCreatorPreviewUrls();
  creatorPreviewList.innerHTML=files.map(x=>{
    const url=URL.createObjectURL(x.file);
    creatorPreviewUrls.push(url);
    return '<div class="creator-preview-item">'
      +'<button class="creator-thumb-button" type="button" data-creator-view="'+esc(x.input.id)+'" data-creator-index="'+x.index+'" aria-label="Open '+esc(x.file.name)+'">'
      +'<img src="'+url+'" alt="'+esc(x.file.name)+'"></button>'
      +'<button class="creator-thumb-remove" type="button" data-creator-remove="'+esc(x.input.id)+'" data-creator-index="'+x.index+'" aria-label="Remove '+esc(x.file.name)+'">✕</button>'
      +'<span>'+esc(x.role+" · "+x.file.name)+'</span></div>';
  }).join("");
}
function creatorInputById(id){
  return id==="createPrimary"?createPrimary:id==="createViews"?createViews:id==="createDetails"?createDetails:null;
}
function removeCreatorImage(input,index){
  if(!input)return;
  const files=[...creatorInputFiles(input)];
  if(index<0||index>=files.length)return;
  files.splice(index,1);
  setCreatorFiles(input,files,{append:false});
  creatorStatus.textContent=files.length?files.length+" image(s) ready.":"Image removed.";
}
function openCreatorImage(input,index){
  if(!input)return;
  const file=creatorInputFiles(input)[index];
  if(!file)return;
  if(creatorViewerUrl){try{URL.revokeObjectURL(creatorViewerUrl);}catch(_){}}
  creatorViewerUrl=URL.createObjectURL(file);
  creatorImageViewerImg.src=creatorViewerUrl;
  creatorImageViewerLabel.textContent=file.name;
  creatorImageViewer.classList.add("open");
  creatorImageViewer.setAttribute("aria-hidden","false");
}
function closeCreatorImage(){
  creatorImageViewer.classList.remove("open");
  creatorImageViewer.setAttribute("aria-hidden","true");
  creatorImageViewerImg.removeAttribute("src");
  if(creatorViewerUrl){try{URL.revokeObjectURL(creatorViewerUrl);}catch(_){} creatorViewerUrl="";}
}
function blobToBase64(blob){
  return new Promise((resolve,reject)=>{
    const r=new FileReader();
    r.onerror=()=>reject(r.error||new Error("file read failed"));
    r.onload=()=>{
      const result=String(r.result||"");
      resolve(result.includes(",")?result.split(",",2)[1]:result);
    };
    r.readAsDataURL(blob);
  });
}
async function optimizeImageFile(file,role){
  const bitmap=await createImageBitmap(file);
  try{
    // Reference count is no longer limited by one giant request, so preserve
    // face/detail evidence at the same spatial ceiling as the primary image.
    const maxEdge=2048;
    const scale=Math.min(1,maxEdge/Math.max(bitmap.width,bitmap.height));
    const w=Math.max(1,Math.round(bitmap.width*scale));
    const h=Math.max(1,Math.round(bitmap.height*scale));
    const canvas=document.createElement("canvas");
    canvas.width=w;canvas.height=h;
    const ctx=canvas.getContext("2d",{alpha:true});
    ctx.imageSmoothingEnabled=true;
    ctx.imageSmoothingQuality="high";
    ctx.drawImage(bitmap,0,0,w,h);
    let blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/webp",0.95));
    if(!blob)throw new Error("Could not encode reference image.");
    // Every reference is uploaded independently. Keep a conservative per-request
    // ceiling so mobile/Vercel transport cannot silently become the image-count limit.
    if(blob.size>1_800_000){
      blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/webp",0.86));
    }
    if(blob&&blob.size>1_800_000){
      blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/webp",0.78));
    }
    return {
      name:file.name.replace(/\.[^.]+$/,"")+".webp",
      mime:"image/webp",
      role,
      width:w,height:h,
      bytes:blob.size,
      data_b64:await blobToBase64(blob)
    };
  }finally{
    bitmap.close();
  }
}
async function postCreatorUpload(image,retryPin=true,retryGithub=true){
  const headers={"Content-Type":"application/json"};
  const savedPin=savedEditorPin();
  const savedGithubToken=getPersistentGithubToken();
  if(savedPin)headers["X-HAYUYA-PIN"]=savedPin;
  if(savedGithubToken)headers["X-HAYUYA-GITHUB-TOKEN"]=savedGithubToken;

  const res=await fetch("/api/upload-reference",{method:"POST",headers,body:JSON.stringify(image)});
  const data=await res.json().catch(()=>({}));

  if(res.status===401&&data.code==="invalid_editor_pin"&&retryPin){
    const pin=window.prompt("HAYUYA editor PIN");
    if(pin!==null){
      sessionStorage.setItem("hayuya_editor_pin",pin);
      return postCreatorUpload(image,false,retryGithub);
    }
  }
  const needsGithub=(res.status===503&&data.code==="github_not_configured")||
    (res.status===401&&data.code==="github_auth_failed");
  if(needsGithub&&retryGithub){
    if(data.code==="github_auth_failed")clearPersistentGithubToken();
    const token=requestPersistentGithubToken();
    if(token)return postCreatorUpload(image,retryPin,false);
  }
  if(!res.ok)throw new Error((data.error||("HTTP "+res.status))+(data.detail?" · "+data.detail:""));
  return data;
}

async function postCreator(payload,retryPin=true,retryGithub=true){
  const headers={"Content-Type":"application/json"};
  const savedPin=savedEditorPin();
  const savedGithubToken=getPersistentGithubToken();
  if(savedPin)headers["X-HAYUYA-PIN"]=savedPin;
  if(savedGithubToken)headers["X-HAYUYA-GITHUB-TOKEN"]=savedGithubToken;

  const res=await fetch("/api/create-job",{method:"POST",headers,body:JSON.stringify(payload)});
  const data=await res.json().catch(()=>({}));

  if(res.status===401&&data.code==="invalid_editor_pin"&&retryPin){
    const pin=window.prompt("HAYUYA editor PIN");
    if(pin!==null){
      sessionStorage.setItem("hayuya_editor_pin",pin);
      return postCreator(payload,false,retryGithub);
    }
  }

  const needsGithub=(res.status===503&&data.code==="github_not_configured")||
    (res.status===401&&data.code==="github_auth_failed");
  if(needsGithub&&retryGithub){
    if(data.code==="github_auth_failed")clearPersistentGithubToken();
    const token=requestPersistentGithubToken();
    if(token)return postCreator(payload,retryPin,false);
  }

  if(!res.ok)throw new Error((data.error||("HTTP "+res.status))+(data.detail?" · "+data.detail:""));
  return data;
}
async function submitCreator(){
  const title=document.getElementById("createTitle").value.trim();
  if(!title){creatorStatus.textContent="Give the model a title.";return;}
  if(!creatorInputFiles(createPrimary)[0]){creatorStatus.textContent="Primary/front reference is required.";return;}
  const button=document.getElementById("creatorSubmit");
  button.disabled=true;
  try{
    const files=creatorFiles();
    creatorStatus.textContent="Optimizing "+files.length+" reference image"+(files.length===1?"":"s")+"…";
    const uploads=[];
    for(let i=0;i<files.length;i++){
      creatorStatus.textContent="Optimizing reference "+(i+1)+"/"+files.length+"…";
      const image=await optimizeImageFile(files[i].file,files[i].role);
      creatorStatus.textContent="Uploading reference "+(i+1)+"/"+files.length+"…";
      uploads.push(await postCreatorUpload(image));
    }
    creatorStatus.textContent="Writing one atomic HAYUYA job to GitHub…";
    const payload={
      title,
      asset_profile:createAssetProfile.value,
      weapon_family:document.getElementById("createWeaponFamily").value,
      texture_quality:document.getElementById("createQuality").value,
      animation_requested:document.getElementById("createAnimation").checked,
      uploads
    };
    const result=await postCreator(payload);
    creatorStatus.textContent="QUEUED ✓ "+result.job_id;
    setTimeout(()=>{closeCreator();load();},1200);
  }catch(err){
    creatorStatus.textContent="Could not queue model: "+err.message;
  }finally{
    button.disabled=false;
  }
}
document.getElementById("newModel").addEventListener("click",openCreator);
document.getElementById("creatorClose").addEventListener("click",closeCreator);
document.getElementById("creatorCancel").addEventListener("click",closeCreator);
document.getElementById("creatorSubmit").addEventListener("click",submitCreator);
document.getElementById("creatorImageViewerClose").addEventListener("click",closeCreatorImage);
creatorForgetGithub.addEventListener("click",clearPersistentGithubToken);
creatorPreviewList.addEventListener("click",e=>{
  const remove=e.target.closest("[data-creator-remove]");
  if(remove){
    e.preventDefault();e.stopPropagation();
    removeCreatorImage(creatorInputById(remove.dataset.creatorRemove),Number(remove.dataset.creatorIndex));
    return;
  }
  const view=e.target.closest("[data-creator-view]");
  if(view){
    openCreatorImage(creatorInputById(view.dataset.creatorView),Number(view.dataset.creatorIndex));
  }
});
creatorImageViewer.addEventListener("click",e=>{if(e.target===creatorImageViewer)closeCreatorImage();});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&creatorImageViewer.classList.contains("open"))closeCreatorImage();});
creatorModal.addEventListener("click",e=>{if(e.target===creatorModal)closeCreator();});
createAssetProfile.addEventListener("change",updateWeaponFamilyVisibility);
for(const input of [createPrimary,createViews,createDetails]){
  input.addEventListener("change",()=>{
    creatorPicked.set(input,acceptedCreatorImages(input.files).slice(0,creatorLimitFor(input)));
    updateCreatorPreview();
  });
  setupCreatorDrop(input);
}
updateWeaponFamilyVisibility();
updateCreatorGithubStatus();


document.getElementById("refresh").addEventListener("click",load);
document.getElementById("filters").addEventListener("click",e=>{
  const b=e.target.closest("button[data-filter]");if(!b)return;
  activeFilter=b.dataset.filter;
  document.querySelectorAll("#filters button").forEach(x=>x.classList.toggle("active",x===b));
  render();
});
load();
setInterval(load,30000);
