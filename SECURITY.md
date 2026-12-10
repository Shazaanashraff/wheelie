# Security policy

## Supported versions

Wheelie is young and moves quickly. Security fixes are made against the **latest release** only, so please update before reporting.

## Reporting a vulnerability

**Please do not open a public issue for a security problem.**

Report it privately through GitHub:
**[Report a vulnerability](https://github.com/Shazaanashraff/wheelie/security/advisories/new)**
(the *Security* tab, then *Report a vulnerability*).

Include what you found, how to reproduce it, the Wheelie version and your operating system (Windows version, or Linux distribution and whether you use X11 or Wayland). You should get a first reply within a few days. Once a fix is released, the advisory is published and you are credited, unless you would rather not be.

## What is in scope

Wheelie runs with your normal user rights and installs low-level keyboard and mouse hooks (on Linux, X11 grabs of the trigger keys), so these matter most:

- Anything that could make Wheelie **record, store or send** keystrokes, clipboard contents or notes.
- Ways for a web page, document or other app to make Wheelie run code or open files it should not.
- Reading or writing files outside `Documents\Wheelie Notes` and the app's own data folder.
- Problems in the installer or the release pipeline that could let a tampered build be published.

## What Wheelie does with your data

Useful when assessing a report:

- The hooks look only at the Space and Alt keys and the mouse button you chose for the trigger (on Linux, while the ring waits for a click, also 1 to 8 and Esc). Nothing is logged.
- Clipboard history is **in memory only** and is cleared when Wheelie quits. On Windows it skips copies flagged by password managers; on Linux there is no reliable way to tell, so those copies are kept like any other until you quit.
- Notes are plain `.txt` files in `Documents\Wheelie Notes` (`~/Documents/Wheelie Notes` on Linux). Other data (to-dos, links, settings) is stored in the app's local WebView storage.
- There is no account and no telemetry. The only network access is the one-time download of the speech model from Hugging Face when you first use voice notes, and the update check: Wheelie reads its public list of releases on GitHub when it starts and every 6 hours, and downloads a new version from there. No token or account is involved, and nothing about you or your PC is sent beyond what any web request carries (your IP address and Wheelie's version in the user agent). Turn it off in **General**, then **Updates**. Updates are signed: the app installs only installers whose signature matches the public key built into it. Audio is processed on your PC and is never saved or uploaded.
- Releases are unsigned for now (Windows SmartScreen will warn). Each release publishes `SHA256SUMS.txt` so you can verify your download. The Linux AppImage is signed for the updater like the Windows installer.
