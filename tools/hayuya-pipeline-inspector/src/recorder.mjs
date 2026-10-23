import { appendFile, mkdir, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { createHash } from "node:crypto";
import CDP from "chrome-remote-interface";
import { redactBody, redactHeaders, redactObject, redactString, redactUrl } from "./redact.mjs";
import { ChildTargetObserver } from "./child-targets.mjs";

const DEFAULT_BODY_LIMIT = 1_000_000;
const MAX_SCRIPT_SOURCE = 5_000_000;
const MAX_SCRIPT_CACHE = 64;

function nowIso() {
  return new Date().toISOString();
}

function safeJson(value) {
  try {
    return JSON.stringify(value);
  } catch {
    return JSON.stringify({ error: "unserializable" });
  }
}

function isTextLike(mimeType = "") {
  return /(json|javascript|ecmascript|text|xml|graphql|html|css)/i.test(mimeType);
}

function stackFrames(initiator) {
  const frames = [];
  let stack = initiator?.stack;
  while (stack) {
    for (const frame of stack.callFrames || []) {
      frames.push({
        functionName: frame.functionName || "(anonymous)",
        scriptId: frame.scriptId,
        url: redactUrl(frame.url || ""),
        lineNumber: frame.lineNumber,
        columnNumber: frame.columnNumber
      });
      if (frames.length >= 12) return frames;
    }
    stack = stack.parent;
  }
  return frames;
}

function requestSummary(params) {
  return {
    requestId: params.requestId,
    loaderId: params.loaderId,
    documentURL: redactUrl(params.documentURL || ""),
    url: redactUrl(params.request?.url || ""),
    method: params.request?.method,
    resourceType: params.type,
    frameId: params.frameId,
    hasPostData: Boolean(params.request?.hasPostData),
    postData: params.request?.postData
      ? redactBody(params.request.postData, params.request.headers?.["content-type"] || "")
      : undefined,
    headers: redactHeaders(params.request?.headers || {}),
    initiator: redactObject(params.initiator || {}),
    initiatorFrames: stackFrames(params.initiator),
    timestamp: params.timestamp,
    wallTime: params.wallTime
  };
}

function sha256(input, encoding = "utf8") {
  return createHash("sha256").update(input, encoding).digest("hex");
}

export class PipelineRecorder {
  constructor({
    host = "127.0.0.1",
    port = 9222,
    target,
    outFile,
    bodyLimit = DEFAULT_BODY_LIMIT,
    captureBodies = true,
    captureCallsiteSnippets = true
  } = {}) {
    this.host = host;
    this.port = Number(port);
    this.target = target;
    this.outFile = outFile;
    this.bodyLimit = bodyLimit;
    this.captureBodies = captureBodies;
    this.captureCallsiteSnippets = captureCallsiteSnippets;
    this.client = null;
    this.pendingResponses = new Map();
    this.scriptMeta = new Map();
    this.scriptSourceCache = new Map();
    this.startedAt = null;
    this.eventCount = 0;
    this.childTargets = null;
  }

  async connect() {
    await mkdir(dirname(this.outFile), { recursive: true });
    await writeFile(this.outFile, "");

    this.client = await CDP({
      host: this.host,
      port: this.port,
      target: this.target || ((targets) => {
        const tripo = targets.find((t) => /studio\.tripo3d\.ai/i.test(t.url || ""));
        return tripo || targets.find((t) => t.type === "page") || targets[0];
      })
    });

    const { Network, Page, Runtime, Debugger, Log } = this.client;
    this.startedAt = Date.now();

    await Promise.all([
      Network.enable({ maxPostDataSize: this.bodyLimit }),
      Page.enable(),
      Runtime.enable(),
      Debugger.enable(),
      Log.enable()
    ]);

    await Debugger.setAsyncCallStackDepth({ maxDepth: 32 }).catch(() => {});
    if (Network.setAttachDebugStack) {
      await Network.setAttachDebugStack({ enabled: true }).catch(() => {});
    }

    await this.#installPageMarkers();
    this.childTargets = new ChildTargetObserver(this.client, (type, data) => this.#emit(type, data));
    await this.childTargets.start();

    Debugger.scriptParsed((params) => this.#onScriptParsed(params));
    Network.requestWillBeSent((params) => this.#onRequest(params));
    Network.responseReceived((params) => this.#onResponse(params));
    Network.loadingFinished((params) => this.#onFinished(params));
    Network.loadingFailed((params) => this.#emit("request.failed", {
      requestId: params.requestId,
      errorText: params.errorText,
      canceled: params.canceled,
      blockedReason: params.blockedReason,
      corsErrorStatus: params.corsErrorStatus,
      timestamp: params.timestamp
    }));

    Network.webSocketCreated((params) => this.#emit("websocket.created", {
      requestId: params.requestId,
      url: redactUrl(params.url),
      initiator: redactObject(params.initiator || {})
    }));
    Network.webSocketWillSendHandshakeRequest((params) => this.#emit("websocket.handshake.send", {
      requestId: params.requestId,
      headers: redactHeaders(params.request?.headers || {})
    }));
    Network.webSocketHandshakeResponseReceived((params) => this.#emit("websocket.handshake.recv", {
      requestId: params.requestId,
      status: params.response?.status,
      statusText: params.response?.statusText,
      headers: redactHeaders(params.response?.headers || {})
    }));
    Network.webSocketFrameSent((params) => this.#onWebSocketFrame("send", params));
    Network.webSocketFrameReceived((params) => this.#onWebSocketFrame("recv", params));

    Runtime.bindingCalled((params) => {
      if (params.name !== "__hayuyaInspectorEvent") return;
      try {
        const payload = JSON.parse(params.payload);
        this.#emit("page.marker", redactObject(payload));
      } catch {
        this.#emit("page.marker", { raw: redactString(params.payload) });
      }
    });

    Runtime.consoleAPICalled((params) => this.#emit("console", {
      type: params.type,
      args: (params.args || []).slice(0, 12).map((arg) => ({
        type: arg.type,
        subtype: arg.subtype,
        description: redactString(arg.description || ""),
        value: typeof arg.value === "string" ? redactString(arg.value) : arg.value
      })),
      stackTrace: redactObject(params.stackTrace || {}),
      timestamp: params.timestamp
    }));

    Runtime.exceptionThrown((params) => this.#emit("exception", redactObject(params.exceptionDetails || {})));
    Log.entryAdded((params) => this.#emit("browser.log", redactObject(params.entry || {})));

    const meta = await this.#targetMeta();
    await this.#emit("session.start", {
      version: 1,
      startedAt: nowIso(),
      target: meta,
      capture: {
        bodies: this.captureBodies,
        bodyLimit: this.bodyLimit,
        callsiteSnippets: this.captureCallsiteSnippets,
        secretsRedacted: true
      }
    });

    return meta;
  }

  async mark(label, data = {}) {
    await this.#emit("user.mark", { label, ...redactObject(data) });
  }

  async close() {
    if (!this.client) return;
    await this.childTargets?.stop().catch(() => {});
    await this.#emit("session.end", {
      endedAt: nowIso(),
      durationMs: Date.now() - this.startedAt,
      events: this.eventCount
    });
    await this.client.close();
    this.client = null;
  }

  async #targetMeta() {
    const targets = await CDP.List({ host: this.host, port: this.port });
    const current = targets.find((t) => t.webSocketDebuggerUrl === this.client?.webSocketUrl)
      || targets.find((t) => /studio\.tripo3d\.ai/i.test(t.url || ""))
      || targets.find((t) => t.type === "page");
    return current
      ? { id: current.id, type: current.type, title: current.title, url: redactUrl(current.url) }
      : {};
  }

  async #installPageMarkers() {
    const { Runtime, Page } = this.client;
    await Runtime.addBinding({ name: "__hayuyaInspectorEvent" }).catch(() => {});

    const source = `
      (() => {
        if (globalThis.__hayuyaInspectorInstalled) return;
        globalThis.__hayuyaInspectorInstalled = true;
        const send = (event) => {
          try { globalThis.__hayuyaInspectorEvent(JSON.stringify(event)); } catch {}
        };
        document.addEventListener("click", (ev) => {
          const el = ev.target?.closest?.("button,[role=button],a,input") || ev.target;
          if (!el) return;
          const text = String(el.innerText || el.value || el.getAttribute?.("aria-label") || "")
            .replace(/\\s+/g, " ").trim().slice(0, 180);
          send({
            kind: "click",
            ts: Date.now(),
            tag: el.tagName || "",
            id: el.id || "",
            role: el.getAttribute?.("role") || "",
            ariaLabel: el.getAttribute?.("aria-label") || "",
            text
          });
        }, true);
        send({ kind: "instrumentation-ready", ts: Date.now(), href: location.href });
      })();
    `;

    await Page.addScriptToEvaluateOnNewDocument({ source }).catch(() => {});
    await Runtime.evaluate({ expression: source }).catch(() => {});
  }

  async #onScriptParsed(params) {
    const meta = {
      scriptId: params.scriptId,
      url: redactUrl(params.url || ""),
      hash: params.hash,
      sourceMapURL: redactUrl(params.sourceMapURL || ""),
      startLine: params.startLine,
      startColumn: params.startColumn,
      endLine: params.endLine,
      endColumn: params.endColumn,
      executionContextId: params.executionContextId,
      isModule: params.isModule,
      hasSourceURL: params.hasSourceURL,
      length: params.length
    };
    this.scriptMeta.set(params.scriptId, meta);
    await this.#emit("script.parsed", meta);
  }

  async #onRequest(params) {
    const event = requestSummary(params);
    if (this.captureCallsiteSnippets && event.initiatorFrames?.length) {
      event.callsites = [];
      for (const frame of event.initiatorFrames.slice(0, 3)) {
        const snippet = await this.#snippetForFrame(frame);
        if (snippet) event.callsites.push(snippet);
      }
    }
    await this.#emit("request.start", event);
  }

  async #onResponse(params) {
    const response = params.response || {};
    const meta = {
      requestId: params.requestId,
      url: redactUrl(response.url || ""),
      status: response.status,
      statusText: response.statusText,
      mimeType: response.mimeType,
      protocol: response.protocol,
      fromDiskCache: response.fromDiskCache,
      fromServiceWorker: response.fromServiceWorker,
      fromPrefetchCache: response.fromPrefetchCache,
      encodedDataLength: response.encodedDataLength,
      headers: redactHeaders(response.headers || {}),
      timing: redactObject(response.timing || {}),
      resourceType: params.type,
      timestamp: params.timestamp
    };
    this.pendingResponses.set(params.requestId, meta);
    await this.#emit("response.headers", meta);
  }

  async #onFinished(params) {
    const meta = this.pendingResponses.get(params.requestId) || {};
    const event = {
      requestId: params.requestId,
      encodedDataLength: params.encodedDataLength,
      timestamp: params.timestamp
    };

    if (
      this.captureBodies &&
      isTextLike(meta.mimeType) &&
      Number(params.encodedDataLength || 0) <= this.bodyLimit
    ) {
      try {
        const result = await this.client.Network.getResponseBody({ requestId: params.requestId });
        const decoded = result.base64Encoded
          ? Buffer.from(result.body, "base64").toString("utf8")
          : result.body;
        event.body = redactBody(decoded, meta.mimeType);
        event.bodySha256 = sha256(decoded);
        event.bodyBytes = Buffer.byteLength(decoded);
      } catch (error) {
        event.bodyCaptureError = redactString(error?.message || String(error));
      }
    }

    this.pendingResponses.delete(params.requestId);
    await this.#emit("request.end", event);
  }

  async #onWebSocketFrame(direction, params) {
    const payload = params.response?.payloadData || "";
    const isBinary = Number(params.response?.opcode) === 2;
    const event = {
      requestId: params.requestId,
      direction,
      opcode: params.response?.opcode,
      mask: params.response?.mask,
      timestamp: params.timestamp,
      payloadBytes: Buffer.byteLength(payload)
    };

    if (isBinary) {
      event.payloadSha256 = sha256(payload);
      event.payload = "[BINARY OMITTED]";
    } else if (Buffer.byteLength(payload) <= this.bodyLimit) {
      event.payload = redactBody(payload, "text/plain");
    } else {
      event.payloadSha256 = sha256(payload);
      event.payload = "[PAYLOAD TOO LARGE]";
    }

    await this.#emit("websocket.frame", event);
  }

  async #snippetForFrame(frame) {
    if (!frame?.scriptId) return null;
    const source = await this.#getScriptSource(frame.scriptId);
    if (!source) return null;

    const lines = source.split(/\r?\n/);
    const line = Number(frame.lineNumber || 0);
    const start = Math.max(0, line - 2);
    const end = Math.min(lines.length, line + 3);
    const snippet = lines
      .slice(start, end)
      .map((text, i) => `${start + i + 1}: ${text.slice(0, 500)}`)
      .join("\n");

    return {
      scriptId: frame.scriptId,
      url: frame.url || this.scriptMeta.get(frame.scriptId)?.url || "",
      functionName: frame.functionName,
      lineNumber: line,
      columnNumber: frame.columnNumber,
      snippet: redactString(snippet)
    };
  }

  async #getScriptSource(scriptId) {
    if (this.scriptSourceCache.has(scriptId)) return this.scriptSourceCache.get(scriptId);
    try {
      const { scriptSource = "" } = await this.client.Debugger.getScriptSource({ scriptId });
      const source = scriptSource.length <= MAX_SCRIPT_SOURCE ? scriptSource : null;
      if (source) {
        if (this.scriptSourceCache.size >= MAX_SCRIPT_CACHE) {
          const oldest = this.scriptSourceCache.keys().next().value;
          this.scriptSourceCache.delete(oldest);
        }
        this.scriptSourceCache.set(scriptId, source);
      }
      return source;
    } catch {
      return null;
    }
  }

  async #emit(type, data) {
    const event = {
      seq: ++this.eventCount,
      ts: nowIso(),
      relMs: this.startedAt ? Date.now() - this.startedAt : 0,
      type,
      data
    };
    await appendFile(this.outFile, safeJson(event) + "\n");
  }
}
