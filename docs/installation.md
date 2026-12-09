# Installing Wheelie

Wheelie runs on **Windows 10 and 11 (64-bit)** and on **Linux with an X11 session** (see [Linux](#linux)). On Windows it uses WebView2, which ships with both versions.

## Quick install

1. Open the [latest release](https://github.com/Shazaanashraff/wheelie/releases/latest).
2. Under **Assets**, download **`Wheelie_<version>_x64-setup.exe`**.
3. Run it. It installs just for you and **does not need administrator rights**.
4. Wheelie opens its app window the first time. Close it and the wheel keeps running from the tray.

Then hold **Alt + Space** (or the middle mouse button), point at a tool, and let go.

### Windows SmartScreen warns about the file

Wheelie is not code-signed yet, so Windows shows *"Windows protected your PC"*. This is expected for new, unsigned apps.

1. Click **More info**.
2. Click **Run anyway**.

If you would like to check the download first, see [Verifying a download](#verifying-a-download) below.

## Portable version

Prefer not to install? Download **`Wheelie_<version>_x64-portable.exe`** and run it from anywhere. It is the same app without an installer, so there is no uninstaller and no Start menu entry. Delete the file to remove it.

## Linux

Wheelie needs an **X11 (Xorg) session**. Wayland gives apps no way to watch for a shortcut, move the pointer or place a window by position, which is what the wheel is made of. If you log in to Wayland, Wheelie starts through XWayland and works over X11 apps only; choose the Xorg session on the login screen (the gear or session menu) for everything.

From the [latest release](https://github.com/Shazaanashraff/wheelie/releases/latest), pick one:

- **`Wheelie_<version>_amd64.AppImage`**: works on most distributions and updates itself. Make it executable and run it: `chmod +x Wheelie_*.AppImage && ./Wheelie_*.AppImage`.
- **`Wheelie_<version>_amd64.deb`** (Debian, Ubuntu, Mint): `sudo apt install ./Wheelie_*.deb`.
- **`Wheelie_<version>_x86_64.rpm`** (Fedora, openSUSE): `sudo dnf install ./Wheelie_*.rpm`.

The `.deb` and `.rpm` do not update themselves: install a newer one over the old. Your desktop needs a system tray for the tray icon (GNOME needs the *AppIndicator* extension) and a compositing window manager for the transparent wheel, which every common desktop has.

Things that differ from Windows:

| | |
| --- | --- |
| **Alt + Space** | Many desktops use it for the window menu. If one already holds it, Wheelie cannot, and says so on its Home and General pages; use **Ctrl + Alt + Space** or **Alt + Shift + Space**, or a mouse button. |
| **The middle button** | While it is the trigger it no longer pastes the selection or closes browser tabs. Choose a side button, or Off, in **General**. |
| **Starting at login** | Written as a `.desktop` file in `~/.config/autostart`. |
| **Apps tool and launchers** | A link or an existing file or folder opens with the default app (`xdg-open`); anything else runs as a command, like `firefox --private-window`. `~` means your home folder. |
| **Clipboard history** | Copies from password managers are not skipped as they are on Windows, because Linux gives no reliable way to tell. They stay in memory and are gone when you quit. |
| **Your data** | Notes: `~/Documents/Wheelie Notes`. Settings and the rest: `~/.local/share/dev.wheelie.desktop`. |

## Verifying a download

Each release includes a `SHA256SUMS.txt`. In PowerShell, in the folder you downloaded to:

```powershell
Get-FileHash .\Wheelie_0.1.0_x64-setup.exe -Algorithm SHA256
```

The hash printed should match the line for that file in `SHA256SUMS.txt`.

## Updating

From version 0.1.0-beta.3 on, Wheelie updates itself. It checks GitHub shortly after it starts and every 6 hours. An update found at start installs straight away: a small progress window appears and Wheelie starts again by itself. One found later downloads quietly and installs at the next start, or when you click **Install now** in **General**, then **Updates**. Turn **Install updates automatically** off there to update by hand. Each update is signed, and Wheelie refuses any installer whose signature does not match.

On Linux, only the AppImage updates itself; a `.deb` or `.rpm` shows a note saying so. To update by hand (and to get from 0.1.0-beta.1 or beta.2, which cannot update themselves), download the newer installer from the [releases page](https://github.com/Shazaanashraff/wheelie/releases) and run it. It installs over the existing version and keeps your settings and notes. To see which version you have, open the Wheelie app and go to **General**, then **About**. Release notes are in the [changelog](../CHANGELOG.md).

## Uninstalling

**Settings, then Apps, then Installed apps, then Wheelie, then Uninstall.** On Linux: delete the AppImage, or `sudo apt remove wheelie` / `sudo dnf remove wheelie`, and remove Wheelie's entry from `~/.config/autostart` if you turned on starting at login. Your notes are not deleted: they are ordinary files in `Documents\Wheelie Notes`.

## Where your data lives

| What | Where |
| --- | --- |
| Notes | `Documents\Wheelie Notes`, one `.txt` file per note. Back them up or sync them like any other files. |
| Settings, to-dos, links, snippets, calculator history | Wheelie's local app data, under `%LOCALAPPDATA%\dev.wheelie.desktop` |
| Voice model (if you use voice notes) | The same app data folder, downloaded once |

Nothing is sent anywhere. See [SECURITY.md](../SECURITY.md) for exactly what Wheelie does with your data.

## Troubleshooting

**The wheel does not open.**
Check the tray: if there is no Wheelie icon, start Wheelie again. In the app, open **General** and check the trigger is not set to *Off*. Another app that grabs the same shortcut or mouse button (a gaming mouse driver, an AutoHotkey script) can get in the way; try a different trigger.

**Sometimes another app opens instead of the wheel (PowerToys Run, for example).**
That app uses the same shortcut. Both react to the keys and Windows gives them to only one, so you get one or the other. Wheelie checks for this and shows a warning on its Home and General pages, naming the app when it can. Either change the other app's shortcut (for PowerToys Run: PowerToys Settings, then PowerToys Run, then *Activation shortcut*), or switch Wheelie to a free one such as **Alt + Shift + Space** with the button in the warning.

**It does not open over some windows.**
Windows does not let a normal app watch input going to a program that is running as administrator. Wheelie works over everything else.

**Alt + Space no longer opens the window menu.**
That is intentional: while Wheelie runs it claims that shortcut. Change or turn it off in the app under **General**.

**Voice notes say the microphone is blocked.**
Enable it in **Settings, then Privacy & security, then Microphone**. Voice notes also need the speech model, which downloads once the first time you use them (about 45 MB for the default model).

**Wheelie did not start with Windows.**
Open the app, go to **General**, and turn on **Start with Windows**.

Still stuck? [Open a bug report](https://github.com/Shazaanashraff/wheelie/issues/new?template=bug_report.yml).
