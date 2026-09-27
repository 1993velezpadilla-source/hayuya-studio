import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";

const target = process.env.TRIPO_MODEL_URL;
const outDir = process.env.AUDIT_OUT || "public-audit-output";
if (!target) throw new Error("TRIPO_MODEL_URL is required");

const start = Date.now();
const events = [];
const jsonBodies = [];
const jsSignals = [];
const wsEvents = [];

function rel() { return Date.now() - start; }
function sha256(s) { return createHash("sha256").update(s).digest("hex"); }
function safeUrl(input) {
  try {
    const u = new URL(input);
    return u.origin + u.pathname;
  } catch { return String(input).slice(0, 500); }
}
function redact(value) {
  const secret = /(authorization|cookie|token|secret|password|api[_-]?key|session|email)/i;
  if (Array.isArray(value)) return value.slice(0, 100).map(redact);
  if (value && typeof value === "object") {
    const o = {};
    for (const [k,v] of Object.entries(value)) o[k] = secret.test(k) ? "[REDACTED]" : redact(v);
    return o;
  }
  if (typeof value === "string") return value.length > 20000 ? value.slice(0,20000)+"…[TRUNCATED]" : value;
  return value;
}

await mkdir(outDir, { recursive: true });
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  locale: "es-ES",
  viewport: { width: 1440, height: 1200 }
});
const page = await context.newPage();

page.on("request", req => {
  events.push({
    t: rel(), kind: "request", method: req.method(),
    type: req.resourceType(), url: safeUrl(req.url())
  });
});
page.on("response", async res => {
  const req = res.request();
  const headers = await res.allHeaders().catch(()=>({}));
  const mime = headers["content-type"] || "";
  events.push({
    t: rel(), kind: "response", status: res.status(),
    type: req.resourceType(), url: safeUrl(res.url()), mime,
    bytes: Number(headers["content-length"] || 0) || null
  });

  if (/application\/json|text\/json/i.test(mime)) {
    try {
      const text = await res.text();
      if (Buffer.byteLength(text) <= 300000) {
        let body;
        try { body = redact(JSON.parse(text)); } catch { body = text.slice(0,300000); }
        jsonBodies.push({ t: rel(), url: safeUrl(res.url()), status: res.status(), body });
      }
    } catch {}
  }

  if (/javascript|ecmascript/i.test(mime) && jsSignals.length < 80) {
    try {
      const text = await res.text();
      const terms = /(generate|generation|task[_-]?id|model[_-]?id|texture|mesh|geometry|rig|export|download|websocket)/ig;
      let m, n = 0;
      while ((m = terms.exec(text)) && n < 8) {
        const a = Math.max(0, m.index - 140), b = Math.min(text.length, m.index + 220);
        jsSignals.push({
          url: safeUrl(res.url()),
          sha256: sha256(text),
          keyword: m[0],
          snippet: text.slice(a,b).replace(/\s+/g," ")
        });
        n++;
      }
    } catch {}
  }
});
page.on("console", msg => events.push({ t: rel(), kind: "console", level: msg.type(), text: msg.text().slice(0,1000) }));
page.on("pageerror", err => events.push({ t: rel(), kind: "pageerror", text: String(err).slice(0,1500) }));
page.on("websocket", ws => {
  const base = { t: rel(), url: safeUrl(ws.url()) };
  wsEvents.push({ ...base, kind: "created" });
  ws.on("framesent", e => wsEvents.push({ t: rel(), kind:"sent", url:safeUrl(ws.url()), bytes: Buffer.byteLength(String(e.payload || "")) }));
  ws.on("framereceived", e => wsEvents.push({ t: rel(), kind:"received", url:safeUrl(ws.url()), bytes: Buffer.byteLength(String(e.payload || "")) }));
  ws.on("close", () => wsEvents.push({ t: rel(), kind:"closed", url:safeUrl(ws.url()) }));
});

let navError = null;
try {
  await page.goto(target, { waitUntil: "domcontentloaded", timeout: 90000 });
  await page.waitForTimeout(25000);
} catch (e) {
  navError = String(e);
}

await page.screenshot({ path: `${outDir}/page.png`, fullPage: true }).catch(()=>{});

const snapshot = await page.evaluate(() => {
  const text = document.body?.innerText || "";
  const next = document.querySelector("#__NEXT_DATA__")?.textContent || null;
  const ld = [...document.querySelectorAll('script[type="application/ld+json"]')].map(x => x.textContent);
  const resources = performance.getEntriesByType("resource").map(x => ({
    name: x.name,
    initiatorType: x.initiatorType,
    duration: x.duration,
    transferSize: x.transferSize,
    encodedBodySize: x.encodedBodySize
  }));
  const buttons = [...document.querySelectorAll("button,[role=button],a")].slice(0,250).map(el => ({
    tag: el.tagName,
    text: (el.innerText || el.getAttribute("aria-label") || "").trim().slice(0,160),
    href: el.href || null
  }));
  return {
    title: document.title,
    url: location.href,
    text: text.slice(0,120000),
    nextData: next,
    jsonLd: ld,
    resources,
    buttons
  };
});

let nextData = null;
if (snapshot.nextData) {
  try { nextData = redact(JSON.parse(snapshot.nextData)); }
  catch { nextData = snapshot.nextData.slice(0,200000); }
}

const report = {
  target,
  finalUrl: snapshot.url,
  title: snapshot.title,
  navError,
  capturedAt: new Date().toISOString(),
  durationMs: rel(),
  bodyText: snapshot.text,
  buttons: snapshot.buttons.map(x => ({...x, href: x.href ? safeUrl(x.href) : null})),
  nextData,
  jsonLd: snapshot.jsonLd,
  resources: snapshot.resources.map(x => ({...x, name:safeUrl(x.name)})),
  network: events,
  jsonResponses: jsonBodies,
  javascriptSignals: jsSignals,
  websockets: wsEvents
};

await writeFile(`${outDir}/audit.json`, JSON.stringify(report, null, 2));
await writeFile(`${outDir}/body.txt`, snapshot.text);
await browser.close();

const stats = snapshot.text.match(/(?:Caras|Faces)\s*([\d,.]+)[\s\S]{0,120}?(?:V[eé]rtices|Vertices)\s*([\d,.]+)/i);
console.log("PUBLIC_TRIPO_AUDIT_COMPLETE");
console.log("title=", snapshot.title);
console.log("finalUrl=", snapshot.url);
if (stats) console.log("visible_stats_faces=", stats[1], "vertices=", stats[2]);
console.log("requests=", events.filter(x=>x.kind==="request").length);
console.log("json_responses=", jsonBodies.length);
console.log("js_signals=", jsSignals.length);
console.log("websocket_events=", wsEvents.length);
