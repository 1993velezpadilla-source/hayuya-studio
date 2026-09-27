import assert from "node:assert/strict";
import { redactBody, redactHeaders, redactUrl } from "./redact.mjs";

assert.equal(
  redactHeaders({ Authorization: "Bearer abc.def", Accept: "application/json" }).Authorization,
  "[REDACTED]"
);
assert.equal(
  redactHeaders({ Cookie: "session=secret" }).Cookie,
  "[REDACTED]"
);
assert.match(
  redactUrl("https://example.test/api?token=secret&mode=preview"),
  /token=%5BREDACTED%5D/
);

const body = redactBody(
  JSON.stringify({ task_id: "visible-task", access_token: "secret", nested: { password: "pw" } }),
  "application/json"
);
const parsed = JSON.parse(body);
assert.equal(parsed.task_id, "visible-task");
assert.equal(parsed.access_token, "[REDACTED]");
assert.equal(parsed.nested.password, "[REDACTED]");

console.log("redaction tests: PASS");
