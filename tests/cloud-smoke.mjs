import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs";
const browser=await chromium.launch({headless:true});
try {
 const page=await browser.newPage({viewport:{width:393,height:852}});
 const requested=[];
 await page.route("https://**/*",r=>{requested.push(r.request().url());return r.fulfill({status:200,contentType:"text/html",body:"<html><body>Intercepted provider fixture</body></html>"});});
 await page.goto("http://127.0.0.1:4173/");
 const choices=page.locator("button[data-engine]");
 assert.equal(await choices.count(),2);
 assert.deepEqual(await choices.evaluateAll(b=>b.map(x=>x.dataset.engine)),["hunyuan2","mini"]);
 assert.equal(await page.locator('[data-engine="hunyuan2"]').getAttribute("aria-pressed"),"true");
 assert.equal(await page.locator("iframe").count(),1);
 for(const [id,url,space] of [["hunyuan2","https://tencent-hunyuan3d-2.hf.space","https://huggingface.co/spaces/tencent/Hunyuan3D-2"],["mini","https://frogleo-image-to-3d.hf.space","https://huggingface.co/spaces/frogleo/Image-to-3D"],["hunyuan2","https://tencent-hunyuan3d-2.hf.space","https://huggingface.co/spaces/tencent/Hunyuan3D-2"]]){
  await page.locator('[data-engine="'+id+'"]').click();
  assert.equal(await page.locator("iframe").count(),1);
  assert.equal(await page.locator("iframe").getAttribute("src"),url);
  assert.equal(await page.locator("#direct").getAttribute("href"),space);
  assert.equal(await page.locator('[aria-pressed="true"]').count(),1);
 }
 await page.evaluate(()=>selectEngine("triposg"));
 assert.equal(await page.locator("iframe").getAttribute("src"),"https://tencent-hunyuan3d-2.hf.space");
 assert.ok(!requested.some(x=>x.includes("triposg")));
 assert.ok(fs.existsSync("legacy-studio.html"));
 const manifest=JSON.parse(fs.readFileSync("engines.json","utf8"));
 assert.deepEqual(manifest.engines.filter(e=>e.visible&&e.enabled).map(e=>e.id),["hunyuan2","mini"]);
 assert.equal(manifest.engines.find(e=>e.id==="triposg").enabled,false);
 console.log("TWO ENGINE UI PASS; disabled TripoSG cannot be selected; provider requests mocked");
} finally {await browser.close();}
