import { h } from "../../core/dom.ts";
import { TOAST_MARGIN_MAX, TOAST_POSITIONS, type ToastPos, type ToastScreen } from "../../core/model.ts";
import { store } from "../../core/store.ts";
import { group, row, select, toggle } from "../../core/ui.ts";
import type { Page, StudioCtx } from "../ctx.ts";

const POS_LABELS: Record<ToastPos, string> = {
  "top-left": "Top left",
  "top-center": "Top centre",
  "top-right": "Top right",
  "bottom-left": "Bottom left",
  "bottom-center": "Bottom centre",
  "bottom-right": "Bottom right",
};

const STAYS: [string, string][] = [["5", "5 seconds"], ["10", "10 seconds"], ["30", "30 seconds"], ["0", "Until I dismiss it"]];

/** A small screen with six spots on it. Click one to put the pop-up there. */
function positionPicker(current: ToastPos, onPick: (p: ToastPos) => void): HTMLElement {
  const buttons = new Map<ToastPos, HTMLButtonElement>();
  const wrap = h("div", { class: "pos-picker", role: "radiogroup", "aria-label": "Pop-up position" });
  for (const p of TOAST_POSITIONS) {
    const [v, side] = p.split("-");
    const b = h("button", {
      class: `pos-spot ${v} ${side}` + (p === current ? " on" : ""),
      role: "radio",
      "aria-checked": String(p === current),
      title: POS_LABELS[p],
      "aria-label": POS_LABELS[p],
      onClick: () => {
        buttons.forEach((el, k) => {
          el.classList.toggle("on", k === p);
          el.setAttribute("aria-checked", String(k === p));
        });
        onPick(p);
      },
    });
    buttons.set(p, b);
    wrap.append(b);
  }
  return wrap;
}

export function remindersPage(ctx: StudioCtx): Page {
  const body = h("div", { class: "controls wide" });

  function render() {
    const s = ctx.settings;

    const margin = h("input", { type: "range", class: "range", min: "0", max: String(TOAST_MARGIN_MAX), step: "4", value: String(s.toastMargin), "aria-label": "Distance from the screen edge" });
    const marginValue = h("span", { class: "hint range-value" }, `${s.toastMargin} px`);
    margin.addEventListener("input", () => {
      marginValue.textContent = `${margin.value} px`;
      ctx.update({ toastMargin: Number(margin.value) });
    });

    body.replaceChildren(
      group(
        "Pop-up",
        row("Show reminder pop-ups", toggle(s.toastOn, (v) => ctx.update({ toastOn: v }), "Show reminder pop-ups"), "A card appears when a to-do reaches its reminder time. Set one from the clock button in the To-do tool."),
        row("Position", positionPicker(s.toastPos, (p) => ctx.update({ toastPos: p })), "Click where on the screen it should appear."),
        row("Distance from the edge", h("div", { class: "range-row" }, margin, marginValue)),
        row("Stay on screen", select(String(s.toastStay), STAYS, (v) => ctx.update({ toastStay: Number(v) })), "Hovering over a card pauses the countdown."),
        row("Show on", select<ToastScreen>(s.toastScreen, [["pointer", "The screen with the pointer"], ["main", "The main screen"]], (v) => ctx.update({ toastScreen: v })), "Only matters with more than one monitor."),
        row("Play a sound", toggle(s.toastSound, (v) => ctx.update({ toastSound: v }), "Play a sound")),
        row("Try it", h("button", { class: "btn", onClick: () => store.set("todo.test", Date.now()) }, "Send a test"), "Shows a sample reminder where you have put it. Change the position while it is up to watch it move."),
      ),
    );
  }
  render();

  return {
    el: h("div", { class: "page" }, h("header", { class: "page-head" }, h("h1", {}, "Reminders"), h("p", { class: "lead" }, "Choose where reminder pop-ups for your to-dos appear on the screen.")), body),
  };
}
