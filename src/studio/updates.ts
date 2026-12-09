import { invoke, listen } from "../core/bridge.ts";
import { h } from "../core/dom.ts";
import { group, row, toggle } from "../core/ui.ts";
import { describeUpdate, type UpdateStatus } from "../core/update.ts";
import type { StudioCtx } from "./ctx.ts";

/** The Updates group in General: the automatic switch, where things stand, and Check / Install. */
export function updatesGroup(ctx: StudioCtx): { el: HTMLElement; destroy: () => void } {
  const auto = toggle(ctx.settings.autoUpdate, (on) => ctx.update({ autoUpdate: on }), "Install updates automatically");
  const text = h("span", { class: "hint" });
  const button = h("button", { class: "btn" });
  let current: UpdateStatus = { state: "idle", version: null, error: null };

  const draw = (s: UpdateStatus) => {
    current = s;
    const d = describeUpdate(s);
    text.textContent = d.text;
    button.hidden = !d.button;
    button.textContent = d.button ?? "";
    button.className = d.primary ? "btn primary" : "btn";
  };
  button.addEventListener("click", async () => {
    if (current.state === "ready") draw(await invoke<UpdateStatus>("update_install"));
    else {
      draw({ state: "checking", version: null, error: null });
      draw(await invoke<UpdateStatus>("update_check"));
    }
  });

  let stop: (() => void) | undefined;
  let gone = false;
  void listen<UpdateStatus>("update:status", draw).then((un) => (gone ? un() : (stop = un)));
  void invoke<UpdateStatus>("update_status").then((s) => s && draw(s));
  draw(current);

  const status = h("div", { class: "list-row" }, h("div", { class: "list-text" }, h("span", { class: "list-label" }, "Version check"), text), button);
  const el = group(
    "Updates",
    row("Install updates automatically", auto, "Checks GitHub when Wheelie starts and every 6 hours. Updates found later download quietly and install at the next start."),
    status,
  );
  return {
    el,
    destroy: () => {
      gone = true;
      stop?.();
    },
  };
}
