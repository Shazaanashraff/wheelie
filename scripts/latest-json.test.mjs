import { test } from "node:test";
import assert from "node:assert/strict";
import { addPlatform } from "./latest-json.mjs";

const windows = { signature: "WIN-SIG", url: "https://example.com/Wheelie_1.0.0_x64-setup.exe" };
const latest = { version: "1.0.0", notes: "n", pub_date: "2026-01-01T00:00:00Z", platforms: { "windows-x86_64": windows } };

test("a platform is added and the others are kept", () => {
  const out = addPlatform(latest, "linux-x86_64", "https://example.com/Wheelie_1.0.0_amd64.AppImage", "LINUX-SIG\n");
  assert.deepEqual(out.platforms["windows-x86_64"], windows);
  assert.deepEqual(out.platforms["linux-x86_64"], { signature: "LINUX-SIG", url: "https://example.com/Wheelie_1.0.0_amd64.AppImage" });
  assert.equal(out.version, "1.0.0");
  assert.equal(out.notes, "n");
});

test("the input is not changed", () => {
  addPlatform(latest, "linux-x86_64", "https://example.com/x", "SIG");
  assert.deepEqual(Object.keys(latest.platforms), ["windows-x86_64"]);
});

test("a missing signature is an error, not an unsigned update entry", () => {
  assert.throws(() => addPlatform(latest, "linux-x86_64", "https://example.com/x", ""), /signature/);
  assert.throws(() => addPlatform(latest, "linux-x86_64", "https://example.com/x", "  \n"), /signature/);
  assert.throws(() => addPlatform(latest, "linux-x86_64", "https://example.com/x", undefined), /signature/);
});

test("an update URL that is not https is refused", () => {
  assert.throws(() => addPlatform(latest, "linux-x86_64", "http://example.com/x", "SIG"), /https/);
});

test("a release with no platforms yet still works", () => {
  const out = addPlatform({ version: "1.0.0" }, "linux-x86_64", "https://example.com/x", "SIG");
  assert.deepEqual(Object.keys(out.platforms), ["linux-x86_64"]);
});
