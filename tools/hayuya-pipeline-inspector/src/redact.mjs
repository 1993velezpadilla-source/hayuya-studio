const SECRET_HEADER_RE = /^(authorization|proxy-authorization|cookie|set-cookie|x-api-key|x-auth-token)$/i;
const SECRET_KEY_RE = /(token|secret|password|passwd|session|auth|cookie|credential|api[_-]?key|access[_-]?key|refresh[_-]?token)/i;

export function redactHeaders(headers = {}) {
  const out = {};
  for (const [key, value] of Object.entries(headers || {})) {
    out[key] = SECRET_HEADER_RE.test(key) ? "[REDACTED]" : redactString(String(value));
  }
  return out;
}

export function redactUrl(rawUrl) {
  try {
    const url = new URL(rawUrl);
    for (const key of [...url.searchParams.keys()]) {
      if (SECRET_KEY_RE.test(key)) url.searchParams.set(key, "[REDACTED]");
    }
    return url.toString();
  } catch {
    return redactString(String(rawUrl ?? ""));
  }
}

export function redactObject(value, depth = 0) {
  if (depth > 12) return "[MAX_DEPTH]";
  if (Array.isArray(value)) return value.map((item) => redactObject(item, depth + 1));
  if (!value || typeof value !== "object") {
    return typeof value === "string" ? redactString(value) : value;
  }

  const out = {};
  for (const [key, item] of Object.entries(value)) {
    out[key] = SECRET_KEY_RE.test(key) ? "[REDACTED]" : redactObject(item, depth + 1);
  }
  return out;
}

export function redactBody(body, mimeType = "") {
  if (body == null) return body;
  const text = String(body);
  if (!text) return text;

  if (/json/i.test(mimeType) || /^[\[{]/.test(text.trim())) {
    try {
      return JSON.stringify(redactObject(JSON.parse(text)));
    } catch {
      // Fall through to text redaction.
    }
  }

  return redactString(text);
}

export function redactString(value) {
  return String(value)
    .replace(/Bearer\s+[A-Za-z0-9._~+\/-]+=*/gi, "Bearer [REDACTED]")
    .replace(/([?&](?:token|secret|password|session|auth|api[_-]?key|access[_-]?key|refresh[_-]?token)=)[^&#\s]*/gi, "$1[REDACTED]")
    .replace(/("(?:token|secret|password|session|auth|api[_-]?key|access[_-]?key|refresh[_-]?token)"\s*:\s*")[^"]*(")/gi, "$1[REDACTED]$2");
}
