import { test } from "node:test";
import assert from "node:assert/strict";
import { clashAdvice, keyboardOptionLabel, type ShortcutStatus } from "./clash.ts";

const laptop: ShortcutStatus[] = [
  { id: "alt+space", taken: true, owner: "PowerToys Run" },
  { id: "ctrl+alt+space", taken: true, owner: null },
  { id: "alt+shift+space", taken: false, owner: null },
];
const allFree: ShortcutStatus[] = laptop.map((s) => ({ ...s, taken: false, owner: null }));

test("no advice when the shortcut is free or turned off", () => {
  assert.equal(clashAdvice("alt+space", allFree), null);
  assert.equal(clashAdvice("off", laptop), null);
  assert.equal(clashAdvice("alt+shift+space", laptop), null);
  assert.equal(clashAdvice("alt+space", []), null, "nothing known yet");
});

test("a named owner gets its own fix and a free shortcut is offered", () => {
  const a = clashAdvice("alt+space", laptop)!;
  assert.equal(a.title, "PowerToys Run also uses Alt + Space");
  assert.match(a.body, /PowerToys Settings/);
  assert.match(a.body, /Alt \+ Shift \+ Space/);
  assert.equal(a.switchTo, "alt+shift+space");
});

test("an unknown owner is described plainly", () => {
  const a = clashAdvice("ctrl+alt+space", laptop)!;
  assert.equal(a.title, "Another app also uses Ctrl + Alt + Space");
  assert.match(a.body, /the other app does/);
  assert.doesNotMatch(a.body, /settings\./);
});

test("with every shortcut taken, the mouse is suggested", () => {
  const a = clashAdvice("alt+space", laptop.map((s) => ({ ...s, taken: true })))!;
  assert.equal(a.switchTo, null);
  assert.match(a.body, /mouse button/);
});

test("dropdown labels say who holds a shortcut", () => {
  assert.equal(keyboardOptionLabel("alt+space", laptop), "Alt + Space (used by PowerToys Run)");
  assert.equal(keyboardOptionLabel("ctrl+alt+space", laptop), "Ctrl + Alt + Space (used by another app)");
  assert.equal(keyboardOptionLabel("alt+shift+space", laptop), "Alt + Shift + Space");
});

test("on Linux the warning says the other app holds the shortcut, not that Windows picks one", () => {
  const a = clashAdvice("alt+space", laptop, "linux")!;
  assert.match(a.body, /PowerToys Run got it first/);
  assert.doesNotMatch(a.body, /Windows/);
  assert.equal(a.switchTo, "alt+shift+space");
});
