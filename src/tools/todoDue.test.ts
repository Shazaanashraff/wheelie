import { test } from "node:test";
import assert from "node:assert/strict";
import { dueLabel, dueNow, fromLocalInput, isOverdue, presets, snoozePatch, toLocalInput, type Item } from "./todoDue.ts";

const MIN = 60_000;
// Local-time dates, so the tests do not depend on the machine's time zone.
const at = (y: number, mo: number, d: number, h: number, mi = 0) => new Date(y, mo - 1, d, h, mi, 0, 0).getTime();
const task = (over: Partial<Item> = {}): Item => ({ id: "a", text: "x", done: false, ...over });

test("presets: minutes from now, tonight at 6, tomorrow at 9", () => {
  const now = at(2026, 12, 10, 14, 0);
  const p = presets(now);
  assert.deepEqual(p.map((x) => x.id), ["10m", "30m", "1h", "tonight", "tomorrow"]);
  assert.equal(p[0].due, now + 10 * MIN);
  assert.equal(p[2].due, now + 60 * MIN);
  assert.equal(p[3].due, at(2026, 12, 10, 18));
  assert.equal(p[4].due, at(2026, 12, 11, 9));
});

test("presets: 'tonight' is not offered once 6 PM is under 5 minutes away or past", () => {
  assert.ok(!presets(at(2026, 12, 10, 17, 56)).some((x) => x.id === "tonight"));
  assert.ok(!presets(at(2026, 12, 10, 21, 0)).some((x) => x.id === "tonight"));
  assert.ok(presets(at(2026, 12, 10, 17, 54)).some((x) => x.id === "tonight"));
});

test("dueLabel: soon, due now, overdue", () => {
  const now = at(2026, 12, 10, 14, 0);
  assert.equal(dueLabel(now + 12 * MIN, now), "in 12 min");
  assert.equal(dueLabel(now + 30 * MIN - 40, now), "in 30 min", "a reminder just set for 30 minutes still reads 30");
  assert.equal(dueLabel(now + 30_000, now), "in under a min");
  assert.equal(dueLabel(now - 20_000, now), "due now");
  assert.equal(dueLabel(now - 5 * MIN, now), "overdue 5 min");
  assert.equal(dueLabel(now - 3 * 60 * MIN, now), "overdue 3 h");
  assert.equal(dueLabel(now - 72 * 60 * MIN, now), "overdue 3 d");
});

test("dueLabel: later today, tomorrow, further out", () => {
  const now = at(2026, 12, 10, 14, 0);
  assert.match(dueLabel(at(2026, 12, 10, 18), now), /^Today /);
  assert.match(dueLabel(at(2026, 12, 11, 9), now), /^Tomorrow /);
  const far = dueLabel(at(2026, 12, 15, 9), now);
  assert.ok(!/^(Today|Tomorrow|in|overdue)/.test(far), far);
});

test("dueNow picks unfinished, past-due, not-yet-shown tasks only", () => {
  const now = 1_000_000;
  const items = [
    task({ id: "due", due: now - 1 }),
    task({ id: "exact", due: now }),
    task({ id: "future", due: now + 1 }),
    task({ id: "none" }),
    task({ id: "done", due: now - 1, done: true }),
    task({ id: "shown", due: now - 1, notified: true }),
  ];
  assert.deepEqual(dueNow(items, now).map((i) => i.id), ["due", "exact"]);
});

test("isOverdue ignores finished tasks and tasks without a time", () => {
  const now = 1_000_000;
  assert.equal(isOverdue(task({ due: now - 5 }), now), true);
  assert.equal(isOverdue(task({ due: now - 5, done: true }), now), false);
  assert.equal(isOverdue(task(), now), false);
  assert.equal(isOverdue(task({ due: now + 5 }), now), false);
});

test("snoozing moves the time and lets the reminder fire again", () => {
  const now = 5_000_000;
  const patch = snoozePatch(now);
  assert.equal(patch.due, now + 10 * MIN);
  assert.equal(patch.notified, false);
  assert.equal(snoozePatch(now, 30).due, now + 30 * MIN);
  assert.deepEqual(dueNow([task({ ...patch, notified: true })], now + 11 * MIN), [], "still marked shown until the patch is applied");
  assert.equal(dueNow([task({ ...patch })], now + 11 * MIN).length, 1);
});

test("datetime-local round trip, and bad input is rejected", () => {
  const t = at(2026, 12, 10, 9, 5);
  assert.equal(toLocalInput(t), "2026-12-10T09:05");
  assert.equal(fromLocalInput("2026-12-10T09:05"), t);
  assert.equal(fromLocalInput(""), null);
  assert.equal(fromLocalInput("not a date"), null);
});
