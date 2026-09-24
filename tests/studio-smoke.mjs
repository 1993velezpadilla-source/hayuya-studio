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
page.on("pageerror",e=>errors.push("pageerror: "+e.message));
page.on("console",msg=>{if(msg.type()==="error")errors.push("console: "+msg.text());});

try{
  await page.goto(base,{waitUntil:"domcontentloaded",timeout:30000});
  await page.waitForSelector("#jobs .job",{timeout:30000});
  const target=page.locator("#jobs .job").filter({hasText:"Zombitest1"}).first();
  if(await target.count()){
    await target.click();
  }else{
    await page.locator("#jobs .job").first().click();
  }
  await page.waitForSelector("#viewerModal.open",{timeout:15000});

  const primaryButtons=await page.locator(".viewer-primary-dock button").count();
  if(primaryButtons!==4)throw new Error("expected 4 primary viewer buttons, got "+primaryButtons);

  await page.locator("#viewerMotion").click();
  await page.waitForSelector("#editorModal.open",{timeout:15000});
  await page.waitForSelector("#editorPreviewAnimation option",{timeout:15000});
  if(!await page.locator("#editorBottomDock").isVisible())throw new Error("bottom dock not visible on mobile");

  await page.locator('[data-studio-section="audio"]').first().click();
  await page.waitForTimeout(350);
  const audioOptions=await page.locator("#editorPreviewAnimation option").count();
  if(audioOptions<2)throw new Error("audio selector did not load local pools");
  await page.locator("#editorPreviewPlay").click();
  await page.waitForTimeout(500);
  const audioSrc=await page.locator("#editorQuickAudioPlayer").getAttribute("src");
  if(!audioSrc)throw new Error("audio preview did not set a source");

  await page.locator('[data-studio-section="motion"]').first().click();
  await page.waitForTimeout(250);
  const fxOptions=await page.locator("#editorPreviewAnimation option").count();
  if(fxOptions<2)throw new Error("FX selector did not load");
  await page.locator("#editorPreviewPlay").click();
  await page.waitForTimeout(250);
  const status=await page.locator("#editorPreviewStatus").textContent();
  if(!/FX|runtime|preview/i.test(status||""))throw new Error("FX preview did not produce visible status");

  await page.locator('[data-studio-section="zombie"]').first().click();
  await page.waitForTimeout(250);
  const groups=await page.locator("#editorPreviewAnimation optgroup").count();
  if(groups<2)throw new Error("zombie motions are not grouped");

  await page.locator("#editorClose").click();
  if(await page.locator("#editorModal").getAttribute("aria-hidden")!=="true")throw new Error("editor did not close cleanly");
}finally{
  await browser.close();
}
if(errors.length){
  console.error(errors.join("\n"));
  process.exit(1);
}
console.log("HAYUYA_STUDIO_SMOKE_PASS");
