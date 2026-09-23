const REPO="1993velezpadilla-source/config-old-3";
const WORKFLOW="hayuya-queue.yml";
const BRANCH="art/hayuya-monster-v1";
const ACTIONS_API=`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/runs?branch=${encodeURIComponent(BRANCH)}&per_page=40`;
const HUB_API=`https://api.github.com/repos/${REPO}/issues/55/comments?per_page=100`;
const MODEL_ROOT=`https://raw.githubusercontent.com/${REPO}/refs/heads/${BRANCH}/hayuya/models`;

let jobs=[];
let activeFilter="all";
let activeJob=null;

function parseTitle(run){
  let text=(run.display_title||"").replace(/^HAYUYA\s*•\s*/i,"").trim();
  const match=text.match(/^HAYUYA_JOB\s+(.+?)\s*::\s*([^:]+?)\s*::\s*(.+)$/i);
  if(match) return {owner:match[1].trim(),jobId:match[2].trim(),title:match[3].trim()};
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
  const m=body.match(/(?:🟡|🟢|✅|❌)?\s*\*\*(WAITING|RUNNING|DONE|FAILED)\*\*\s*—\s*\*\*(.+?)\*\*\s*\/\s*`([A-Za-z0-9._-]+)`\s*—\s*([^\n]+)/i);
  if(!m) return null;
  const reasonMatch=body.match(/\n\s*Reason:\s*([^\n]+)/i);
  return {
    state:m[1].toLowerCase(),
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
function modelUrlFor(job){
  return `${MODEL_ROOT}/${encodeURIComponent(job.jobId)}/model.glb`;
}
function render(){
  const list=document.getElementById("jobs");
  const counts={running:0,waiting:0,done:0,failed:0};
  jobs.forEach(j=>counts[j.state]++);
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
        <span>${j.state==="done"?"Tap → 3D Preview":age(j.createdAt)}</span>
      </div>
    </button>`).join(""):`<div class="empty">No hay trabajos en esta vista.</div>`;
}
async function fetchJson(url){
  const res=await fetch(url,{headers:{"Accept":"application/vnd.github+json"},cache:"no-store"});
  if(!res.ok) throw new Error(`GitHub API ${res.status}`);
  return res.json();
}
async function load(){
  const btn=document.getElementById("refresh");
  btn.disabled=true;
  try{
    const [actionResult,hubResult]=await Promise.allSettled([fetchJson(ACTIONS_API),fetchJson(HUB_API)]);
    const byId=new Map();

    if(actionResult.status==="fulfilled"){
      (actionResult.value.workflow_runs||[])
        .filter(r=>(r.event==="push"||r.event==="workflow_dispatch") && /HAYUYA_JOB/i.test(r.display_title||""))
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
    jobs=[...byId.values()].sort((a,b)=>new Date(b.createdAt)-new Date(a.createdAt));
    document.getElementById("updated").textContent="Updated "+new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});
    render();
  }catch(err){
    document.getElementById("jobs").innerHTML=`<div class="empty">No pude leer GitHub ahora mismo: ${esc(err.message)}</div>`;
  }finally{btn.disabled=false}
}

const modal=document.getElementById("viewerModal");
const viewer=document.getElementById("modelViewer");
const loading=document.getElementById("viewerLoading");
const errorBox=document.getElementById("viewerError");
const download=document.getElementById("viewerDownload");

function openViewer(job){
  if(job.state!=="done") return;
  activeJob=job;
  const url=modelUrlFor(job);
  document.getElementById("viewerTitle").textContent=job.title;
  document.getElementById("viewerJobId").textContent=job.jobId;
  loading.hidden=false;
  errorBox.hidden=true;
  viewer.removeAttribute("src");
  viewer.src=url;
  download.href=url;
  download.download=`${job.jobId}.glb`;
  modal.classList.add("open");
  modal.setAttribute("aria-hidden","false");
  document.body.classList.add("modal-open");
}
function closeViewer(){
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden","true");
  document.body.classList.remove("modal-open");
  viewer.removeAttribute("src");
  activeJob=null;
}
viewer.addEventListener("load",()=>{loading.hidden=true;errorBox.hidden=true;});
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

document.getElementById("viewerReset").addEventListener("click",()=>{
  viewer.cameraOrbit="auto auto auto";
  viewer.cameraTarget="auto auto auto";
  if(typeof viewer.jumpCameraToGoal==="function") viewer.jumpCameraToGoal();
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

document.getElementById("refresh").addEventListener("click",load);
document.getElementById("filters").addEventListener("click",e=>{
  const b=e.target.closest("button[data-filter]");if(!b)return;
  activeFilter=b.dataset.filter;
  document.querySelectorAll("#filters button").forEach(x=>x.classList.toggle("active",x===b));
  render();
});
load();
setInterval(load,30000);
