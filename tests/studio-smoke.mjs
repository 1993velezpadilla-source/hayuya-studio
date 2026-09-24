#!/usr/bin/env node
import { chromium } from "playwright";

const base=process.env.HAYUYA_SMOKE_URL||"http://127.0.0.1:4173";
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({
  viewport:{width:390,height:844},
  isMobile:true,
  hasTouch:true
});
const errors=[];
page.on("pageerror",e=>errors.push("pageerror: "+(e.stack||e.message)));
page.on("console",msg=>{if(msg.type()==="error")errors.push("console: "+msg.text());});

try{
  await page.goto(base,{waitUntil:"domcontentloaded",timeout:30000});
  await page.waitForSelector("#jobs .job",{timeout:30000});
  const target=page.locator("#jobs .job").filter({hasText:"Zombitest1"}).first();
  const pickedZombitest=(await target.count())>0;
  if(pickedZombitest){
    await target.click();
  }else{
    await page.locator("#jobs .job").first().click();
  }
  await page.waitForSelector("#viewerModal.open",{timeout:15000});
  if(pickedZombitest){
    await page.waitForFunction(()=>{
      const t=document.querySelector("#viewerQaOverlay")?.textContent||"";
      return /RIG QA BLOCKED|MODEL \+ RIG QA PASS|QA REJECTED/i.test(t);
    },null,{timeout:15000});
    const gateText=(await page.locator("#viewerQaOverlay").textContent())||"";
    if(/QUALITY GATE\s*·\s*QA PASS/i.test(gateText)){
      throw new Error("legacy/unsafe rig is still advertised as generic QA PASS: "+gateText);
    }
  }

  const viewerGeometry=await page.evaluate(()=>{
    const pick=id=>{
      const el=document.querySelector(id);
      if(!el)return null;
      const r=el.getBoundingClientRect();
      const s=getComputedStyle(el);
      return {x:r.x,y:r.y,width:r.width,height:r.height,top:r.top,bottom:r.bottom,left:r.left,right:r.right,position:s.position,zIndex:s.zIndex,display:s.display,pointerEvents:s.pointerEvents};
    };
    const b=document.querySelector("#viewerMotion");
    const r=b&&b.getBoundingClientRect();
    const stack=r?[...document.elementsFromPoint(r.left+r.width/2,r.top+r.height/2)].slice(0,8).map(el=>({tag:el.tagName,id:el.id,cls:el.className&&String(el.className)})):[];
    return {
      viewport:{w:innerWidth,h:innerHeight},
      sheet:pick(".viewer-sheet"),
      content:pick(".viewer-content"),
      stage:pick(".viewer-stage"),
      model:pick("#modelViewer"),
      actions:pick(".viewer-actions-v5"),
      motion:pick("#viewerMotion"),
      stack
    };
  });
  console.log("HAYUYA_VIEWER_GEOMETRY",JSON.stringify(viewerGeometry));

  const primaryButtons=await page.locator(".viewer-primary-dock button").count();
  if(primaryButtons!==4)throw new Error("expected 4 primary viewer buttons, got "+primaryButtons);

  if(!viewerGeometry.stack?.length || viewerGeometry.stack[0]?.id!=="viewerMotion"){
    throw new Error("viewer Motion button is not the top hit target: "+JSON.stringify(viewerGeometry.stack));
  }
  // Playwright's actionability helper scrolls absolutely-positioned bottom docks
  // even when they are already fully visible, which can move model-viewer over
  // the click during the test itself. We already verified the real hit-test
  // stack above, so dispatch the same click without synthetic scrolling.
  await page.locator("#viewerMotion").dispatchEvent("click");
  await page.waitForSelector("#editorModal.open",{timeout:15000});
  await page.waitForFunction(()=>document.querySelectorAll("#editorPreviewAnimation option").length>1,null,{timeout:15000});
  if(!await page.locator("#editorBottomDock").isVisible())throw new Error("bottom dock not visible on mobile");

  await page.locator('[data-studio-section="audio"]').first().dispatchEvent("click");
  await page.waitForTimeout(350);
  const audioOptions=await page.locator("#editorPreviewAnimation option").count();
  if(audioOptions<2)throw new Error("audio selector did not load local pools");
  await page.locator("#editorPreviewPlay").dispatchEvent("click");
  await page.waitForTimeout(500);
  const audioSrc=await page.locator("#editorQuickAudioPlayer").getAttribute("src");
  if(!audioSrc)throw new Error("audio preview did not set a source");
  await page.waitForFunction(()=>{
    const a=document.querySelector("#editorQuickAudioPlayer");
    return !!a && (a.readyState>=2 || !!a.error);
  },null,{timeout:12000});
  const audioState=await page.evaluate(()=>{
    const a=document.querySelector("#editorQuickAudioPlayer");
    return {
      readyState:a?.readyState??-1,
      networkState:a?.networkState??-1,
      error:a?.error?{code:a.error.code,message:a.error.message}:null,
      duration:Number.isFinite(a?.duration)?a.duration:null
    };
  });
  console.log("HAYUYA_AUDIO_PREVIEW",JSON.stringify(audioState));
  if(audioState.error)throw new Error("audio preview decode/load failed: "+JSON.stringify(audioState));
  if(audioState.readyState<2)throw new Error("audio preview never became playable: "+JSON.stringify(audioState));

  await page.locator('[data-studio-section="motion"]').first().dispatchEvent("click");
  await page.waitForTimeout(250);
  const fxOptions=await page.locator("#editorPreviewAnimation option").count();
  if(fxOptions<2)throw new Error("FX selector did not load");
  const fxBefore=await page.locator("#editorModelViewer").evaluate(el=>({orientation:el.orientation||"",autoRotate:el.hasAttribute("auto-rotate")}));
  await page.locator("#editorPreviewPlay").dispatchEvent("click");
  await page.waitForTimeout(500);
  const status=await page.locator("#editorPreviewStatus").textContent();
  if(!/FX|runtime|preview/i.test(status||""))throw new Error("FX preview did not produce visible status");
  const fxAfter=await page.locator("#editorModelViewer").evaluate(el=>({orientation:el.orientation||"",autoRotate:el.hasAttribute("auto-rotate")}));
  console.log("HAYUYA_FX_PREVIEW",JSON.stringify({before:fxBefore,after:fxAfter,status}));
  if(/preview/i.test(status||"") && !fxAfter.autoRotate && fxAfter.orientation===fxBefore.orientation){
    throw new Error("FX claimed live preview but model state did not change");
  }

  await page.locator('[data-studio-section="zombie"]').first().dispatchEvent("click");
  await page.waitForTimeout(250);
  const fxClean=await page.locator("#editorModelViewer").evaluate(el=>({orientation:el.orientation||"",autoRotate:el.hasAttribute("auto-rotate")}));
  if(fxClean.autoRotate)throw new Error("FX auto-rotate leaked into another editor category");
  const groups=await page.locator("#editorPreviewAnimation optgroup").count();
  if(groups<2)throw new Error("zombie motions are not grouped");

  await page.locator("#editorClose").dispatchEvent("click");
  if(await page.locator("#editorModal").getAttribute("aria-hidden")!=="true")throw new Error("editor did not close cleanly");
}finally{
  await browser.close();
}
if(errors.length){
  console.error(errors.join("\n"));
  process.exit(1);
}
console.log("HAYUYA_STUDIO_SMOKE_PASS");
