// Draws every flat image the 3D scene needs, from Wheelie's real icon set (src/core/icons.ts):
//   build/tex/win_<id>.png    the screen of each cluttered app window
//   build/tex/slice_<id>.png  the icon and label printed on each ring slice (white, transparent)
// Each image is an HTML page screenshotted by headless Edge/Chrome.
// usage: python timeline.py && node build_textures.mjs
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const { TOOL_ICONS, LAUNCH_ICONS } = await import(pathToFileURL(path.join(here, "../../src/core/icons.ts")).href);
const tl = JSON.parse(fs.readFileSync(path.join(here, "timeline.json"), "utf8"));
const out = path.join(here, "build/tex");
const pages = path.join(here, "build/pages");
fs.mkdirSync(out, { recursive: true });
fs.mkdirSync(pages, { recursive: true });

const BROWSERS = [
  process.env.BROWSER,
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/usr/bin/chromium",
  "/usr/bin/google-chrome",
].filter(Boolean);
const browser = BROWSERS.find((b) => fs.existsSync(b));
if (!browser) throw new Error("No Edge/Chrome found; set BROWSER=/path/to/chrome");

const icon = (id, size, stroke = 1.7, extra = "") =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round" ${extra}>${(TOOL_ICONS[id] ?? LAUNCH_ICONS[id]).replace(/class="f"/g, 'class="f" fill="currentColor" fill-opacity=".16"')}</svg>`;

const FONT = `font-family: "Segoe UI Variable Display", "Segoe UI", Inter, system-ui, sans-serif;`;
const base = (w, h, body, css = "") => `<!doctype html><meta charset="utf-8"><style>
  html,body{margin:0;width:${w}px;height:${h}px;overflow:hidden;background:transparent}
  body{${FONT} color:#f2f2f2; -webkit-font-smoothing:antialiased}
  ${css}</style><body>${body}</body>`;

// ---- window screens ------------------------------------------------------------
const W = tl.tex.w, H = tl.tex.h;
const winCss = `
  .win{position:absolute;inset:0;background:linear-gradient(180deg,#1f1f1f,#161616);border-radius:26px;overflow:hidden}
  .bar{height:64px;display:flex;align-items:center;gap:14px;padding:0 24px;background:#1f1f1f;border-bottom:1px solid #333333}
  .bar .t{font-size:24px;font-weight:600;flex:1}
  .bar .d{display:flex;gap:18px;color:#9a9a9a;font-size:22px}
  .ic{color:var(--c)}
  .body{padding:26px 34px;position:relative;height:calc(100% - 64px);box-sizing:border-box}
  .big{font-size:84px;font-weight:600;letter-spacing:-1px;text-align:right}
  .muted{color:#9a9a9a}
  .grid{display:grid;gap:12px}
  .key{background:#2a2a2a;border-radius:14px;display:flex;align-items:center;justify-content:center;font-size:30px;font-weight:600;height:64px}
  .key.op{background:color-mix(in srgb,var(--c) 28%,#2a2a2a);color:#fff}
  .row{display:flex;align-items:center;gap:18px;font-size:28px;padding:14px 0;border-bottom:1px solid #2a2a2a}
  .chk{width:30px;height:30px;border-radius:9px;border:3px solid #555555;flex:none;box-sizing:border-box}
  .chk.on{background:var(--c);border-color:var(--c)}
  .pill{background:#2a2a2a;border-radius:16px;padding:18px 22px;font-size:26px;margin-bottom:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
`;
// Each tool's content as a function of p (0..1 across a panel's 0.8 s on screen) and
// blink (the cursor or colon is showing), so the panels can animate and the windows idle.
const clamp = (x) => Math.max(0, Math.min(1, x));
const ease = (x) => 1 - (1 - clamp(x)) ** 3;
const seg = (p, a, b) => ease((p - a) / (b - a));
const money = (v) => v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const cursor = (on) => `<span style="display:inline-block;width:3px;height:34px;background:var(--c);vertical-align:-6px;margin-left:2px;opacity:${on ? 1 : 0}"></span>`;
const content = {
  calc: (p) => {
    const press = p > 0.08 && p < 0.22;
    const v = 1234.5 + 50 * seg(p, 0.15, 0.55);
    return `<div class="muted" style="text-align:right;font-size:26px">1,234.50 + 50</div><div class="big">${money(v)}</div>
    <div class="grid" style="grid-template-columns:repeat(4,1fr);margin-top:14px">${["C", "±", "%", "÷", "7", "8", "9", "×", "4", "5", "6", "−", "1", "2", "3", "+"]
      .map((k, i) => `<div class="key${i % 4 === 3 ? " op" : ""}" style="${k === "+" && press ? "background:var(--c);transform:scale(.94)" : ""}">${k}</div>`).join("")}</div>`;
  },
  clock: (p, blink) => {
    const secs = 17 * 60 + 20 - (p >= 0.35 ? 1 : 0) - (p >= 0.75 ? 1 : 0);
    const t = `${Math.floor(secs / 60)}<span style="opacity:${blink ? 1 : 0.35}">:</span>${String(secs % 60).padStart(2, "0")}`;
    const arc = 190 - 6 * p;
    return `<div style="display:flex;align-items:center;gap:40px;height:100%">
    <svg width="300" height="300" viewBox="0 0 100 100"><circle cx="50" cy="50" r="42" stroke="#2a2a2a" stroke-width="7" fill="none"/>
    <circle cx="50" cy="50" r="42" stroke="var(--c)" stroke-width="7" fill="none" stroke-linecap="round" stroke-dasharray="${arc} 264" transform="rotate(-90 50 50)"/></svg>
    <div><div class="muted" style="font-size:30px">Focus</div><div style="font-size:110px;font-weight:600;letter-spacing:-2px">${t}</div><div class="muted" style="font-size:26px">Pomodoro 2 of 4</div></div></div>`;
  },
  notes: (p, blink) => {
    const last = "Book flights for June";
    const typed = last.slice(0, Math.round(last.length * seg(p, 0.0, 0.62)));
    const lines = ["Groceries: milk, eggs, coffee", "Call mum at 6", "Send the Q3 invoice"].map((t) => `<div class="row" style="border:0;padding:8px 0">${t}</div>`).join("");
    return `<div style="font-size:38px;font-weight:600;margin-bottom:18px">Monday</div>${lines}
    <div class="row" style="border:0;padding:8px 0">${typed}${cursor(blink || p < 0.62)}</div>`;
  },
  todo: (p) => {
    const k = seg(p, 0.22, 0.42);
    return [["Reply to Sam", 1], ["Book flights", 1], ["Pay rent", k], ["Water plants", 0], ["Gym at 6", 0]]
      .map(([t, on]) => `<div class="row"><div class="chk" style="${on > 0 ? `background:color-mix(in srgb,var(--c) ${on * 100}%,transparent);border-color:var(--c);transform:scale(${1 + 0.25 * Math.sin(Math.PI * on)})` : ""}"></div>
        <span style="position:relative;color:${on >= 1 ? "#9a9a9a" : "#f2f2f2"}">${t}<span style="position:absolute;left:0;top:52%;height:2px;background:#9a9a9a;width:${on * 100}%"></span></span></div>`).join("");
  },
  clipboard: (p) => {
    const k = seg(p, 0.1, 0.42);
    const items = ["INV-2024-0117", "https://example.com/q3-review", "Meeting moved to 3:30"];
    return `<div style="transform:translateY(${(k - 1) * 76}px)">
      <div class="pill" style="opacity:${k};outline:2px solid color-mix(in srgb,var(--c) ${60 * (1 - seg(p, 0.5, 0.9))}%,transparent)">1,284.50</div>
      ${items.map((t) => `<div class="pill">${t}</div>`).join("")}</div>`;
  },
  units: (p) => `<div class="pill" style="font-size:24px">Length</div>
    <div class="muted" style="font-size:28px;margin-top:24px">Kilometres</div><div style="font-size:72px;font-weight:600">12</div>
    <div class="muted" style="font-size:28px;margin-top:10px">Miles</div><div style="font-size:72px;font-weight:600;color:var(--c)">${(7.456 * seg(p, 0.08, 0.5)).toFixed(3)}</div>`,
  links: (p) => {
    const hi = p < 0.4 ? 0 : 1;
    return ["docs.example.com", "calendar.example.com", "mail.example.com", "design.example.com"]
      .map((t, i) => `<div class="row" style="border-radius:12px;padding-left:12px;${i === hi ? "background:#2a2a2a" : ""}">${icon("globe", 30, 2, 'style="color:var(--c)"')}${t}</div>`).join("");
  },
  apps: (p) => {
    const b = Math.sin(Math.PI * clamp((p - 0.15) / 0.3));
    return `<div class="grid" style="grid-template-columns:repeat(4,1fr);gap:22px;margin-top:8px">${["folder", "terminal", "mail", "music", "camera", "code", "game", "chat"]
      .map((id) => `<div style="display:flex;flex-direction:column;align-items:center;gap:10px"><div class="key" style="width:110px;height:110px;border-radius:26px;${id === "terminal" ? `transform:translateY(${-14 * b}px) scale(${1 + 0.08 * b});background:color-mix(in srgb,var(--c) ${30 * b}%,#2a2a2a)` : ""}">${icon(id, 56, 1.8, 'style="color:var(--c)"')}</div></div>`).join("")}</div>`;
  },
};

// Windows use the app's Graphite (black) theme greys; Wheelie's accent is the only colour.
const winHtml = (id, label, p, blink) =>
  base(W, H, `<div class="win" style="--c:${tl.accent}"><div class="bar"><span class="ic">${icon(id, 34, 1.9)}</span><span class="t">${label}</span><span class="d">— ▢ ✕</span></div><div class="body">${content[id](p, blink)}</div></div>`, winCss);

const jobs = [];      // [name, w, h, html]
const copies = [];    // [from, to]: identical frames are copied, not re-rendered
const PANEL_FRAMES = 24;
const IDLE_FRAMES = 30;
for (const { id, label } of tl.tools) {
  jobs.push([`win_${id}`, W, H, winHtml(id, label, 1, true)]);   // still, for anything that needs one
  // the panel: plays the tool's little action once, starting the frame it pops up
  for (let i = 0; i < PANEL_FRAMES; i++) {
    jobs.push([`panel_${id}/f_${String(i + 1).padStart(4, "0")}`, W, H, winHtml(id, label, i / (PANEL_FRAMES - 1), Math.floor(i / 8) % 2 === 0)]);
  }
  // the floating window: a one-second idle loop, the cursor or colon blinking
  jobs.push([`idle_${id}/on`, W, H, winHtml(id, label, 0.999, true)]);
  jobs.push([`idle_${id}/off`, W, H, winHtml(id, label, 0.999, false)]);
  for (let i = 0; i < IDLE_FRAMES; i++) {
    copies.push([`idle_${id}/${i < IDLE_FRAMES / 2 ? "on" : "off"}`, `idle_${id}/f_${String(i + 1).padStart(4, "0")}`]);
  }
}

// ---- slice decals: white icon + label on transparent, tinted in Blender ----------
const S = 512;
for (const { id, label } of tl.tools) {
  const html = base(S, S, `<div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;color:#fff">
    ${icon(id, 230, 1.6)}<div style="font-size:64px;font-weight:600;letter-spacing:.5px">${label}</div></div>`);
  jobs.push([`slice_${id}`, S, S, html]);
}

// ---- keycap legends (white on transparent, sized to each key's top) -------------
for (const [name, label, w] of [["key_alt", "Alt", 512], ["key_space", "Space", 1148]]) {
  jobs.push([name, w, 512, base(w, 512, `<div style="position:absolute;inset:0;display:flex;align-items:flex-end;justify-content:flex-start;padding:0 0 70px 80px;color:#fff;font-size:150px;font-weight:600;letter-spacing:1px">${label}</div>`)]);
}

// ---- download button: the label and arrow, white on transparent (the pill is 3D) ----
const arrow = `<svg viewBox="0 0 24 24" width="120" height="120" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5v12M7 10.5l5 5 5-5M4.5 20h15"/></svg>`;
jobs.push(["download", 1600, 320, base(1600, 320, `<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;gap:40px;color:#fff;font-size:104px;font-weight:600;letter-spacing:.5px">${arrow}<span>Download free for Windows</span></div>`)]);

for (const [name, w, h, html] of jobs) {
  fs.mkdirSync(path.dirname(path.join(out, name)), { recursive: true });
  fs.mkdirSync(path.dirname(path.join(pages, name)), { recursive: true });
  const page = path.join(pages, `${name}.html`);
  fs.writeFileSync(page, html);
  const png = path.join(out, `${name}.png`);
  execFileSync(browser, [
    "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
    "--default-background-color=00000000", `--window-size=${w},${h}`, `--screenshot=${png}`, pathToFileURL(page).href,
  ], { stdio: "ignore" });
  console.log("ok", name);
}
for (const [from, to] of copies) fs.copyFileSync(path.join(out, `${from}.png`), path.join(out, `${to}.png`));
console.log("copied", copies.length, "idle frames");
