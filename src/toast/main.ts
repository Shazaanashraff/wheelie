import "../styles/base.css";
import "../styles/icons.css";
import "./toast.css";
import { inTauri, invoke } from "../core/bridge.ts";
import { h, icon } from "../core/dom.ts";
import { ic, UI_ICONS } from "../core/icons.ts";
import type { Settings } from "../core/model.ts";
import { loadSettings } from "../core/settingsStore.ts";
import { applyAppearance } from "../core/themes.ts";
import { beep } from "../tools/clock.ts";
import { dueLabel, dueNow, loadItems, snoozePatch, updateItems, type Item } from "../tools/todoDue.ts";

/**
 * The reminder pop-up: a small transparent window that sits in a screen corner. It loads at
 * start-up like the overlay does, checks the to-do list once a second, and when a task reaches its
 * time it shows a card. Rust only places, shows and hides the window (see toast.rs); everything
 * on the cards is here. It shares the saved to-do list and settings with the other windows
 * through localStorage, so "Done" here shows up in the to-do panel, and a position changed in the
 * app moves a card that is already up.
 */

/** Card width, the room around it for the shadow, and how many cards show at once. */
const CARD_W = 340;
const PAD = 10;
const MAX_SHOWN = 3;
const SNOOZE_MIN = 10;
/** How long a card takes to fade out, ms. */
const LEAVE_MS = 160;

interface Card {
  id: string;
  /** A sample from "Send a test" rather than a real task. */
  test: boolean;
  text: string;
  kicker: string;
  /** Total and remaining display time in ms; 0 total means it stays until dismissed. */
  total: number;
  left: number;
  hover: boolean;
  leaving: boolean;
  el?: HTMLElement;
  bar?: HTMLElement;
}

const stack = document.getElementById("stack")!;
let settings: Settings = loadSettings();
let cards: Card[] = [];

function applySettings() {
  settings = loadSettings();
  applyAppearance(settings);
  const [v, side] = settings.toastPos.split("-");
  document.body.dataset.v = v; // cards slide in from the nearest edge
  document.body.dataset.h = side;
  stack.style.width = `${CARD_W + PAD * 2}px`;
  if (!inTauri) devPlace();
}

/** In a plain browser there is no window to move, so the stack is placed in the page instead. */
function devPlace() {
  const [v, side] = settings.toastPos.split("-");
  const gap = `${settings.toastMargin - PAD}px`;
  Object.assign(stack.style, { position: "fixed", top: "auto", bottom: "auto", left: "auto", right: "auto", transform: "none" });
  stack.style[v === "top" ? "top" : "bottom"] = gap;
  if (side === "center") {
    stack.style.left = "50%";
    stack.style.transform = "translateX(-50%)";
  } else stack.style[side as "left" | "right"] = gap;
}

// ----- cards ------------------------------------------------------------------------

function build(c: Card): HTMLElement {
  const actions = c.test
    ? [h("button", { class: "btn primary", onClick: () => dismiss(c) }, "Got it")]
    : [
        h("button", { class: "btn primary", onClick: () => (updateItems([c.id], { done: true, notified: true }), dismiss(c)) }, "Done"),
        h("button", { class: "btn", onClick: () => (updateItems([c.id], snoozePatch(Date.now(), SNOOZE_MIN)), dismiss(c)) }, `Snooze ${SNOOZE_MIN} min`),
        h("button", { class: "btn", onClick: () => (void invoke("toast_open_list"), dismiss(c)) }, "Open list"),
      ];
  c.bar = h("i", {});
  const el = h(
    "div",
    { class: "toast-card enter", role: "alert" },
    h(
      "div",
      { class: "toast-top" },
      h("span", { class: "toast-icon" }, ic("todo", 18)),
      h("div", { class: "toast-main" }, h("div", { class: "toast-kicker" }, c.kicker), h("div", { class: "toast-text" }, c.text)),
      h("button", { class: "icon-btn", title: "Dismiss", "aria-label": "Dismiss", onClick: () => dismiss(c) }, icon(UI_ICONS.close, 14)),
    ),
    h("div", { class: "toast-actions" }, ...actions),
    h("div", { class: "toast-bar", hidden: c.total === 0 }, c.bar),
  );
  el.addEventListener("mouseenter", () => (c.hover = true));
  el.addEventListener("mouseleave", () => (c.hover = false));
  return el;
}

function render() {
  const shown = cards.slice(0, MAX_SHOWN);
  const more = cards.length - shown.length;
  stack.replaceChildren(...shown.map((c) => (c.el ??= build(c))), ...(more > 0 ? [h("div", { class: "toast-more" }, `+${more} more`)] : []));
}

const nextFrame = () => new Promise<void>((r) => requestAnimationFrame(() => r()));

/** Redraw the cards, then size and place the window around them (or hide it when none are left). */
async function sync() {
  render();
  if (!cards.length) {
    void invoke("toast_hide");
    return;
  }
  await nextFrame();
  const height = Math.ceil(stack.getBoundingClientRect().height);
  // Rust puts the window `margin` from the screen edge; the card sits PAD inside it.
  await invoke("toast_layout", { w: CARD_W + PAD * 2, h: height, pos: settings.toastPos, margin: settings.toastMargin - PAD, screen: settings.toastScreen });
  stack.querySelectorAll(".toast-card.enter").forEach((el) => requestAnimationFrame(() => el.classList.remove("enter")));
}

function dismiss(c: Card) {
  if (c.leaving || !cards.includes(c)) return;
  c.leaving = true;
  c.el?.classList.add("leave");
  setTimeout(() => {
    cards = cards.filter((x) => x !== c);
    void sync();
  }, LEAVE_MS);
}

function add(list: Card[]) {
  cards.push(...list);
  if (settings.toastSound) beep();
  void sync();
}

const cardFor = (it: Item, now: number): Card => ({
  id: it.id,
  test: false,
  text: it.text,
  kicker: `To-do · ${dueLabel(it.due ?? now, now)}`,
  total: settings.toastStay * 1000,
  left: settings.toastStay * 1000,
  hover: false,
  leaving: false,
});

// ----- when to show -----------------------------------------------------------------

/** Once a second: show a card for every task that has reached its time. */
function check() {
  const now = Date.now();
  const due = dueNow(loadItems(), now).filter((it) => !cards.some((c) => c.id === it.id));
  if (!due.length) return;
  // Mark them shown first, so a reminder fires once even if the app restarts straight after.
  updateItems(due.map((it) => it.id), { notified: true });
  // With pop-ups switched off the time passes quietly, rather than every missed reminder
  // flooding the screen the moment they are switched back on.
  if (settings.toastOn) add(due.map((it) => cardFor(it, now)));
}

/** "Send a test" in the app. */
function showTest() {
  const total = settings.toastStay * 1000;
  add([{ id: `test-${Date.now()}`, test: true, text: "Send invoice to Acme", kicker: "Test reminder", total, left: total, hover: false, leaving: false }]);
}

/** Counts the visible cards down, and takes them away when their time is up. Hovering pauses it. */
let last = performance.now();
setInterval(() => {
  const now = performance.now();
  const dt = now - last;
  last = now;
  for (const c of cards.slice(0, MAX_SHOWN)) {
    if (c.total === 0 || c.hover || c.leaving) continue;
    c.left -= dt;
    if (c.bar) c.bar.style.transform = `scaleX(${Math.max(0, c.left / c.total)})`;
    if (c.left <= 0) dismiss(c);
  }
}, 100);

setInterval(check, 1000);

window.addEventListener("storage", (e) => {
  if (e.key === null || e.key === "wheelie:settings") {
    applySettings();
    if (cards.length) void sync(); // a new position or distance moves the cards that are up
  } else if (e.key === "wheelie:todo.test" && e.newValue) showTest();
});

applySettings();
check();
