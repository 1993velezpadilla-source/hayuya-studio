#!/usr/bin/env node
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { resolve, dirname, basename, extname, join } from "node:path";

const inputPath = process.argv[2] ? resolve(process.argv[2]) : null;
if (!inputPath) {
  console.error("Usage: npm run report -- captures/tripo-<timestamp>.jsonl");
  process.exit(1);
}

function phaseFor(request) {
  const haystack = [request.url, request.postData, JSON.stringify(request.headers || {})]
    .filter(Boolean).join(" ").toLowerCase();
  const rules = [
    ["upload/input", /(upload|presign|image|input|source|media)/],
    ["generation", /(generate|generation|prompt|image[-_]?to[-_]?3d|text[-_]?to[-_]?3d)/],
    ["task/job", /(task|job|queue|submit|workflow|pipeline)/],
    ["status/poll", /(status|progress|poll|result|history)/],
    ["shape/mesh", /(mesh|shape|geometry|reconstruct|surface|voxel|pointcloud|point_cloud)/],
    ["retopology", /(retopo|topology|simplif|decimat|lowpoly|low_poly)/],
    ["texture/material", /(texture|material|pbr|albedo|normal|roughness|metallic|uv)/],
    ["rig/animation", /(rig|skeleton|bone|animation|animate)/],
    ["asset/model", /(asset|model|glb|gltf|fbx|obj|download|preview!/],
    ["auth/account", /(auth|login|session|account|billing|credit|subscription)/]
  ];
  for (const [label, regex] of rules) if (regex.test(haystack)) return label;
  return "other";
}

function hostFor(url) {
  try { return new URL(url).host; } catch { return ""; }
}
function shortUrl(url, max = 130) {
  if (!url) return "";
  return url.length <= max ? url : url.slice(0, max - 1) + "...";
}
function esc(value) {
  return String(value ?? "").replaceAll("|", "\\|").replaceAll("\n", " ");
}
function extractCorrelators(body) {
  if (!body || typeof body !== "string") return [];
  let parsed;
  try { parsed = JSON.parse(body); } catch { return []; }
  const found = [];
  const walk = (value, path = "", depth = 0) => {
    if (depth > 8 || found.length > 100) return;
    if (Array.isArray(value)) {
      value.slice(0, 50).forEach((item, i) => walk(item, `${path}[${i}]`, depth + 1));
      return;
    }
    if (!value || typeof value !== "object") return;
    for (const [key, item] of Object.entries(value)) {
      const nextPath = path ? `${path}.${key}` : key;
      if (/(^|_)(id|uuid|task|job|model|asset|file|request|generation)(_|$)/i.test(key)) {
        if (typeof item === "string" || typeof item === "number") {
          const token = String(item);
          if (token.length >= 4 && token !== "[REDACTED]") found.push({ path: nextPath, token });
        }
      }
      walk(item, nextPath, depth + 1);
    }
  };
  walk(parsed);
  return found;
}

const raw = await readFile(inputPath, "utf8");
const events = raw.split(/\r\n/).filter(Boolean).map((line) => JSON.parse(line));
const requests = new Map(), responses = new Map(), completions = new Map(), markers = [];

for (const event of events) {
  if (event.type === "request.start") requests.set(event.data.requestId, { event, ...event.data });
  if (event.type === "response.headers") responses.set(event.data.requestId, { event, ...event.data });
  if (event.type === "request.end") completions.set(event.data.requestId, { event, ...event.data });
  if (event.type === "page.marker" || event.type === "user.mark") markers.push(event);
}

const rows = [...requests.values()].map((request) => {
  const response = responses.get(request.requestId);
  const completion = completions.get(request.requestId);
  const callsite = request.callsites?.[0] || request.initiatorFrames?.[0] || null;
  return {
    seq: request.event.seq,
    relMs: request.event.relMs,
    requestId: request.requestId,
    method: request.method,
    url: request.url,
    host: hostFor(request.url),
    phase: phaseFor(request),
    status: response?.status,
    mimeType: response?.mimeType,
    bytes: completion?.encodedDataLength ?? response?.encodedDataLength,
    postData: request.postData,
    callsite,
    body: completion?.body
  };
}).sort((a, b) => a.seq - b.seq);

const generateMarkers = markers.filter((event) =>
  JSON.stringify(event.data || {}).toLowerCase().includes("generate")
);

const edges = [], nodes = [];
for (const marker of markers) {
  nodes.push({
    id: `event:${marker.seq}`,
    kind: "marker",
    label: marker.data?.label || marker.data?.text || marker.data?.kind || marker.type,
    relMs: marker.relMs
  });
}

for (const row of rows) {
  nodes.push({
    id: `request:${row.requestId}`,
    kind: "request",
    label: `${row.method || ""} ${shortUrl(row.url, 100)}`,
    phase: row.phase,
    relMs: row.relMs
  });
  if (row.callsite) {
    const scriptKey = `script:${row.callsite.scriptId || row.callsite.url || "unknown"}:${row.callsite.lineNumber ?? 0}`;
    if (!nodes.some((node) => node.id === scriptKey)) {
      nodes.push({
        id: scriptKey,
        kind: "script-callsite",
        label: `${row.callsite.functionName || "(anonymous)"} @ ${shortUrl(row.callsite.url, 80)}:${Number(row.callsite.lineNumber ?? 0) + 1}`
      });
    }
    edges.push({ from: scriptKey, to: `request:${row.requestId}`, reason: "CDP initiator stack" });
  }
  if (row.status != null) {
    const responseId = `response:${row.requestId}`;
    nodes.push({
      id: responseId,
      kind: "response",
      label: `${row.status} ${row.mimeType || ""}`,
      relMs: completions.get(row.requestId)?.event?.relMs ?? responses.get(row.requestId)?.event?.relMs
    });
    edges.push({ from: `request:${row.requestId}`, to: responseId, reason: "network response" });
  }
}

for (const marker of generateMarkers) {
  const cutoff = marker.relMs + 3500;
  for (const row of rows.filter((r) => r.relMs >= marker.relMs && r.relMs <= cutoff).slice(0, 30)) {
    edges.push({
      from: `event:${marker.seq}`,
      to: `request:${row.requestId}`,
      reason: "request began within 3.5s of Generate marker"
    });
  }
}

const producedTokens = [];
for (const row of rows) {
  for (const item of extractCorrelators(row.body)) {
    producedTokens.push({ producer: row.requestId, token: item.token, path: item.path, seq: row.seq });
  }
}
for (const produced of producedTokens) {
  for (const row of rows) {
    if (row.seq <= produced.seq) continue;
    const text = `${row.url || ""}\n${row.postData || ""}`;
    if (text.includes(produced.token)) {
      edges.push({
        from: `response:${produced.producer}`,
        to: `request:${row.requestId}`,
        reason: `response value ${produced.path} reused by later request`
      });
    }
  }
}

const seen = new Set();
const uniqueEdges = edges.filter((edge) => {
  const key = `${edge.from}|${edge.to}||${edge.reason}`;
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
    hosts: [...new Set(rows.map((row) => row.host).filter(Boolean))].length,
    generateMarkers: generateMarkers.length,
    causalEdges: uniqueEdges.length
  },
  nodes,
  edges: uniqueEdges
};

const base = basename(inputPath, extname(inputPath));
const outDir = dirname(inputPath);
const graphPath = join(outDir, `${base}.graph.json`);
const reportPath = join(outDir, `${base}.report.md`);
await mkdir(outDir, { recursive: true });
await writeFile(graphPath, JSON.stringify(graph, null, 2) + "\n");

const phaseCounts = new Map();
for (const row of rows) phaseCounts.set(row.phase, (phaseCounts.get(row.phase) || 0) + 1);

let md = `# Hayuya Pipeline Inspector Report

Source: \`${basename(inputPath)}\`

## Capture summary

- Events: **${events.length}**
- Network requests: **${rows.length}**
- Hosts contacted: **${graph.summary.hosts}**
- Generate markers found: **${generateMarkers.length}**
- Causal edges inferred: **${uniqueEdges.length}**

## Phase distribution

`;
for (const [phase, count] of [...phaseCounts.entries()].sort((a, b) => b[1] - a[1])) {
  md += `- ${phase}: ${count}\nP;
}

md += `
## Network timeline

| +ms | Phase | Method | Status | Host | Request | Initiating JS |
| ---: | --- | --- | ---: | --- | --- | --- |
`;
for (const row of rows) {
  const callsite = row.callsite
    ? `${row.callsite.functionName || "(anonymous)"} @ ${shortUrl(row.callsite.url, 55)}:${Number(row.callsite.lineNumber ?? 0) + 1}`
    : "";
  md += `| ${row.relMs} | ${esc(row.phase)} | ${esc(row.method)} | ${esc(row.status ?? "")} | ${esc(row.host)} | ${esc(shortUrl(row.url, 90))} | ${esc(callsite)} |\n`;
}

md += `
## Generate anchors

`;
if (!generateMarkers.length) {
  md += "No Generate marker was detected. Use the visible Generate button or run the CLI command `generate` immediately before pressing it.\n";
} else {
  for (const marker of generateMarkers) md += `- +${marker.relMs}ms - \\`${JSON.stringify(marker.data)}\\`\n`;
}

md += `
## Strong causal links

These links use browser-visible evidence: JavaScript initiator stacks, request/response pairing, Generate timing, and IDs returned by one response that are reused by a later request.

`;
for (const edge of uniqueEdges.slice(0, 200)) {
  md += `- \`${edge.from}\` -> \\`${edge.to}\` - ${edge.reason}\n`;
}

const withSnippets = rows.filter((row) => row.callsite?.snippet);
if (withSnippets.length) {
  md += `
## JavaScript callsites that initiated requests

`;
  for (const row of withSnippets.slice(0, 80)) {
    md += `### +${row.relMs}ms - ${row.method} ${shortUrl(row.url, 120)}

Function: \`${row.callsite.functionName || "(anonymous)"}\`  
Script: \`${row.callsite.url || "(inline)"}\`  
Location: line ${Number(row.callsite.lineNumber ?? 0) + 1}, column ${Number(row.callsite.columnNumber ?? 0) + 1}

\\\`\\``js
${row.callsite.snippet}
\\`\\`\`
J`;
  }
}

md += `
## Interpretation boundary

This trace can prove what code and network activity happened inside the browser and how browser-visible task/model IDs move between calls. It cannot reveal proprietary server-side implementation that Tripo never sends to the browser. Server-only steps should therefore be labeled as inferred from endpoint names, status transitions, payloads and returned artifacts, not presented as recovered source code.

Credential headers and obvious token/session fields are redacted by the recorder before being written.
`;

await writeFile(reportPath, md);
console.log(`Report: ${reportPath}`);
console.log(`Graph:  ${graphPath}`);
