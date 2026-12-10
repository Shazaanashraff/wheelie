import "../styles/base.css";
import "../styles/icons.css";
import { inTauri, installDevTrigger, invoke, listen } from "../core/bridge.ts";
import { h, icon } from "../core/dom.ts";
import { ic, UI_ICONS } from "../core/icons.ts";
import { placePanel, type Box } from "./layout.ts";
import { ringSlots, type Settings, type Slot } from "../core/model.ts";
import { loop, setMotionLevel } from "../core/motion.ts";
import { panelIn, panelOut } from "./panelmotion.ts";
import { hitTest, renderRing, type RingView, type Slice } from "./ring.ts";
import { clickTest } from "./ringmath.ts";
import { loadSettings } from "../core/settingsStore.ts";
import { applyAppearance } from "../core/themes.ts";
import { watchAlarms } from "../tools/clock.ts";
import { refreshExtras } from "../tools/glanceLive.ts";
import { LIBRARY, sliceOf } from "../tools/registry.ts";
import type { Tool, ToolCtx } from "../tools/types.ts";

/**
 * The overlay: the quick-touch half of Wheelie. A fixed-size transparent window that shows
 * the ring while you hold the trigger and a tool panel after you choose. Everything that is
 * customised (themes, tools, startup) lives in the Wheelie app window, not here.
 */

const byId = new Map<string, Tool>(LIBRARY.map((t) => [t.id, t]));

const ringEl = document.getElementById("ring")!;
const panelEl = document.getElementById("panel")!;

type Mode = "idle" | "ring" | "panel";
interface OpenPayload {
  x: number;
  y: number;
  bx0: number;
  by0: number;
  bx1: number;
  by1: number;
  /** The monitor's DPI scale (older callers and the browser preview leave it out). */
  scale?: number;
}

let mode: Mode = "idle";
let settings: Settings = loadSettings();
let slices: Slice[] = [];
let shown: Slot[] = [];
let view: RingView | null = null;
let center = { x: 350, y: 350 };
let screenBox: Box = { x0: -1e5, y0: -1e5, x1: 1e5, y1: 1e5 };
let openedAt = 0;
let sticky = false;
let stickyAt = 0;
let hover = -1;
let cleanup: void | (() => void);
let panelOpenedAt = 0;
/** While true (mic prompt, eyedropper...) losing focus must not close the panel. */
let pinned = false;
let enterTimer: number | undefined;
/** Bumped whenever something new opens, so a slow "closing" animation never hides a newer one. */
let epoch = 0;

/**
 * A tap-and-release (under this) with nothing pointed at keeps the ring open instead of cancelling.
 * Pressing a three-key shortcut takes longer than a mouse click, so this is not stingy.
 */
const TAP_MS = 450;

const dpr = () => window.devicePixelRatio || 1;
/** Physical px per CSS px for the monitor the overlay is on, as Rust last reported it. */
let scale = dpr();

/**
 * Tell the input hooks what is showing. While the ring waits for a click they answer number
 * keys and Esc themselves, and while the ring is up (held or waiting) or a panel is open, a click
 * outside the window closes it. Both work even when Windows refused to give the overlay focus.
 */
const tell = (m: "idle" | "held" | "sticky" | "panel") => void invoke("overlay_mode", { mode: m });

function currentSlices(): Slice[] {
  shown = ringSlots(settings.slots).filter((s) => s.kind === "launch" || byId.has(s.id));
  return shown.map((s) => sliceOf(s)!); // every shown slot is a launcher or a tool that exists
}

function applySettings() {
  settings = loadSettings();
  applyAppearance(settings);
  setMotionLevel(settings.motion);
  void invoke("set_trigger_config", { keyboard: settings.keyboard, mouse: settings.mouse, openAt: settings.openAt });
  void invoke("set_auto_update", { on: settings.autoUpdate });
}

const ctx: ToolCtx = {
  hide: () => void hide(),
  settingsChanged: applySettings,
  keepOpen(on) {
    pinned = on;
  },
};

function setPlacement(p: OpenPayload) {
  scale = typeof p.scale === "number" && p.scale > 0 ? p.scale : dpr();
  const k = scale;
  center = { x: p.x / k, y: p.y / k };
  const b = (v: number | undefined, fallback: number) => (typeof v === "number" ? v / k : fallback);
  screenBox = { x0: b(p.bx0, -1e5), y0: b(p.by0, -1e5), x1: b(p.bx1, 1e5), y1: b(p.by1, 1e5) };
}

// ----- leaving -----------------------------------------------------------------

function runPanelCleanup() {
  if (typeof cleanup === "function") cleanup();
  cleanup = undefined;
}

async function hide() {
  if (mode === "idle") return;
  const was = mode;
  const mine = ++epoch;
  mode = "idle";
  pinned = false;
  sticky = false;
  tell("idle");
  runPanelCleanup();
  await (was === "panel" ? panelOut(panelEl) : view ? view.close() : Promise.resolve());
  if (mine !== epoch) return; // something opened while we were animating out
  view?.destroy();
  view = null;
  panelEl.replaceChildren();
  ringEl.hidden = true;
  panelEl.hidden = true;
  void invoke("hide_window");
}

// ----- ring ---------------------------------------------------------------

function openRing(p: OpenPayload) {
  epoch++;
  runPanelCleanup();
  panelEl.getAnimations().forEach((a) => a.cancel());
  panelEl.hidden = true;
  panelEl.replaceChildren();
  view?.destroy();
  pinned = false;
  setPlacement(p);
  slices = currentSlices();
  mode = "ring";
  openedAt = performance.now();
  sticky = false;
  tell("held");
  hover = -1;
  ringEl.hidden = false;
  view = renderRing(ringEl, slices, center.x, center.y);
  void refreshExtras(); // notes and clipboard for the hub; arrives while the ring is up
}

function pointerAt(x: number, y: number) {
  if (mode !== "ring" || !view) return;
  const dx = x - center.x;
  const dy = y - center.y;
  hover = hitTest(dx, dy, slices.length);
  view.setPointer(dx, dy);
  view.setHover(hover);
}

/** Run what is in a ring slot: open a tool panel, or launch an app/link and get out of the way. */
async function activate(index: number) {
  const slot = shown[index];
  const v = view;
  if (!slot || !v || mode !== "ring") return;
  sticky = false;
  tell("held"); // the choice is made: number keys are no longer ours
  const from = v.slicePoint(index);
  const committing = v.commit(index);
  if (slot.kind === "tool") {
    openTool(slot.id, from);
    await committing;
    if ((mode as Mode) === "panel" && view === v) {
      v.destroy();
      view = null;
      ringEl.hidden = true;
    }
    return;
  }
  void invoke("open_target", { target: slot.target });
  await committing;
  mode = "ring"; // hide() expects to be leaving something
  void hide();
}

function releaseRing() {
  if (mode !== "ring") return;
  if (hover >= 0) return void activate(hover);
  if (performance.now() - openedAt < TAP_MS) {
    // Quick tap: keep the ring up so you can click a tool or press its number.
    sticky = true;
    stickyAt = performance.now();
    tell("sticky");
    void invoke("focus_window");
    return;
  }
  void hide();
}

/**
 * A click (or a second press of the trigger) while the ring is up, whether the trigger is still
 * held or the ring waits after a tap: run the slice under it, or close.
 */
function pickAt(x: number, y: number) {
  if (mode !== "ring") return;
  const i = clickTest(x - center.x, y - center.y, slices.length);
  if (i >= 0) void activate(i);
  else void hide();
}

// ----- panels ---------------------------------------------------------------

function openTool(id: string, from?: { x: number; y: number }) {
  const tool = byId.get(id);
  if (!tool) return;
  epoch++;
  runPanelCleanup();
  mode = "panel";
  sticky = false;
  pinned = false;
  tell("panel");
  panelEl.hidden = false;
  panelEl.getAnimations().forEach((a) => a.cancel());
  panelOpenedAt = performance.now();

  const body = h("div", { class: "panel-body enter" });
  clearTimeout(enterTimer);
  enterTimer = window.setTimeout(() => body.classList.remove("enter"), 800); // stagger only the first paint, not later re-renders
  const headIcon = h("span", { class: "panel-icon anim-play" }, ic(tool.id, 18));
  setTimeout(() => headIcon.classList.remove("anim-play"), 1300); // the icon plays once as the panel opens
  panelEl.replaceChildren(
    h(
      "div",
      { class: "panel-head", "data-tauri-drag-region": "" },
      headIcon,
      h("span", { class: "panel-title" }, tool.name),
      h("button", { class: "icon-btn", title: "Close (Esc)", onClick: () => void hide() }, icon(UI_ICONS.close, 16)),
    ),
    body,
  );
  const rect = placePanel(center, { w: tool.size[0], h: tool.size[1] }, screenBox, { w: window.innerWidth, h: window.innerHeight });
  Object.assign(panelEl.style, { left: `${rect.x}px`, top: `${rect.y}px`, width: `${rect.w}px`, height: `${rect.h}px` });
  try {
    cleanup = tool.mount(body, ctx);
  } catch (err) {
    // Show what went wrong rather than an empty panel that looks like nothing opened.
    console.error(`wheelie: ${tool.id} failed to open`, err);
    body.replaceChildren(h("p", { class: "notice" }, `${tool.name} could not open: ${err instanceof Error ? err.message : String(err)}`));
  }
  panelIn(panelEl, rect, from);
  void invoke("focus_window");
}

/** Open a tool without the ring (a timer went off). */
async function openToolCentered(id: string) {
  const p = await invoke<OpenPayload | null>("overlay_prepare");
  if (!p) return;
  setPlacement(p);
  ringEl.hidden = true;
  view?.destroy();
  view = null;
  openTool(id);
}

// ----- wiring -----------------------------------------------------------------

window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && mode !== "idle") {
    e.preventDefault();
    void hide();
    return;
  }
  if (mode === "ring" && /^[1-8]$/.test(e.key)) {
    // Swallow the keystroke: the tool we are about to open focuses an input,
    // and the key's default action would otherwise type the digit into it.
    e.preventDefault();
    const i = Number(e.key) - 1;
    if (i < slices.length) void activate(i);
  }
});

// While the key/button is held, pointer position comes from Rust (the window
// is not focused). Once focused (tap mode) the DOM events take over.
window.addEventListener("pointermove", (e) => pointerAt(e.clientX, e.clientY));

// Click a slice to run it, whether the trigger is held or the ring waits after a tap; clicking the
// hub or anywhere off the ring closes it.
document.addEventListener("click", (e) => pickAt(e.clientX, e.clientY));

// Clicking outside the panel (the window around it is transparent) dismisses it.
document.addEventListener("pointerdown", (e) => {
  if (mode === "panel" && !panelEl.contains(e.target as Node) && performance.now() - panelOpenedAt > 250) void hide();
});

// Clicking another app dismisses the panel or the waiting ring too (ignoring focus churn right
// after opening).
window.addEventListener("blur", () => {
  if (mode === "panel" && !pinned && performance.now() - panelOpenedAt > 500) void hide();
  else if (mode === "ring" && sticky && performance.now() - stickyAt > 300) void hide();
});

// Settings are changed in the Wheelie app window; pick them up live.
window.addEventListener("storage", (e) => {
  if (e.key === null || e.key === "wheelie:settings") applySettings();
});

void listen<OpenPayload>("ring:open", openRing);
void listen<{ x: number; y: number }>("ring:move", (p) => pointerAt(p.x / scale, p.y / scale));
void listen("ring:close", releaseRing);
// From the input hooks, see tell(): the trigger pressed again over the waiting ring, a number
// key or Esc while it waits, and a click outside the window.
void listen<{ x: number; y: number }>("ring:press", (p) => pickAt(p.x / scale, p.y / scale));
void listen<number>("ring:pick", (i) => {
  if (mode === "ring" && sticky && i < slices.length) void activate(i);
});
void listen("overlay:escape", () => void hide());
void listen("overlay:outside", () => {
  if (mode === "ring") void hide();
  else if (mode === "panel" && !pinned && performance.now() - panelOpenedAt > 250) void hide();
});
void listen<string>("app:open-tool", (id) => void openToolCentered(id));

installDevTrigger();
// Browser-only: lets previews and tests step the springs by hand, frame by frame.
if (!inTauri) (window as any).__motion = { loop };
applySettings();
watchAlarms(() => void openToolCentered("clock"));
