import { test } from "node:test";
import assert from "node:assert/strict";
import { describeUpdate } from "./update.ts";

test("each update state has words, and a button where there is something to do", () => {
  assert.equal(describeUpdate({ state: "idle", version: null, error: null }).button, "Check now");
  assert.equal(describeUpdate({ state: "checking", version: null, error: null }).button, null);
  const ready = describeUpdate({ state: "ready", version: "0.1.0-beta.4", error: null });
  assert.equal(ready.button, "Install now");
  assert.ok(ready.primary);
  assert.match(ready.text, /0\.1\.0-beta\.4/);
  assert.equal(describeUpdate({ state: "installing", version: "0.1.0-beta.4", error: null }).button, null);
  assert.match(describeUpdate({ state: "error", version: null, error: "offline" }).text, /offline/);
});
