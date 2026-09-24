#!/usr/bin/env node
import fs from "node:fs";

const html=fs.readFileSync("index.html","utf8");
const js=fs.readFileSync("hub.js","utf8");
const css=fs.readFileSync("hub.css","utf8");
const errors=[];

const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
const idSet=new Set(ids);
const duplicates=[...new Set(ids.filter((id,i)=>ids.indexOf(id)!==i))];
if(duplicates.length)errors.push("duplicate DOM ids: "+duplicates.join(", "));

const refs=[...js.matchAll(/getElementById\("([^"]+)"\)/g)].map(m=>m[1]);
const missing=[...new Set(refs.filter(id=>!idSet.has(id)))];
if(missing.length)errors.push("missing getElementById targets: "+missing.join(", "));

const direct=[...js.matchAll(/document\.getElementById\("([^"]+)"\)\.addEventListener/g)].map(m=>m[1]);
const directMissing=[...new Set(direct.filter(id=>!idSet.has(id)))];
if(directMissing.length)errors.push("missing direct event targets: "+directMissing.join(", "));

if(/\.play\(\)\.catch\(\(\)=>\{\}\)/.test(js))errors.push("silent media playback failure handler found");
if(!js.includes("safeRigPreview"))errors.push("safeRigPreview guard missing");
if(!js.includes("safeAnimationBank"))errors.push("safeAnimationBank guard missing");
if(!js.includes("handleQuickAudioError"))errors.push("audio fallback handler missing");
if(!js.includes("stopFxPreview"))errors.push("FX cleanup handler missing");
if(!html.includes('id="editorBottomDock"'))errors.push("mobile editor dock missing");
if(!html.includes('class="viewer-primary-dock"'))errors.push("compact viewer dock missing");

const important=(css.match(/!important/g)||[]).length;
if(important>25)errors.push("CSS specificity regression: "+important+" !important rules");
const mobileBlocks=(css.match(/@media\(max-width:680px\)/g)||[]).length;
if(mobileBlocks>9)errors.push("too many mobile override blocks: "+mobileBlocks);

const result={
  html_ids:ids.length,
  js_dom_refs:refs.length,
  css_important_rules:important,
  mobile_media_blocks:mobileBlocks,
  errors
};
console.log(JSON.stringify(result,null,2));
if(errors.length)process.exit(1);
