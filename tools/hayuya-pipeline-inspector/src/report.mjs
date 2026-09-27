#!/usr/bin/env node
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { resolve, dirname, basename, extname, join } from "node:path";

const inputPath = process.argv[2] ? resolve(process.argv[2]) : null;
if (!inputPath) {
  console.error("Usage: npm run report -- captures/tripo-<timestamp>.jsonl");
  process.exit(1);
}

function shortUrl(url = "", max = 120) {
  return url.length <= max ? url : url.slice(0, max - 1) + "…";
}

function hostFor(url = "") {
  try { return new URL(url).host; } catch { return ""; }
}

function phaseFor(row) {
  const s = [row.url, row.postData, row.mimeType].filter(Boolean).join(" ").toLowerCase();
  const rules = [
    ["upload/input", /(upload|presign|image|input|source|media)/],
    ["generation", /(generate|generation|prompt|image[-_]?to[-_]?3d|text[-_]?to[-_]?3d)/],
    ["task/job", /(task|job|queue|submit|workflow|pipeline)/],
    ["status/poll", /(status|progress|poll|result|history)/],
    ["shape/mesh", /(mesh|shape|geometry|reconstruct|surface|voxel|pointcloud|point_cloud)/],
    ["retopology", /(retopo|topology|simplif|decimat|lowpoly|low_poly)/],
    ["texture/material", /(texture|material|pbr|albedo|normal|roughness|metallic|uv)/],
    ["rig/animation", /(rig|skeleton|bone|animation|animate)/],
    ["asset/model", /(asset|model|glb|gltf|fbx|obj|download|preview)/]
  ];
  for (const [label, re] of rules) if (re.test(s)) return label;
  return "other";
}

function extractIds(body) {
  if (!body || typeof body !== "string") return [];
  let value;
  try { value = JSON.parse(body); } catch { return []; }

  const found = [];
  const walk = (v, path = "", depth = 0) => {
    if (depth > 8 || found.length > 100) return;
    if (Array.isArray(v)) {
      v.slice(0, 50).forEach((x, i) => walk(x, `${path}[${i}]`, depth + 1));
      return;
    }
    if (!v || typeof v !== "object") return;

    for (const [k, x] of Object.entries(v)) {
      const next = path ? `${path}.${k}` : k;
      if (/(^|_)(id|uuid|task|job|model|asset|file|request|generation)(_|$)/i.test(k) &&
          (typeof x === "string" || typeof x === "number")) {
        const token = String(x);
        if (token.length >= 4 && token !== "[REDACTED]") {
          found.push({ path: next, token });
        }
      }
      walk(x, next, depth + 1);
    }
  };

  walk(value);
  return found;
}

const raw = await readFile(inputPath, "utf8");
const events = raw.split(/\r?\n/).filter(Boolean).map((line) => JSON.parse(line));

const starts = new Map();
const headers = new Map();
const ends = new Map();
const markers = [];
const workerStarts = new Map();
const workerHeaders = new Map();
const workerEnds = new Map();
const scriptEvents = [];

for (const e of events) {
  if (e.type === "request.start") starts.set(e.data.requestId, e);
  else if (e.type === "response.headers") headers.set(e.data.requestId, e);
  else if (e.type === "request.end") ends.set(e.data.requestId, e);
  else if (e.type === "page.marker" || e.type === "user.mark") markers.push(e);
  else if (e.type === "worker.request.start") {
    const key = `${e.data.sessionId}:${e.data.params?.requestId}`;
    workerStarts.set(key, e);
  } else if (e.type === "worker.response.headers") {
    const key = `${e.data.sessionId}:${e.data.params?.requestId}`;
    workerHeaders.set(key, e);
  } else if (e.type === "worker.request.end") {
    const key = `${e.data.sessionId}:${e.data.params?.requestId}`;
    workerEnds.set(key, e);
  }
  if (e.type === "script.parsed" || e.type === "worker.script.parsed") scriptEvents.push(e);
}

const rows = [...starts.values()].map((e) => {
  const id = e.data.requestId;
  const h = headers.get(id);
  const end = ends.get(id);
  const callsite = e.data.callsites?.[0] || e.data.initiatorFrames?.[0] || null;
  const row = {
    seq: e.seq,
    relMs: e.relMs,
    requestId: id,
    method: e.data.method,
    url: e.data.url,
    host: hostFor(e.data.url),
    status: h?.data?.status,
    mimeType: h?.data?.mimeType,
    postData: e.data.postData,
    responseBody: end?.data?.body,
    callsite
  };
  row.phase = phaseFor(row);
  return row;
}).sort((a, b) => a.seq - b.seq);

const workerRows = [...workerStarts.entries()].map(([key, e]) => {
  const h = workerHeaders.get(key);
  const end = workerEnds.get(key);
  const p = e.data.params || {};
  const row = {
    seq: e.seq,
    relMs: e.relMs,
    sessionId: e.data.sessionId,
    targetType: e.data.targetType,
    targetUrl: e.data.targetUrl,
    requestId: p.requestId,
    method: p.method,
    url: p.url,
    host: hostFor(p.url),
    status: h?.data?.params?.status,
    mimeType: h?.data?.params?.mimeType,
    postData: p.postData,
    bytes: end?.data?.params?.encodedDataLength,
    initiator: p.initiator
  };
  row.phase = phaseFor(row);
  return row;
}).sort((a, b) => a.seq - b.seq);

const nodes = [];
const edges = [];

for (const marker of markers) {
  nodes.push({
    id: `event:${marker.seq}`,
    kind: "marker",
    label: marker.data?.label || marker.data?.text || marker.data?.kind || marker.type,
    relMs: marker.relMs
  });
}

for (const row of rows) {
  const reqId = `request:${row.requestId}`;
  nodes.push({
    id: reqId,
    kind: "request",
    phase: row.phase,
    label: `${row.method || ""} ${shortUrl(row.url, 100)}`,
    relMs: row.relMs
  });

  if (row.callsite) {
    const scriptId = `script:${row.callsite.scriptId || row.callsite.url || "unknown"}:${row.callsite.lineNumber ?? 0}`;
    if (!nodes.some((n) => n.id === scriptId)) {
      nodes.push({
        id: scriptId,
        kind: "script-callsite",
        label: `${row.callsite.functionName || "(anonymous)"} @ ${shortUrl(row.callsite.url || "", 80)}:${Number(row.callsite.lineNumber ?? 0) + 1}`
      });
    }
    edges.push({ from: scriptId, to: reqId, reason: "CDP initiator stack" });
  }

  if (row.status != null) {
    const resId = `response:${row.requestId}`;
    nodes.push({
      id: resId,
      kind: "response",
      label: `${row.status} ${row.mimeType || ""}`
    });
    edges.push({ from: reqId, to: resId, reason: "network response" });
  }
}

const generateMarkers = markers.filter((m) =>
  JSON.stringify(m.data || {}).toLowerCase().includes("generate")
);

for (const marker of generateMarkers) {
  const until = marker.relMs + 3500;
  for (const row of rows.filter((r) => r.relMs >= marker.relMs && r.relMs <= until).slice(0, 30)) {
    edges.push({
      from: `event:${marker.seq}`,
      to: `request:${row.requestId}`,
      reason: "request began within 3.5s of Generate"
    });
  }
}

const produced = [];
for (const row of rows) {
  for (const item of extractIds(row.responseBody)) {
    produced.push({ ...item, producer: row.requestId, seq: row.seq });
  }
}

for (const p of produced) {
  for (const row of rows) {
    if (row.seq <= p.seq) continue;
    const haystack = `${row.url || ""}\n${row.postData || ""}`;
    if (haystack.includes(p.token)) {
      edges.push({
        from: `response:${p.producer}`,
        to: `request:${row.requestId}`,
        reason: `response value ${p.path} reused by later request`
      });
    }
  }
}

const seen = new Set();
const uniqueEdges = edges.filter((edge) => {
  const key = `${edge.from}|${edge.to}|${edge.reason}`;
  if (seen.has(key)) return false;
  seen.add(key);
  return true;
});

const graph = {
  generatedAt: new Date().toISOString(),
  source: basename(inputPath),
  summary: {
    events: events.length,
    requests: rows.length,
    workerRequests: workerRows.length,
    hosts: [...new Set(rows.map((r) => r.host).filter(Boolean))].length,
    generateMarkers: generateMarkers.length,
    causalEdges: uniqueEdges.length
  },
  nodes,
  edges: uniqueEdges
};

const base = basename(inputPath, extname(inputPath));
const outDir = dirname(inputPath);
await mkdir(outDir, { recursive: true });

const graphPath = join(outDir, `${base}.graph.json`);
const reportPath = join(outDir, `${base}.report.md`);

await writeFile(graphPath, JSON.stringify(graph, null, 2) + "\n");

const lines = [];
lines.push("# Hayuya Pipeline Inspector Report", "");
lines.push(`Source: \`${basename(inputPath)}\``, "");
lines.push("## Capture summary", "");
lines.push(`- Events: **${events.length}**`);
lines.push(`- Page network requests: **${rows.length}**`);
lines.push(`- Worker/service-worker requests: **${workerRows.length}**`);
lines.push(`- Hosts contacted: **${graph.summary.hosts}**`);
lines.push(`- Generate markers found: **${generateMarkers.length}**`);
lines.push(`- Causal edges: **${uniqueEdges.length}**`, "");

lines.push("## Network timeline", "");
lines.push("| +ms | Phase | Method | Status | Host | Request | Initiating JS |");
lines.push("| ---: | --- | --- | ---: | --- | --- | --- |");
for (const row of rows) {
  const cs = row.callsite
    ? `${row.callsite.functionName || "(anonymous)"} @ ${shortUrl(row.callsite.url || "", 45)}:${Number(row.callsite.lineNumber ?? 0) + 1}`
    : "";
  const safe = (x) => String(x ?? "").replaceAll("|", "\\|").replaceAll("\n", " ");
  lines.push(`| ${row.relMs} | ${safe(row.phase)} | ${safe(row.method)} | ${safe(row.status)} | ${safe(row.host)} | ${safe(shortUrl(row.url, 85))} | ${safe(cs)} |`);
}

if (workerRows.length) {
  lines.push("", "## Worker / Service Worker network timeline", "");
  lines.push("| +ms | Target | Phase | Method | Status | Host | Request |");
  lines.push("| ---: | --- | --- | --- | ---: | --- | --- |");
  for (const row of workerRows) {
    const safe = (x) => String(x ?? "").replaceAll("|", "\\|").replaceAll("\n", " ");
    lines.push(`| ${row.relMs} | ${safe(row.targetType)} | ${safe(row.phase)} | ${safe(row.method)} | ${safe(row.status)} | ${safe(row.host)} | ${safe(shortUrl(row.url, 95))} |`);
  }
}

if (scriptEvents.length) {
  lines.push("", "## Browser-visible script inventory", "");
  lines.push("| +ms | Context | Script | Source map |");
  lines.push("| ---: | --- | --- | --- |");
  for (const e of scriptEvents.slice(0, 500)) {
    const isWorker = e.type === "worker.script.parsed";
    const p = isWorker ? (e.data.params || {}) : e.data;
    const context = isWorker ? (e.data.targetType || "worker") : "page";
    const safe = (x) => String(x ?? "").replaceAll("|", "\\|").replaceAll("\n", " ");
    lines.push(`| ${e.relMs} | ${safe(context)} | ${safe(shortUrl(p.url || "(inline)", 90))} | ${safe(shortUrl(p.sourceMapURL || "", 90))} |`);
  }
}

lines.push("", "## Strong causal links", "");
for (const edge of uniqueEdges.slice(0, 200)) {
  lines.push(`- \`${edge.from}\` → \`${edge.to}\` — ${edge.reason}`);
}

const snippetRows = rows.filter((r) => r.callsite?.snippet);
if (snippetRows.length) {
  lines.push("", "## JavaScript callsites", "");
  for (const row of snippetRows.slice(0, 80)) {
    lines.push(`### +${row.relMs}ms — ${row.method} ${shortUrl(row.url, 110)}`, "");
    lines.push(`Function: \`${row.callsite.functionName || "(anonymous)"}\``);
    lines.push(`Script: \`${row.callsite.url || "(inline)"}\``);
    lines.push(`Location: line ${Number(row.callsite.lineNumber ?? 0) + 1}, column ${Number(row.callsite.columnNumber ?? 0) + 1}`, "");
    lines.push("~~~js", row.callsite.snippet, "~~~", "");
  }
}

lines.push(
  "",
  "## Interpretation boundary",
  "",
  "The report proves browser-visible JavaScript/network causality. Server-only implementation that Tripo never sends to the browser cannot be recovered as source code; those steps are labeled only from observable endpoints, status transitions, payloads and returned artifacts.",
  "",
  "Credential headers and obvious token/session fields are redacted before trace data is written."
);

await writeFile(reportPath, lines.join("\n") + "\n");

console.log(`Report: ${reportPath}`);
console.log(`Graph:  ${graphPath}`);
