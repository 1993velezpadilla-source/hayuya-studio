#!/usr/bin/env node
import { readFile, writeFile } from "node:fs/promises";
import { resolve, dirname, basename, extname, join } from "node:path";

const input = process.argv[2] ? resolve(process.argv[2]) : null;
if (!input) {
  console.error("Usage: npm run report -- captures/tripo-<timestamp>.jsonl");
  process.exit(1);
}

function short(value, max = 100) {
  const s = String(value || "");
  return s.length <= max ? s : s.slice(0, max - 3) + "...";
}

function host(url) {
  try { return new URL(url).host; } catch { return ""; }
}

function phase(row) {
  const s = (String(row.url || "") + " " + String(row.postData || "")).toLowerCase();
  const rules = [
    ["upload/input", /(upload|presign|image|input|source|media)/],
    ["generation", /(generate|generation|prompt|image[-_]?to[-_]?3d|text[-_]?to[-_]?3d)/],
    ["task/job", /(task|job|queue|submit|workflow|pipeline)/],
    ["status/poll", /(status|progress|poll|result|history)/],
    ["shape/mesh", /(mesh|shape|geometry|reconstruct|surface|voxel|pointcloud)/],
    ["retopology", /(retopo|topology|simplif|decimat|lowpoly|low_poly)/],
    ["texture/material", /(texture|material|pbr|albedo|normal|roughness|metallic|uv)/],
    ["rig/animation", /(rig|skeleton|bone|animation)/],
    ["asset/model", /(asset|model|glb|gltf|fbx|obj|preview)/]
  ];
  for (const [name, re] of rules) if (re.test(s)) return name;
  return "other";
}

function correlators(body) {
  if (!body || typeof body !== "string") return [];
  let root;
  try { root = JSON.parse(body); } catch { return []; }
  const out = [];
  const walk = (value, path = "", depth = 0) => {
    if (depth > 8 || out.length >= 100 || value == null) return;
    if (Array.isArray(value)) {
      value.slice(0, 50).forEach((v, i) => walk(v, path + "[" + i + "]", depth + 1));
      return;
    }
    if (typeof value !== "object") return;
    for (const [key, v] of Object.entries(value)) {
      const p = path ? path + "." + key : key;
      if (/(^|_)(id|uuid|task|job|model|asset|file|request|generation)(_|$)/i.test(key) &&
          (typeof v === "string" || typeof v === "number")) {
        const token = String(v);
        if (token.length >= 4 && token !== "[REDACTED]") out.push({ path: p, token });
      }
      walk(v, p, depth + 1);
    }
  };
  walk(root);
  return out;
}

const events = (await readFile(input, "utf8"))
  .split(/\r?\n/)
  .filter(Boolean)
  .map((line) => JSON.parse(line));

const starts = new Map();
const responses = new Map();
const ends = new Map();
const markers = [];

for (const e of events) {
  if (e.type === "request.start") starts.set(e.data.requestId, e);
  if (e.type === "response.headers") responses.set(e.data.requestId, e);
  if (e.type === "request.end") ends.set(e.data.requestId, e);
  if (e.type === "page.marker" || e.type === "user.mark") markers.push(e);
}

const rows = [...starts.values()].map((e) => {
  const d = e.data;
  const r = responses.get(d.requestId);
  const end = ends.get(d.requestId);
  return {
    seq: e.seq,
    relMs: e.relMs,
    requestId: d.requestId,
    method: d.method,
    url: d.url,
    host: host(d.url),
    phase: phase(d),
    status: r?.data?.status,
    mimeType: r?.data?.mimeType,
    postData: d.postData,
    callsite: d.callsites?.[0] || d.initiatorFrames?.[0] || null,
    body: end?.data?.body
  };
}).sort((a, b) => a.seq - b.seq);

const nodes = [];
const edges = [];
for (const row of rows) {
  const reqId = "request:" + row.requestId;
  nodes.push({ id: reqId, kind: "request", label: (row.method || "") + " " + short(row.url), phase: row.phase, relMs: row.relMs });

  if (row.callsite) {
    const sid = "script:" + (row.callsite.scriptId || row.callsite.url || "unknown") + ":" + (row.callsite.lineNumber ?? 0);
    if (!nodes.some((n) => n.id === sid)) {
      nodes.push({
        id: sid,
        kind: "script-callsite",
        label: (row.callsite.functionName || "(anonymous)") + " @ " + short(row.callsite.url, 70) + ":" + (Number(row.callsite.lineNumber || 0) + 1),
        snippet: row.callsite.snippet
      });
    }
    edges.push({ from: sid, to: reqId, reason: "CDP initiator stack" });
  }

  if (row.status != null) {
    const rid = "response:" + row.requestId;
    nodes.push({ id: rid, kind: "response", label: String(row.status) + " " + String(row.mimeType || "") });
    edges.push({ from: reqId, to: rid, reason: "network response" });
  }
}

const generateMarkers = markers.filter((e) => JSON.stringify(e.data || {}).toLowerCase().includes("generate"));
for (const marker of generateMarkers) {
  const mid = "event:" + marker.seq;
  nodes.push({ id: mid, kind: "marker", label: marker.data.label || marker.data.text || "Generate", relMs: marker.relMs });
  for (const row of rows.filter((r) => r.relMs >= marker.relMs && r.relMs <= marker.relMs + 3500).slice(0, 30)) {
    edges.push({ from: mid, to: "request:" + row.requestId, reason: "within 3.5s of Generate" });
  }
}

for (const producer of rows) {
  for (const item of correlators(producer.body)) {
    for (const consumer of rows) {
      if (consumer.seq <= producer.seq) continue;
      const hay = String(consumer.url || "") + "\n" + String(consumer.postData || "");
      if (hay.includes(item.token)) {
        edges.push({
          from: "response:" + producer.requestId,
          to: "request:" + consumer.requestId,
          reason: "response " + item.path + " reused by later request"
        });
      }
    }
  }
}

const seen = new Set();
const uniqueEdges = edges.filter((e) => {
  const key = e.from + "|" + e.to + "|" + e.reason;
  if (seen.has(key)) return false;
  seen.add(key);
  return true;
});

const graph = {
  generatedAt: new Date().toISOString(),
  source: basename(input),
  summary: {
    events: events.length,
    requests: rows.length,
    hosts: [...new Set(rows.map((r) => r.host).filter(Boolean))].length,
    generateMarkers: generateMarkers.length,
    causalEdges: uniqueEdges.length
  },
  nodes,
  edges: uniqueEdges
};

const base = basename(input, extname(input));
const graphPath = join(dirname(input), base + ".graph.json");
const reportPath = join(dirname(input), base + ".report.md");
await writeFile(graphPath, JSON.stringify(graph, null, 2) + "\n");

const md = [];
md.push("# Hayuya Pipeline Inspector Report", "");
md.push("Source: " + basename(input), "");
md.push("## Summary", "");
md.push("- Events: " + events.length);
md.push("- Requests: " + rows.length);
md.push("- Hosts: " + graph.summary.hosts);
md.push("- Generate markers: " + generateMarkers.length);
md.push("- Causal edges: " + uniqueEdges.length, "");
md.push("## Timeline", "");
md.push("| +ms | Phase | Method | Status | Host | Request | Initiating JS |");
md.push("| ---: | --- | --- | ---: | --- | --- | --- |");

for (const row of rows) {
  const cs = row.callsite
    ? (row.callsite.functionName || "(anonymous)") + " @ " + short(row.callsite.url, 45) + ":" + (Number(row.callsite.lineNumber || 0) + 1)
    : "";
  md.push("| " + row.relMs + " | " + row.phase + " | " + (row.method || "") + " | " +
    (row.status ?? "") + " | " + row.host + " | " + short(row.url, 75).replaceAll("|", "\\|") +
    " | " + cs.replaceAll("|", "\\|") + " |");
}

md.push("", "## Causal links", "");
for (const e of uniqueEdges.slice(0, 250)) {
  md.push("- " + e.from + " -> " + e.to + " -- " + e.reason);
}

md.push("", "## Boundary", "");
md.push("This report proves browser-visible code/network relationships. Server-side implementation that is never sent to Chrome remains opaque and is only inferable from browser-visible endpoints, state transitions, payloads and returned artifacts.");
md.push("Credential headers and obvious token/session fields are redacted before capture.");

await writeFile(reportPath, md.join("\n") + "\n");
console.log("Report: " + reportPath);
console.log("Graph:  " + graphPath);
