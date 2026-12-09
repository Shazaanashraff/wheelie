# Architecture

Wheelie is a [Tauri 2](https://tauri.app) app: a small Rust core hosting a web UI in the system webview (WebView2 on Windows, WebKitGTK on Linux). The UI is plain TypeScript with no framework.

## Three windows

| Window | Entry | Purpose |
| --- | --- | --- |
| **Overlay** (`main`) | `index.html`, `src/overlay/main.ts` | The wheel and tool panels. Transparent, always on top, no taskbar entry, shown only while in use. Starts instantly and stays out of the way. |
| **App** (`studio`) | `studio.html`, `src/studio/main.ts` | A normal window for everything that is customised: themes, ring slots, tool library, voice, startup. Closing it hides it; Quit is in the tray. |
| **Reminder** (`toast`) | `toast.html`, `src/toast/main.ts` | The pop-up for to-do reminders. Transparent, always on top, not focusable, hidden until a task reaches its time. |

All load the same styles and share one settings store. The app writes settings to `localStorage`; the other windows listen for the `storage` event and re-apply them, so changes show up on the wheel immediately and without any message passing through Rust.

## Reminders

A to-do can carry a reminder time (`due` on the saved item; `tools/todoDue.ts` has the pure logic and is unit tested). The overlay cannot show the pop-up, because it is a fixed window that is moved around the ring on every open, so reminders have a window of their own. The **toast page loads at start-up and owns the whole feature**: once a second it looks for tasks that are past their time and not yet shown, marks them shown, and draws a card for each (Done, Snooze, Open list, dismiss; hovering pauses the countdown). Rust only places the window (`toast.rs`): the page measures its cards and calls `toast_layout` with the size, the chosen position (six spots), the distance from the edge and which screen, and Rust puts it there inside the monitor's work area, so the bottom spots clear the taskbar, then shows it without taking focus. The Reminders page in the app changes the position and the like through the same settings store; "Send a test" is just a `todo.test` key written to `localStorage` that the toast page reacts to. The to-do panel and the toast page both edit the same saved list from different webviews, so each action reads the list before writing (`updateItems`).

## How the wheel opens

```
Windows ─► low-level keyboard/mouse hook (hook_win.rs)        ┐
Linux   ─► X11 key and button grabs on the root (hook_x11.rs) ┴► trigger.rs   pure state machine: hold, release, tap, cancel
                    └► main.rs  moves the overlay under the cursor, shows it, and
                                streams pointer positions as events
                          └► overlay UI (ring.ts)  draws the ring, tracks the hovered slice
```

- **`trigger.rs`** decides *what the input means* (a hold, a tap, a release) and contains no OS calls, so it is unit tested.
- **`hook_win.rs`** is the thin Windows layer that feeds it. It only looks at Space, Alt and the chosen mouse button.
- **`hook_x11.rs`** does the same on Linux. X has no hook that sees every key and swallows some, so it asks the server for passive grabs of exactly the chosen shortcut and button (a grab is how a press is swallowed), reads the pointer by polling while the trigger is held, and sees outside clicks through XInput2 raw events. While the ring waits for a click it also grabs 1 to 8 and Esc. It sleeps in `poll(2)` and costs nothing otherwise. If another app already holds the shortcut the grab fails, and that is how `hotkey.rs` knows to warn. `x11util.rs` has the rest of the X11 calls (paste through XTEST, moving the pointer).
- The overlay is not focused when the ring opens, so the UI cannot read the mouse itself. Rust streams pointer positions to it as `ring:move` events instead.
- Near a screen edge, the ring is moved fully on-screen and the cursor is moved to its centre.
- On release, the slice under the pointer is chosen: a **tool** opens its panel; a **launcher** opens its app, folder or link straight away.

## The centre of the ring

The hub shows one of two things, and swaps between them on a spring as you move across slices:

- **The character** (`overlay/mascot.ts`): a pixel sprite defined once in `overlay/sprite.ts` and tinted with the accent. Everything it does is in whole pixels, like an old sprite: the pointer turns its eyes by a pixel (`mascotmath.ts` maps pointer distance to a gaze and quantises it, tested), timers schedule blinks and hops, and on launch it builds itself up row by row and plays a short look-around, which any real pointer movement cancels. Motion level gates it: Full does everything, Subtle only blinks, Off is static.
- **The tool's info** (`tools/glance.ts`): each slice carries a `glance()` returning a headline, a line under it and an optional 0 to 1 progress. `glance.ts` is a pure function of the stored data and the clock, so it is unit tested; `glanceLive.ts` supplies the real store and fetches what the store lacks (notes, clipboard) when the ring opens. Glances flagged `live` (a running timer) are refreshed four times a second while hovered.

## Source layout

```
src-tauri/src/
  trigger.rs     Hold/release logic as a pure state machine (tested, no OS calls)
  hook_win.rs    Windows low-level keyboard and mouse hooks feeding trigger.rs
  hook_x11.rs    The Linux equivalent: X11 grabs, XInput2 raw clicks (tested against a virtual X server)
  x11util.rs     X11 helpers: key lookup, Ctrl+V and pointer moves through XTEST, shortcut probing
  winutil.rs     Per-OS helpers: focus handling, paste (Ctrl+V injection), clipboard checks
  launch.rs      Starting apps, folders and links: ShellExecute on Windows, xdg-open or a command on Linux
  clip.rs        Clipboard history thread (memory only)
  notes_core.rs  Notes as .txt files: list/read/write/delete (tested, path-traversal safe)
  notes.rs       Tauri commands wrapping notes_core
  main.rs        Overlay placement, app window, tray, launch at login, commands

src/
  core/          Shared by every window
  toast.rs       Where the reminder pop-up goes: corner maths (tested) and the show/hide commands
    model.ts       Settings and the slot model, with migration from older settings
    themes.ts      Theme palettes, accent and contrast logic, applying appearance
    motion.ts      Spring physics: live springs, and springs baked into CSS easings
    icons.ts       The animated icon set (tools, launchers, UI glyphs)
    bridge.ts      The only seam to Rust; simulated in a plain browser
    store.ts, settingsStore.ts   Persistence
    dom.ts, ui.ts  Tiny DOM builder; segmented control, switch, list rows
  overlay/       The wheel
    main.ts        Ring/panel state machine, slot activation
    ring.ts        Ring engine: springs, hover lean, Dock-style pull, tilt, launch/choose, the hub
    mascot.ts      The Wheelie character in the hub
    sprite.ts      The character's pixels, shared with the icon generator
    mark.ts        The same character as a small static mark (the sidebar brand)
    mascotmath.ts  Where it looks and when it blinks or hops (tested)
    ringmath.ts    Geometry: hit-testing, pointer influence (tested)
    layout.ts      Placing a panel on screen (tested)
    panelmotion.ts Panel open/close motion, shared with the gallery
  studio/        The app window: shell, live ring preview, one file per page
  tools/         One file per tool; registry.ts is the library; glance.ts is what the hub shows for each
  voice/         Recorder, Whisper worker, dictation controller
  styles/        base.css, icons.css
```
  toast/         The reminder pop-up window

## Theming

A theme is a `Palette` in `core/themes.ts`: background and text colours, how slices are filled, and the theme's **own accent**. `applyAppearance()` turns the palette and the user's settings into CSS custom properties on the root element, and the stylesheets only ever use those:

| Variable | Meaning |
| --- | --- |
| `--bg`, `--bg2`, `--bg3`, `--line` | Surfaces and borders, from the lightest to the most raised |
| `--fg`, `--muted` | Text |
| `--accent` | The user's chosen accent, or else the theme's own |
| `--on-accent` | White or near-black, whichever reads better on `--accent` (3:1 contrast) |
| `--seg`, `--seg-line` | Wheel slice fill and edge |

The accent setting is an empty string by default, meaning *follow the theme*. Picking a colour overrides it; the **theme default** swatch clears it again.

## Icons

Icons are 24x24 SVG strings in `core/icons.ts`, built with `ic(id, size)`. Colour, weight and the duotone fill come from CSS variables. **All tool and launcher icons share one colour**: they carry the `ic-tool` class, and `styles/icons.css` sets it (theme text colour by default; accent or per-tool colours if the user chooses). Components must not recolour icons themselves. Parts that animate carry a class (`.k`, `.hand`, `.shackle`) and the motion lives in `icons.css`.

## Motion

Motion is built on spring physics rather than fixed curves, so it carries momentum and can be redirected mid-flight.

- **Live springs** (`Spring`, stepped by one shared animation loop) drive the wheel: hover lean, the Dock-style pull on neighbouring slices, ring tilt and the choose/dissolve.
- **Baked springs** turn a spring into a CSS `linear()` easing plus its settle time, exposed as `--spring`, `--spring-snappy` and `--spring-bouncy`, so ordinary CSS transitions get the same feel.
- A global level (**Full**, **Subtle**, **Off**) and the Windows reduced-motion setting scale all of it down.

## The app icon

The icon is the character, drawn from `overlay/sprite.ts` by `scripts/make-icons.mjs` (`npm run icons`), which writes every PNG and the `.ico` in `src-tauri/icons` with no dependencies. Pixel art goes soft when resized, so each size is drawn at a whole number of icon pixels per sprite pixel: sizes up to 48 px are the bare character (it stays readable in the tray), larger ones sit on a rounded dark tile. Change the sprite, run the script, and the character, tray icon, installer and sidebar all change together.

## Where data lives

See [installation.md](installation.md#where-your-data-lives) for locations and [SECURITY.md](../SECURITY.md) for what is and is not collected (nothing is).
