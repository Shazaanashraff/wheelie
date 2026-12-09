# Changelog

All notable changes to Wheelie are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Linux (X11) support.** Wheelie now runs on Linux under an X11 session, with an AppImage (which updates itself), a `.deb` and an `.rpm` on each release. The shortcut and mouse button are taken from the X server with grabs, so only exactly those presses are swallowed; the shortcut-clash warning works by noticing that another app (often the window manager, for Alt + Space) already holds it. On Wayland, Wheelie runs through XWayland and says that it works only over X11 apps. Launchers can run commands as well as open files and links. The Linux build is tested against a virtual X server in CI. See the [installation guide](docs/installation.md#linux) for what differs from Windows.

- **To-do reminders.** Give a to-do a reminder time (10 minutes, 30 minutes, an hour, tonight, tomorrow, or a time you pick). When it arrives, a small card pops up in a corner of the screen with **Done**, **Snooze 10 min** and **Open list**, without taking focus from the app you are in. A new **Reminders** page in the app sets whether they show, which corner, how far from the edge, how long they stay, which screen, and the sound, and has a test button.

## [0.1.0-beta.3] - 2026-12-09

### Added

- **Automatic updates from GitHub Releases.** Wheelie checks for a new version shortly after it starts and every 6 hours. An update found at start installs straight away and Wheelie restarts itself. One found later downloads quietly and installs at the next start, or at once with **Install now**. Updates are signed and checked against a key built into the app, and no token or account is involved. Switch it off, or check by hand, in **General**, then **Updates**. Versions 0.1.0-beta.1 and beta.2 cannot update themselves: install this version by hand once.

### Changed

- Wheelie now makes one kind of network request besides the voice model download: the update check, which reads the public list of releases on GitHub. The README and SECURITY.md say exactly what it sends.

## [0.1.0-beta.2] - 2026-12-09

### Added

- **A warning when another app uses the same shortcut.** If PowerToys Run, Flow Launcher or any other app has claimed Wheelie's keyboard shortcut, the app's Home and General pages say so, name the other app when they can, explain how to fix it, and offer a one-click switch to a free shortcut. The shortcut dropdown marks the ones already taken. The first time a clash is found, Wheelie opens its window to show the warning.
- **Alt + Shift + Space** as a keyboard trigger.
- **Where it opens** in General: open the wheel at the pointer (as before) or in the centre of the screen, where the tool panels then open too.

### Changed

- Scroll bars are hidden throughout. Lists and pages still scroll with the mouse wheel, touchpad and keyboard.
- With the ring left open after a quick tap, clicking anywhere off the ring now closes it. Before, a click anywhere outside the hub picked whichever slice pointed that way.

### Fixed

- Pressing the trigger again over a ring left open by a quick tap (most often the middle mouse button) opened a new ring at the pointer instead of the tool under it. It now opens that tool.
- Number keys and Esc on a ring left open by a quick tap did nothing when Windows kept keyboard focus on another app. Wheelie now answers them itself.
- Clicking another app did not always close an open panel or ring, because Windows had not given Wheelie focus. Any click outside Wheelie now closes it.
- On a PC with monitors at different scaling, a ring opened on the other monitor could pick the wrong slice, or none, for a moment.
- A tool that failed to load showed an empty panel. It now says what went wrong.

## [0.1.0-beta.1] - 2026-12-09

### Added

- The radial wheel: hold **Alt + Space** (or the middle mouse button), point at a slice and release to open a tool.
- Twelve tools: Calculator, Clock (stopwatch, timer, pomodoro), Notes, To-do, Clipboard history, Unit converter, Links, App launcher, Colours, Snippets, Passwords and World clock.
- Launcher slots that open an app, folder or link the moment you release over them.
- The Wheelie app window for themes, the ring layout, the tool library, voice and startup, with a live ring preview.
- Eight themes (Dark, Light, Midnight, Graphite, Sunset, Forest, Rose, Tinted), ten accent colours and a custom picker.
- Wheelie's own icon set, animated on hover, with line or duotone style and three weights.
- Spring-based motion (Full / Subtle / Off), which also follows the Windows reduced-motion setting.
- On-device voice notes using a Whisper model; audio is never saved or uploaded.
- Notes stored as plain `.txt` files in `Documents\Wheelie Notes`.
- An interactive motion gallery (`gallery.html`) for previewing every animation.
- Start with Windows, with the app living quietly in the tray.

- **Wheelie, the character.** A little pixel creature lives in the middle of the ring while nothing is hovered. It builds itself up on launch, looks around, then follows the pointer with its eyes, blinks, taps its feet, hops and smiles, in the theme's accent colour. All its movement is in whole pixels.
- A new app icon, tray icon and sidebar brand: the same character, drawn from one shared sprite. `npm run icons` regenerates the whole icon set.
- **Tool info in the centre.** Hover a slice and the hub shows what that tool is up to (the timer's time left, to-dos remaining, your last result, how many notes or links you have...), with a progress arc for timers, pomodoro and to-dos.

### Changed

- The app's sidebar and brand icons are always monochrome. The Icon colour setting now only affects the wheel and tool panels.
- Themes now carry their own accent colour. Sunset is orange, Forest is green and Rose is pink until you pick an accent yourself; a "theme default" swatch resets it.
- Text on an accent colour now picks white or dark automatically, so light accents (such as Graphite's) stay readable.
- Every tool and launcher icon uses one colour, the theme's foreground, in the wheel, panel headers, the sidebar and cards. *Accent* and *Colourful* are still available in Appearance.
- Calculator keys respond on press instead of on release, and their feedback is faster (instant press, 90 ms release).
- The source tree is organised into `core/`, `overlay/`, `styles/`, `tools/`, `studio/`, `voice/` and `gallery/`.

### Removed

- The glow around the wheel: the soft drop-shadow halo and the pointer-following highlight are gone, leaving crisp slices.

### Fixed

- A light-theme calculator style that never applied, because it targeted an attribute nothing set.
- Appearance rows no longer clip their labels in narrow windows.

[Unreleased]: https://github.com/Shazaanashraff/wheelie/compare/v0.1.0-beta.3...HEAD
[0.1.0-beta.3]: https://github.com/Shazaanashraff/wheelie/compare/v0.1.0-beta.2...v0.1.0-beta.3
[0.1.0-beta.2]: https://github.com/Shazaanashraff/wheelie/compare/v0.1.0-beta.1...v0.1.0-beta.2
[0.1.0-beta.1]: https://github.com/Shazaanashraff/wheelie/releases/tag/v0.1.0-beta.1
