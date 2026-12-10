import { test } from "node:test";
import assert from "node:assert/strict";
import { clashExplanation, defaultApps, detectOs, osText } from "./os.ts";

test("the user agents of the two supported desktops are told apart", () => {
  assert.equal(detectOs("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Edg/120.0"), "windows");
  assert.equal(detectOs("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 (KHTML, like Gecko)"), "linux");
  assert.equal(detectOs("Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:120.0) Gecko/20100101 Firefox/120.0"), "linux");
});

test("anything else is not mistaken for Linux", () => {
  assert.equal(detectOs("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15"), "other");
  assert.equal(detectOs("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36"), "other");
  assert.equal(detectOs("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"), "other");
  assert.equal(detectOs(""), "other");
});

test("Windows wording stays the default for any other system", () => {
  assert.equal(osText("other"), osText("windows"));
  assert.equal(osText("windows").startup, "Start with Windows");
  assert.equal(osText("linux").startup, "Start at login");
});

test("no Linux text talks about Windows", () => {
  for (const [key, value] of Object.entries(osText("linux"))) assert.doesNotMatch(value, /Windows|\.exe|C:\\/, key);
  assert.doesNotMatch(clashExplanation("linux", "Ulauncher"), /Windows/);
});

test("the default apps suit the system and have unique ids", () => {
  for (const o of ["windows", "linux"] as const) {
    const apps = defaultApps(o);
    assert.ok(apps.length > 0);
    assert.equal(new Set(apps.map((a) => a.id)).size, apps.length, o);
  }
  assert.ok(defaultApps("windows").some((a) => a.target.endsWith(".exe")));
  assert.ok(!defaultApps("linux").some((a) => /\.exe$|^ms-settings:/.test(a.target)));
});

test("the clash text names the other app, or says so plainly", () => {
  assert.match(clashExplanation("linux", "Ulauncher"), /Ulauncher got it first/);
  assert.match(clashExplanation("linux", null), /the other app got it first/);
  assert.match(clashExplanation("windows", null), /the other app does/);
});
