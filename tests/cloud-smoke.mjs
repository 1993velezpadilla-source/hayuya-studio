import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs";
const browser=await chromium.launch({headless:true});
try {
 const page=await browser.newPage({viewport:{width:393,height:852}});
 await page.route("https://**/*",r=>r.fulfill({status:200,contentType:"text/html",body:"<html><body>Intercepted provider fixture</body></html>"}));
 await page.goto("http://127.0.0.1:4173/");
 const choices=page.locator("button[data-engine]");
 assert.equal(await choices.count(),3);
 assert.equal(await page.locator('[data-engine="hunyuan2"]').getAttribute("aria-pressed"),"true");
 assert.equal(await page.locator("iframe").count(),1);
 for(const [id,url,space] of [["triposg","https://vast-ai-triposg.hf.space","https://huggingface.co/spaces/VAST-AI/TripoSG"],["hunyuan2","https://tencent-hunyuan3d-2.hf.space","https://huggingface.co/spaces/tencent/Hunyuan3D-2"],["mini","https://frogleo-image-to-3d.hf.space","https://huggingface.co/spaces/frogleo/Image-to-3D"],["triposg","https://vast-ai-triposg.hf.space","https://huggingface.co/spaces/VAST-AI/TripoSG"]]){
  await page.locator('[data-engine="'+id+'"]').click();
  assert.equal(await page.locator("iframe").count(),1);
  assert.equal(await page.locator("iframe").getAttribute("src"),url);
  assert.equal(await page.locator("#direct").getAttribute("href"),space);
  assert.equal(await page.locator('[aria-pressed="true"]').count(),1);
 }
 assert.ok(fs.existsSync("legacy-studio.html"));
 assert.equal(JSON.parse(fs.readFileSync("engines.json","utf8")).engines.length,3);
 console.log("CLOUD UI PASS (provider calls mocked; no GPU inference)");
} finally {await browser.close();}
