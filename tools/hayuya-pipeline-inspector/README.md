# Hayuya Pipeline Inspector

Browser-side instrumentation for studying the generation pipeline of web tools such as Tripo Studio from a session you control.

It is designed to answer questions like:

- What browser code runs around the moment Generate is pressed?
- Which JavaScript callsite initiated each HTTP request?
- Which task/model IDs returned by one request are reused by later requests?
- Which WebSocket messages and polling calls track progress?
- When do upload, generation, shaping/mesh, retopology, texture/material and asset-preview stages appear?

## Scope

This tool records what Chrome can legitimately observe in your own browser session. It does **not** bypass subscriptions, export restrictions or server-side authorization, and it cannot reveal server-only source code that Tripo never sends to the browser.

Sensitive headers and common token/session fields are redacted before writing captures.

## Requirements

- Node.js 20+
- Chrome or Chromium with remote debugging enabled
- Your own Tripo account/session

Install:

```bash
cd tools/hayuya-pipeline-inspector
npm install
```

Launch a separate Chrome profile with remote debugging. Example on Windows:

```powershell
chrome.exe --remote-debugging-port=9222 --user-data-dir="%TEMP%\hayuya-inspector-chrome"
```

Log in to Tripo yourself in that Chrome window. Do not paste passwords, cookies or access tokens into the inspector.

Then run:

```bash
npm start
```

The tool automatically prefers an open `studio.tripo3d.ai` tab.

Use Tripo normally and press **Generate**. The inspector injects a lightweight click marker so the trace has an exact Generate anchor.

Optional CLI commands:

```text
generate
mark <label>
stop
```

`generate` writes an additional manual marker immediately before you press Generate.

## Captured evidence

The JSONL trace includes:

- `Debugger.scriptParsed` metadata
- Network request method, URL, safe headers and POST body
- CDP initiator/async stack
- small callsite snippets around the function that initiated a request
- response status, MIME type and small text/JSON response bodies
- WebSocket creation, handshakes and frames
- browser console messages and runtime exceptions
- click markers and manual markers
- timestamps relative to recorder start

Binary payloads are not dumped. Large bodies are omitted or hashed.

## Generate the causal report

After stopping the capture:

```bash
npm run report -- captures/tripo-<timestamp>.jsonl
```

This creates:

- `*.report.md` — readable request timeline
- `*.graph.json` — nodes and causal edges for later visualization

The report creates strong links from:

1. JavaScript initiator stack -> request
2. request -> response
3. Generate marker -> immediate requests
4. response task/model IDs -> later requests that reuse those IDs

The fourth relationship is especially useful for reconstructing pipelines where an API returns a task ID, then another endpoint polls it, then a model/asset ID is passed into texture, retopology or preview calls.

## Safety defaults

- Authorization, Cookie, Set-Cookie, API-key and auth-token headers are removed.
- Obvious token/password/session fields are removed from JSON.
- Query parameters that look like credentials are redacted.
- Do not commit generated captures unless you have manually reviewed them.

## Current limitation

Version 0.1 focuses on the main Tripo page target. A later phase will add full worker/service-worker target attachment, source-map resolution and an interactive graph viewer.
