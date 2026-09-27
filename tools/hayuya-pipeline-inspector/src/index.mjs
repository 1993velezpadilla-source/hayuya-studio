#!/usr/bin/env node
import { createInterface } from "node:readline/promises";
import { stdin as input, stdout as output } from "node:process";
import { resolve } from "node:path";
import CDP from "chrome-remote-interface";
import { PipelineRecorder } from "./recorder.mjs";

function arg(name, fallback) {
  const index = process.argv.indexOf(`--${name}`);
  return index >= 0 && process.argv[index + 1] ? process.argv[index + 1] : fallback;
}

function hasFlag(name) {
  return process.argv.includes(`--${name}`);
}

const host = arg("host", "127.0.0.1");
const port = Number(arg("port", "9222"));
const outFile = resolve(arg("out", `captures/tripo-${Date.now()}.jsonl`));
const captureBodies = !hasFlag("no-bodies");
const captureCallsiteSnippets = !hasFlag("no-snippets");
const urlContains = arg("url-contains", "");

async function chooseTarget() {
  const targets = await CDP.List({ host, port });
  const pages = targets.filter((target) => target.type === "page");

  if (urlContains) {
    const exact = pages.find((target) => (target.url || "").includes(urlContains));
    if (exact) return exact;
    throw new Error(`No page target matched --url-contains "${urlContains}". Open that exact Tripo model page in Chrome first.`);
  }

  const tripo = pages.find((target) => /studio\.tripo3d\.ai/i.test(target.url || ""));
  if (tripo) return tripo;

  if (!pages.length) {
    throw new Error("No debuggable page target found. Open Tripo Studio in the debug Chrome instance first.");
  }

  return pages[0];
}

const rl = createInterface({ input, output });
let recorder;

try {
  const target = await chooseTarget();
  console.log("\nHAYUYA PIPELINE INSPECTOR");
  console.log(`Target: ${target.title || "(untitled)"}`);
  console.log(`URL:    ${target.url}`);
  console.log(`Trace:  ${outFile}\n`);

  const directWs = target.webSocketDebuggerUrl || null;
  console.log(`CDP:    ${directWs ? "direct websocket" : "target id fallback"}`);
  if (directWs) console.log(`WS:     ${directWs}`);
  console.log("");

  recorder = new PipelineRecorder({
    host,
    port,
    target: directWs || target.id,
    outFile,
    captureBodies,
    captureCallsiteSnippets,
    onStage: (stage) => console.log(`[CDP] ${stage}`)
  });

  await recorder.connect();
  await recorder.mark("INSPECTOR_ARMED", { url: target.url });

  console.log("Recorder armed.");
  console.log("Use Tripo normally. The Generate click is captured automatically.");
  console.log("Commands: mark <label> | generate | stop\n");

  while (true) {
    const line = (await rl.question("inspector> ")).trim();
    if (!line) continue;

    if (/^(stop|quit|exit)$/i.test(line)) break;

    if (/^generate$/i.test(line)) {
      await recorder.mark("GENERATE_MANUAL_MARK");
      console.log("Generate marker written. Press Generate in Tripo now.");
      continue;
    }

    if (/^mark\s+/i.test(line)) {
      const label = line.replace(/^mark\s+/i, "").trim();
      await recorder.mark(label || "MANUAL_MARK");
      console.log(`Marker written: ${label || "MANUAL_MARK"}`);
      continue;
    }

    console.log("Unknown command. Use: mark <label> | generate | stop");
  }
} catch (error) {
  console.error("\nInspector error:", error?.message || error);
  console.error("\nCDP attach failed after /json/list succeeded.");
  console.error("Keep Chrome + Wireless debugging open. Re-run after refreshing the ADB forward.");
  if (error?.stack) console.error("\n", error.stack);
  process.exitCode = 1;
} finally {
  if (recorder) await recorder.close().catch(() => {});
  rl.close();
}

if (!process.exitCode) {
  console.log(`\nCapture complete: ${outFile}`);
  console.log(`Generate report with: npm run report -- "${outFile}"`);
}
