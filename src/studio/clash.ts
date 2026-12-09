import { invoke } from "../core/bridge.ts";
import { clashAdvice, type ClashAdvice, type ShortcutStatus } from "../core/clash.ts";
import { h } from "../core/dom.ts";
import { KEYBOARD_LABELS } from "../core/model.ts";
import type { StudioCtx } from "./ctx.ts";

/**
 * Ask Rust which keyboard shortcuts other apps hold, now and whenever the window comes back
 * into focus (the user may have just changed PowerToys, say). Returns a stop function.
 */
export function watchShortcuts(cb: (s: ShortcutStatus[]) => void): () => void {
  let live = true;
  const check = () => void invoke<ShortcutStatus[] | undefined>("shortcut_status").then((s) => live && cb(s ?? []));
  check();
  window.addEventListener("focus", check);
  return () => {
    live = false;
    window.removeEventListener("focus", check);
  };
}

/**
 * A warning card, shown only while another app uses Wheelie's keyboard shortcut. It explains
 * the clash and offers to switch to a free shortcut. `onSwitch` lets the page redraw itself.
 */
export function shortcutNotice(ctx: StudioCtx, onSwitch?: () => void): { el: HTMLElement; refresh: () => void; destroy: () => void } {
  const el = h("div", { class: "clash card", role: "alert", hidden: true });
  let last: ShortcutStatus[] = [];
  // Set once, on Linux, when the desktop session cannot give Wheelie everything it needs.
  let session: ClashAdvice | null = null;
  void invoke<string | undefined>("session_notice").then((body) => {
    if (!body) return;
    session = { title: "Wheelie works best on an X11 session", body, switchTo: null };
    draw();
  });
  const draw = () => {
    const advice = clashAdvice(ctx.settings.keyboard, last) ?? session;
    el.hidden = !advice;
    if (!advice) return el.replaceChildren();
    const to = advice.switchTo;
    el.replaceChildren(
      h("span", { class: "clash-mark", "aria-hidden": "true" }, "!"),
      h("div", { class: "clash-text" }, h("strong", {}, advice.title), h("p", {}, advice.body)),
    );
    if (to) {
      const use = () => {
        ctx.update({ keyboard: to });
        draw();
        onSwitch?.();
      };
      el.append(h("button", { class: "btn primary", onClick: use }, `Use ${KEYBOARD_LABELS[to]}`));
    }
  };
  const stop = watchShortcuts((s) => {
    last = s;
    draw();
  });
  return { el, refresh: draw, destroy: stop };
}
