/**
 * What to tell people when another app uses Wheelie's keyboard shortcut. Pure, unit tested.
 * The facts come from the Rust side (`shortcut_status`), which checks every shortcut Wheelie
 * offers and names the other app when it can tell.
 */
import { KEYBOARD_LABELS, type Keyboard } from "./model.ts";

export interface ShortcutStatus {
  id: string;
  /** Another app holds this shortcut. */
  taken: boolean;
  /** Which app, when known. */
  owner: string | null;
}

export interface ClashAdvice {
  title: string;
  body: string;
  /** A free shortcut Wheelie could switch to, if there is one. */
  switchTo: Exclude<Keyboard, "off"> | null;
}

const label = (k: string) => KEYBOARD_LABELS[k as keyof typeof KEYBOARD_LABELS] ?? k;

/** Where the other app's shortcut is changed, for the apps we can name. */
const HOW_TO_CHANGE: Record<string, string> = {
  "PowerToys Run": "change PowerToys Run's activation shortcut in PowerToys Settings, or turn PowerToys Run off",
  "Flow Launcher": "change Flow Launcher's hotkey in its settings",
};

export function clashAdvice(current: Keyboard, statuses: readonly ShortcutStatus[]): ClashAdvice | null {
  const mine = statuses.find((s) => s.id === current);
  if (current === "off" || !mine?.taken) return null;
  const who = mine.owner ?? "Another app";
  const free = statuses.find((s) => !s.taken && s.id in KEYBOARD_LABELS);
  const switchTo = free ? (free.id as Exclude<Keyboard, "off">) : null;
  const fix = mine.owner ? HOW_TO_CHANGE[mine.owner] ?? `change the shortcut in ${mine.owner}'s settings` : null;
  const keep = fix ? `To keep ${label(current)} for Wheelie, ${fix}.` : "";
  const instead = switchTo ? `Or switch Wheelie to ${label(switchTo)}, which nothing else uses.` : "Or open the wheel with a mouse button instead.";
  return {
    title: `${who} also uses ${label(current)}`,
    body: `Windows gives the keys to only one of the two apps, so sometimes the wheel opens and sometimes ${mine.owner ?? "the other app"} does. ${keep} ${instead}`.replace(/\s+/g, " ").trim(),
    switchTo,
  };
}

/** A dropdown label that says when a shortcut is already taken. */
export function keyboardOptionLabel(id: Exclude<Keyboard, "off">, statuses: readonly ShortcutStatus[]): string {
  const st = statuses.find((s) => s.id === id);
  if (!st?.taken) return label(id);
  return `${label(id)} (used by ${st.owner ?? "another app"})`;
}
