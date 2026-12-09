import { h, icon, uid } from "../core/dom.ts";
import { UI_ICONS } from "../core/icons.ts";
import type { Tool } from "./types.ts";
import { dueLabel, fromLocalInput, isOverdue, loadItems, presets, saveItems, toLocalInput, type Item } from "./todoDue.ts";

export const todo: Tool = {
  id: "todo",
  name: "To-do",
  desc: "A quick checklist, with reminders",
  size: [380, 500],
  mount(root) {
    let items = loadItems();
    /** The reminder chosen for the task being typed, and whether its choices are showing. */
    let draft: number | null = null;
    let addOpen = false;
    /** The task whose reminder chips are open, if any. */
    let editing: string | null = null;

    // The reminder pop-up window changes this list too (done, snoozed), so every action reads
    // the saved list first rather than writing back a stale copy.
    const change = (fn: (list: Item[]) => Item[]) => {
      items = fn(loadItems());
      saveItems(items);
      render();
    };
    const patch = (id: string, p: Partial<Item>) => change((l) => l.map((x) => (x.id === id ? { ...x, ...p } : x)));

    const input = h("input", { class: "input", placeholder: "Add a task and press Enter", autocomplete: "off" });
    const list = h("div", { class: "todo-list" });
    const count = h("span", {});
    const addChips = h("div", { class: "todo-remind", hidden: true });
    const addBell = h("button", { class: "icon-btn todo-bell", "aria-label": "Set a reminder for the new task", onClick: () => ((addOpen = !addOpen), renderAddChips()) }, icon(UI_ICONS.bell, 16));

    /** "Remind me" choices. Calls back with a time, or null for no reminder. */
    function chips(current: number | null, onPick: (due: number | null) => void): HTMLElement {
      const wrap = h("div", { class: "todo-chips" });
      const custom = h("input", { class: "input todo-when", type: "datetime-local", "aria-label": "Reminder time" });
      const row = h("div", { class: "todo-pick", hidden: true }, custom);
      const set = h("button", { class: "btn primary", textContent: "Set" });
      set.style.minWidth = "0";
      set.addEventListener("click", () => {
        const t = fromLocalInput(custom.value);
        if (t == null || t <= Date.now()) {
          custom.setAttribute("aria-invalid", "true");
          return;
        }
        onPick(t);
      });
      custom.addEventListener("input", () => custom.removeAttribute("aria-invalid"));
      row.append(set);

      const now = Date.now();
      const pick = h("button", {
        class: "chip",
        textContent: "Pick a time…",
        onClick: () => {
          row.hidden = !row.hidden;
          if (!row.hidden) {
            custom.value = toLocalInput(current ?? now + 60 * 60_000);
            custom.focus();
          }
        },
      });
      wrap.append(
        h("button", { class: "chip" + (current == null ? " on" : ""), textContent: "No reminder", onClick: () => onPick(null) }),
        // A chip reads as chosen when the saved time is the one it would give right now (a moment ago, really).
        ...presets(now).map((p) => h("button", { class: "chip" + (current != null && Math.abs(current - p.due) < 2000 ? " on" : ""), textContent: p.label, onClick: () => onPick(p.due) })),
        pick,
      );
      return h("div", {}, wrap, row);
    }

    function renderAddChips() {
      addBell.classList.toggle("on", draft != null);
      addBell.title = draft == null ? "Set a reminder for this task" : `Reminder ${dueLabel(draft, Date.now()).toLowerCase()}`;
      addBell.setAttribute("aria-expanded", String(addOpen));
      addChips.hidden = !addOpen;
      if (!addOpen) return;
      addChips.replaceChildren(h("div", { class: "todo-remind-label" }, draft == null ? "Remind me" : `Remind me ${dueLabel(draft, Date.now()).toLowerCase()}`), chips(draft, (d) => ((draft = d), renderAddChips(), input.focus())));
    }

    function render() {
      const now = Date.now();
      list.replaceChildren(
        ...items.map((it) => {
          const overdue = isOverdue(it, now);
          const open = editing === it.id;
          return h(
            "div",
            { class: "todo-block" },
            h(
              "div",
              { class: "todo-item" + (it.done ? " done" : "") + (overdue ? " overdue" : "") },
              h("input", {
                type: "checkbox",
                checked: it.done,
                // Finishing a task also marks its reminder as shown, so un-ticking it later does not fire it.
                onChange: () => patch(it.id, { done: !it.done, notified: true }),
              }),
              h("span", { class: "todo-text" }, it.text),
              it.due != null && !it.done ? h("span", { class: "todo-due" + (overdue ? " overdue" : "") }, dueLabel(it.due, now)) : null,
              h(
                "button",
                { class: "icon-btn" + (it.due != null && !it.done ? " on" : ""), title: it.due != null ? "Change reminder" : "Set a reminder", "aria-expanded": String(open), onClick: () => ((editing = open ? null : it.id), render()) },
                icon(UI_ICONS.bell, 14),
              ),
              h("button", { class: "icon-btn", title: "Delete", onClick: () => change((l) => l.filter((x) => x.id !== it.id)) }, icon(UI_ICONS.close, 14)),
            ),
            open
              ? h(
                  "div",
                  { class: "todo-edit" },
                  chips(it.due ?? null, (d) => {
                    editing = null;
                    patch(it.id, d == null ? { due: undefined, notified: undefined } : { due: d, notified: false });
                  }),
                )
              : null,
          );
        }),
      );
      if (!items.length) list.append(h("div", { class: "empty" }, "Nothing to do. Nice."));
      const left = items.filter((i) => !i.done).length;
      count.textContent = items.length ? `${left} left` : "";
      // Opened choices can land below the fold of a full list: bring them into view.
      list.querySelector(".todo-edit")?.scrollIntoView({ block: "nearest" });
    }

    input.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      const text = input.value.trim();
      if (!text) return;
      const item: Item = { id: uid(), text, done: false };
      if (draft != null) item.due = draft;
      input.value = "";
      draft = null;
      addOpen = false;
      renderAddChips();
      change((l) => [item, ...l]);
    });

    root.append(
      h("div", { class: "pad row" }, input, addBell),
      addChips,
      list,
      h(
        "div",
        { class: "foot" },
        count,
        h("button", { class: "link", textContent: "Clear completed", onClick: () => change((l) => l.filter((i) => !i.done)) }),
      ),
    );
    renderAddChips();
    render();
    queueMicrotask(() => input.focus());

    // The pop-up window can finish or snooze a task while this panel is open, and the
    // "in 12 min" labels drift as time passes.
    const onStorage = (e: StorageEvent) => {
      if (e.key !== null && e.key !== "wheelie:todo.items") return;
      items = loadItems();
      render();
    };
    window.addEventListener("storage", onStorage);
    const tick = window.setInterval(() => editing === null && render(), 15_000);
    return () => {
      window.removeEventListener("storage", onStorage);
      clearInterval(tick);
    };
  },
};
