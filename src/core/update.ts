/** The words for each state of the updater. Pure, unit tested. */

/** What the Rust updater reports (see updater.rs). */
export interface UpdateStatus {
  state: "idle" | "checking" | "none" | "ready" | "installing" | "error";
  version: string | null;
  error: string | null;
}

/** The words and the button for each state. */
export function describeUpdate(s: UpdateStatus): { text: string; button: string | null; primary: boolean } {
  switch (s.state) {
    case "checking":
      return { text: "Checking GitHub for a new version…", button: null, primary: false };
    case "none":
      return { text: "You have the latest version.", button: "Check again", primary: false };
    case "ready":
      return { text: `Version ${s.version} is downloaded. It installs the next time Wheelie starts, or now if you like.`, button: "Install now", primary: true };
    case "installing":
      return { text: `Installing version ${s.version}. Wheelie closes and starts again by itself.`, button: null, primary: false };
    case "error":
      return { text: `Could not check for updates: ${s.error ?? "unknown error"}`, button: "Try again", primary: false };
    default:
      return { text: "New versions come from Wheelie's releases on GitHub.", button: "Check now", primary: false };
  }
}
