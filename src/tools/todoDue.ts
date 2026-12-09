/**
 * Reminder times for the to-do list. Pure functions (plus a thin read-modify-write layer over the
 * store), shared by the to-do panel and the pop-up window, which run in different webviews and
 * both change the same saved list.
 */
import { store } from "../core/store.ts";

export interface Item {
  id: string;
  text: string;
  done: boolean;
  /** When the reminder fires, as epoch ms. Tasks saved before reminders existed have none. */
  due?: number;
  /** True once the pop-up has been shown for the current `due`, so it fires only once. */
  notified?: boolean;
}

const MIN = 60_000;
const KEY = "todo.items";

export interface Preset {
  id: string;
  label: string;
  due: number;
}

const at = (now: number, dayOffset: number, hour: number): number => {
  const d = new Date(now);
  d.setDate(d.getDate() + dayOffset);
  d.setHours(hour, 0, 0, 0);
  return d.getTime();
};

/** The quick choices on offer right now. "Tonight" disappears once 6 PM is nearly here. */
export function presets(now: number): Preset[] {
  const out: Preset[] = [
    { id: "10m", label: "In 10 min", due: now + 10 * MIN },
    { id: "30m", label: "In 30 min", due: now + 30 * MIN },
    { id: "1h", label: "In 1 hour", due: now + 60 * MIN },
  ];
  const tonight = at(now, 0, 18);
  if (tonight - now > 5 * MIN) out.push({ id: "tonight", label: "Tonight 6 PM", due: tonight });
  out.push({ id: "tomorrow", label: "Tomorrow 9 AM", due: at(now, 1, 9) });
  return out;
}

const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const dateFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });

const span = (ms: number): string => {
  const m = Math.floor(ms / MIN);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return h < 48 ? `${h} h` : `${Math.floor(h / 24)} d`;
};

const dayStart = (t: number) => new Date(t).setHours(0, 0, 0, 0);

/** "in 12 min", "overdue 5 min", "Today 3:00 PM", "Tomorrow 9:00 AM", "Fri 12 Dec 9:00 AM". */
export function dueLabel(due: number, now: number): string {
  const diff = due - now;
  if (diff <= 0) return -diff < MIN ? "due now" : `overdue ${span(-diff)}`;
  // Counting down rounds up, so a reminder set "in 30 min" a moment ago still reads 30.
  if (diff < 60 * MIN) return diff < MIN ? "in under a min" : `in ${Math.ceil(diff / MIN)} min`;
  const days = Math.round((dayStart(due) - dayStart(now)) / 86_400_000);
  const time = timeFmt.format(due);
  if (days === 0) return `Today ${time}`;
  if (days === 1) return `Tomorrow ${time}`;
  return `${dateFmt.format(due)} ${time}`;
}

export const isOverdue = (it: Item, now: number): boolean => !it.done && it.due != null && it.due <= now;

/** The tasks whose pop-up should fire now: unfinished, past their time, not shown yet. */
export const dueNow = (items: readonly Item[], now: number): Item[] => items.filter((it) => !it.done && it.due != null && it.due <= now && !it.notified);

/** The change that pushes a task's reminder back and lets it fire again. */
export const snoozePatch = (now: number, minutes = 10): Partial<Item> => ({ due: now + minutes * MIN, notified: false });

/** `<input type="datetime-local">` speaks local "YYYY-MM-DDTHH:mm". */
export function toLocalInput(ms: number): string {
  const d = new Date(ms);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** Epoch ms for a datetime-local value, or null if it is empty or not a date. */
export function fromLocalInput(value: string): number | null {
  if (!value) return null;
  const t = new Date(value).getTime();
  return Number.isFinite(t) ? t : null;
}

// ----- saved list ---------------------------------------------------------------
// Always read before writing: the to-do panel and the pop-up window each hold their own copy, and
// a stale copy written back would undo the other's change (a snooze, a "done").

export const loadItems = (): Item[] => store.get<Item[]>(KEY, []);
export const saveItems = (items: Item[]): void => store.set(KEY, items);

export function updateItems(ids: readonly string[], patch: Partial<Item>): void {
  const items = loadItems();
  let changed = false;
  for (const it of items) {
    if (ids.includes(it.id)) {
      Object.assign(it, patch);
      changed = true;
    }
  }
  if (changed) saveItems(items);
}
