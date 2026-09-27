import { redactBody, redactHeaders, redactObject, redactString, redactUrl } from "./redact.mjs";

const INTERESTING_TYPES = new Set([
  "worker",
  "service_worker",
  "shared_worker",
  "iframe"
]);

function childEvent(kind, sessionId, target, params = {}) {
  return {
    kind,
    sessionId,
    targetId: target?.targetId,
    targetType: target?.type,
    targetUrl: redactUrl(target?.url || ""),
    params
  };
}

export class ChildTargetObserver {
  constructor(client, emit) {
    this.client = client;
    this.emit = emit;
    this.targetsBySession = new Map();
    this.commandId = 0;
  }

  async start() {
    const { Target } = this.client;

    Target.targetCreated(({ targetInfo }) => {
      if (!INTERESTING_TYPES.has(targetInfo?.type)) return;
      this.emit("target.discovered", {
        targetId: targetInfo.targetId,
        type: targetInfo.type,
        title: targetInfo.title,
        url: redactUrl(targetInfo.url || ""),
        attached: targetInfo.attached
      });
    });

    Target.targetInfoChanged(({ targetInfo }) => {
      if (!INTERESTING_TYPES.has(targetInfo?.type)) return;
      this.emit("target.changed", {
        targetId: targetInfo.targetId,
        type: targetInfo.type,
        title: targetInfo.title,
        url: redactUrl(targetInfo.url || ""),
        attached: targetInfo.attached
      });
    });

    Target.attachedToTarget((event) => this.#onAttached(event));
    Target.detachedFromTarget((event) => {
      const target = this.targetsBySession.get(event.sessionId);
      this.emit("target.detached", {
        sessionId: event.sessionId,
        targetId: target?.targetId || event.targetId,
        type: target?.type,
        url: redactUrl(target?.url || "")
      });
      this.targetsBySession.delete(event.sessionId);
    });
    Target.receivedMessageFromTarget((event) => this.#onMessage(event));

    await Target.setDiscoverTargets({ discover: true }).catch(() => {});
    await Target.setAutoAttach({
      autoAttach: true,
      waitForDebuggerOnStart: false,
      flatten: false
    }).catch(() => {});
  }

  async stop() {
    await this.client?.Target?.setAutoAttach({
      autoAttach: false,
      waitForDebuggerOnStart: false,
      flatten: false
    }).catch(() => {});
  }

  async #onAttached({ sessionId, targetInfo, waitingForDebugger }) {
    this.targetsBySession.set(sessionId, targetInfo || {});
    await this.emit("target.attached", {
      sessionId,
      targetId: targetInfo?.targetId,
      type: targetInfo?.type,
      title: targetInfo?.title,
      url: redactUrl(targetInfo?.url || ""),
      waitingForDebugger: Boolean(waitingForDebugger)
    });

    for (const [method, params] of [
      ["Network.enable", {}],
      ["Runtime.enable", {}],
      ["Debugger.enable", {}],
      ["Debugger.setAsyncCallStackDepth", { maxDepth: 32 }],
      ["Target.setAutoAttach", {
        autoAttach: true,
        waitForDebuggerOnStart: false,
        flatten: false
      }]
    ]) {
      await this.#send(sessionId, method, params).catch(() => {});
    }
  }

  async #send(sessionId, method, params) {
    const id = ++this.commandId;
    await this.client.Target.sendMessageToTarget({
      sessionId,
      message: JSON.stringify({ id, method, params })
    });
  }

  async #onMessage({ sessionId, message }) {
    let payload;
    try { payload = JSON.parse(message); } catch { return; }
    if (!payload?.method) return;

    const target = this.targetsBySession.get(sessionId) || {};
    const p = payload.params || {};

    switch (payload.method) {
      case "Debugger.scriptParsed":
        await this.emit("worker.script.parsed", childEvent("script", sessionId, target, {
          scriptId: p.scriptId,
          url: redactUrl(p.url || ""),
          sourceMapURL: redactUrl(p.sourceMapURL || ""),
          hash: p.hash,
          length: p.length,
          isModule: p.isModule
        }));
        break;

      case "Network.requestWillBeSent":
        await this.emit("worker.request.start", childEvent("request", sessionId, target, {
          requestId: p.requestId,
          url: redactUrl(p.request?.url || ""),
          method: p.request?.method,
          headers: redactHeaders(p.request?.headers || {}),
          postData: p.request?.postData
            ? redactBody(p.request.postData, p.request.headers?.["content-type"] || "")
            : undefined,
          resourceType: p.type,
          initiator: redactObject(p.initiator || {}),
          timestamp: p.timestamp
        }));
        break;

      case "Network.responseReceived":
        await this.emit("worker.response.headers", childEvent("response", sessionId, target, {
          requestId: p.requestId,
          url: redactUrl(p.response?.url || ""),
          status: p.response?.status,
          statusText: p.response?.statusText,
          mimeType: p.response?.mimeType,
          protocol: p.response?.protocol,
          headers: redactHeaders(p.response?.headers || {}),
          timestamp: p.timestamp
        }));
        break;

      case "Network.loadingFinished":
        await this.emit("worker.request.end", childEvent("complete", sessionId, target, {
          requestId: p.requestId,
          encodedDataLength: p.encodedDataLength,
          timestamp: p.timestamp
        }));
        break;

      case "Network.loadingFailed":
        await this.emit("worker.request.failed", childEvent("failed", sessionId, target, {
          requestId: p.requestId,
          errorText: p.errorText,
          canceled: p.canceled,
          blockedReason: p.blockedReason,
          timestamp: p.timestamp
        }));
        break;

      case "Network.webSocketCreated":
        await this.emit("worker.websocket.created", childEvent("websocket", sessionId, target, {
          requestId: p.requestId,
          url: redactUrl(p.url || ""),
          initiator: redactObject(p.initiator || {})
        }));
        break;

      case "Network.webSocketFrameSent":
      case "Network.webSocketFrameReceived": {
        const data = p.response?.payloadData || "";
        await this.emit("worker.websocket.frame", childEvent(
          payload.method.endsWith("Sent") ? "send" : "recv",
          sessionId,
          target,
          {
            requestId: p.requestId,
            opcode: p.response?.opcode,
            payload: Number(p.response?.opcode) === 2 ? "[BINARY OMITTED]" : redactString(data),
            payloadBytes: Buffer.byteLength(data),
            timestamp: p.timestamp
          }
        ));
        break;
      }

      case "Runtime.consoleAPICalled":
        await this.emit("worker.console", childEvent("console", sessionId, target, {
          type: p.type,
          args: (p.args || []).slice(0, 12).map((arg) => ({
            type: arg.type,
            description: redactString(arg.description || ""),
            value: typeof arg.value === "string" ? redactString(arg.value) : arg.value
          })),
          stackTrace: redactObject(p.stackTrace || {}),
          timestamp: p.timestamp
        }));
        break;

      case "Runtime.exceptionThrown":
        await this.emit("worker.exception", childEvent(
          "exception",
          sessionId,
          target,
          redactObject(p.exceptionDetails || {})
        ));
        break;
    }
  }
}
