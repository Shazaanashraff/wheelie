/**
 * Which desktop the UI is running on, and the few words and defaults that differ between them.
 * Pure and unit tested: `detectOs` takes the user agent, so tests need no browser.
 *
 * Only Windows and Linux are supported. Anything else gets the Windows wording, which is what
 * the UI said before there was a Linux build.
 */

export type Os = "windows" | "linux" | "other";

export function detectOs(userAgent: string): Os {
  if (/Android|iPhone|iPad/.test(userAgent)) return "other";
  if (/Windows/.test(userAgent)) return "windows";
  if (/Linux|X11/.test(userAgent) && !/Macintosh|Mac OS X/.test(userAgent)) return "linux";
  return "other";
}

export const os: Os = detectOs(typeof navigator === "undefined" ? "" : navigator.userAgent);

export interface OsText {
  /** "Start with Windows" / "Start at login". */
  startup: string;
  /** Note under the keyboard trigger setting. */
  keyboardNote: string;
  /** Where notes live, as shown to people. */
  notesNote: string;
  about: string;
  micBlocked: string;
  micAsk: string;
  /** Placeholder for the app path in the ring editor. */
  launchExample: string;
  /** Placeholder for the app path in the Apps tool. */
  appExample: string;
}

const WINDOWS: OsText = {
  startup: "Start with Windows",
  keyboardNote: "Wheelie suppresses the Windows window menu while you hold it.",
  notesNote: "Notes are plain .txt files in Documents\\Wheelie Notes.",
  about: "A radial wheel for Windows.",
  micBlocked: "Microphone is blocked. Allow it in Windows Settings > Privacy & security > Microphone.",
  micAsk: "Windows may ask to allow the microphone the first time.",
  launchExample: String.raw`App path, folder or link, e.g. C:\Program Files\App\app.exe or https://...`,
  appExample: String.raw`Path, e.g. C:\Program Files\App\app.exe`,
};

const LINUX: OsText = {
  startup: "Start at login",
  keyboardNote: "While you hold it, Wheelie takes this shortcut from other apps, such as the window menu.",
  notesNote: "Notes are plain .txt files in Documents/Wheelie Notes.",
  about: "A radial wheel for Linux (X11).",
  micBlocked: "Microphone is blocked. Allow it in your desktop's privacy or sound settings.",
  micAsk: "Your desktop may ask to allow the microphone the first time.",
  launchExample: "App command, folder or link, e.g. firefox, ~/Documents or https://...",
  appExample: "Command or path, e.g. firefox or /usr/bin/app",
};

export const osText = (o: Os): OsText => (o === "linux" ? LINUX : WINDOWS);

export interface DefaultApp {
  id: string;
  name: string;
  target: string;
}

/** What the Apps tool starts with. Anything here can be edited or removed by the user. */
export function defaultApps(o: Os): DefaultApp[] {
  if (o === "linux") {
    return [
      { id: "files", name: "Files", target: "~" },
      { id: "terminal", name: "Terminal", target: "x-terminal-emulator" },
      { id: "web", name: "Web", target: "https://duckduckgo.com" },
    ];
  }
  return [
    { id: "notepad", name: "Notepad", target: "notepad.exe" },
    { id: "explorer", name: "File Explorer", target: "explorer.exe" },
    { id: "terminal", name: "Terminal", target: "cmd.exe" },
    { id: "taskmgr", name: "Task Manager", target: "taskmgr.exe" },
    { id: "settings", name: "Windows Settings", target: "ms-settings:" },
  ];
}

/** The text of the other-app-holds-the-shortcut warning, which depends on how the OS shares keys. */
export function clashExplanation(o: Os, owner: string | null): string {
  if (o === "linux") {
    return `Only one app can hold a shortcut on Linux, and ${owner ?? "the other app"} got it first, so the wheel will not open with it.`;
  }
  return `Windows gives the keys to only one of the two apps, so sometimes the wheel opens and sometimes ${owner ?? "the other app"} does.`;
}
