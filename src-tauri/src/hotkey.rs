//! Is another app using Wheelie's keyboard shortcut?
//!
//! On Linux, any app (or the window manager) that grabbed the keys first. On Windows, launchers
//! such as PowerToys Run and Flow Launcher claim Alt + Space with `RegisterHotKey`.
//! Wheelie listens through a low-level hook instead, so both apps react to the same keys and
//! whichever Windows asks first wins: sometimes the wheel opens, sometimes the other app does.
//! Windows has no call that says who owns a hotkey, but trying to register it ourselves (and
//! letting go straight away) tells us whether someone does. The owner is named when a known
//! launcher's own settings say it uses that shortcut.

use serde::Serialize;

/// The keyboard triggers Wheelie offers, as settings ids.
pub const COMBOS: [&str; 3] = ["alt+space", "ctrl+alt+space", "alt+shift+space"];

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Combo {
    pub alt: bool,
    pub ctrl: bool,
    pub shift: bool,
}

impl Combo {
    pub fn parse(id: &str) -> Option<Combo> {
        match id {
            "alt+space" => Some(Combo { alt: true, ctrl: false, shift: false }),
            "ctrl+alt+space" => Some(Combo { alt: true, ctrl: true, shift: false }),
            "alt+shift+space" => Some(Combo { alt: true, ctrl: false, shift: true }),
            _ => None,
        }
    }

    /// Does a "Ctrl + Alt + Space" style label (any order, any case) name this combo?
    pub fn matches_label(self, label: &str) -> bool {
        let keys: Vec<String> = label.split('+').map(|k| k.trim().to_ascii_lowercase()).filter(|k| !k.is_empty()).collect();
        let has = |k: &str| keys.iter().any(|x| x == k);
        keys.len() == 1 + self.alt as usize + self.ctrl as usize + self.shift as usize
            && has("space")
            && has("alt") == self.alt
            && (has("ctrl") || has("control")) == self.ctrl
            && has("shift") == self.shift
    }
}

#[derive(Serialize, Clone, Debug)]
pub struct Status {
    pub id: String,
    /// Another app holds this shortcut.
    pub taken: bool,
    /// Who, when we can tell.
    pub owner: Option<String>,
}

/// PowerToys Run keeps its shortcut in `PowerToys Run\settings.json` as
/// `properties.open_powerlauncher = { win, ctrl, alt, shift, code }`, and whether the module is
/// on in PowerToys' own `settings.json` under `enabled["PowerToys Run"]`.
pub fn powertoys_run_uses(run_settings: &str, powertoys_settings: Option<&str>, c: Combo) -> bool {
    let Ok(v) = serde_json::from_str::<serde_json::Value>(run_settings) else { return false };
    let k = &v["properties"]["open_powerlauncher"];
    let flag = |name: &str| k[name].as_bool().unwrap_or(false);
    let same = k["code"].as_u64() == Some(0x20) && !flag("win") && flag("alt") == c.alt && flag("ctrl") == c.ctrl && flag("shift") == c.shift;
    let enabled = powertoys_settings
        .and_then(|s| serde_json::from_str::<serde_json::Value>(s).ok())
        .and_then(|v| v["enabled"]["PowerToys Run"].as_bool())
        .unwrap_or(true);
    same && enabled
}

/// Flow Launcher keeps its shortcut in `Settings.json` as `"Hotkey": "Alt + Space"`.
pub fn flow_launcher_uses(settings: &str, c: Combo) -> bool {
    serde_json::from_str::<serde_json::Value>(settings)
        .ok()
        .and_then(|v| v["Hotkey"].as_str().map(|h| c.matches_label(h)))
        .unwrap_or(false)
}

fn read(base: &str, rel: &str) -> Option<String> {
    let dir = std::env::var_os(base)?;
    std::fs::read_to_string(std::path::Path::new(&dir).join(rel)).ok()
}

fn known_owner(c: Combo) -> Option<String> {
    if let Some(run) = read("LOCALAPPDATA", r"Microsoft\PowerToys\PowerToys Run\settings.json") {
        let pt = read("LOCALAPPDATA", r"Microsoft\PowerToys\settings.json");
        if powertoys_run_uses(&run, pt.as_deref(), c) {
            return Some("PowerToys Run".into());
        }
    }
    if let Some(flow) = read("APPDATA", r"FlowLauncher\Settings\Settings.json") {
        if flow_launcher_uses(&flow, c) {
            return Some("Flow Launcher".into());
        }
    }
    None
}

#[cfg(windows)]
fn registered_elsewhere(c: Combo) -> bool {
    use windows_sys::Win32::Foundation::{GetLastError, ERROR_HOTKEY_ALREADY_REGISTERED};
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
        RegisterHotKey, UnregisterHotKey, MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT,
    };
    const PROBE_ID: i32 = 0x5EE1;
    let mut mods = MOD_NOREPEAT;
    if c.alt {
        mods |= MOD_ALT;
    }
    if c.ctrl {
        mods |= MOD_CONTROL;
    }
    if c.shift {
        mods |= MOD_SHIFT;
    }
    unsafe {
        if RegisterHotKey(std::ptr::null_mut(), PROBE_ID, mods, 0x20) != 0 {
            UnregisterHotKey(std::ptr::null_mut(), PROBE_ID);
            return false;
        }
        GetLastError() == ERROR_HOTKEY_ALREADY_REGISTERED
    }
}

/// On X11 a shortcut belongs to whoever grabbed it first. Wheelie's own shortcut is held by
/// Wheelie, so asking the server would always say "taken": for that one, ask whether the grab
/// worked. The others are probed by trying to take them.
#[cfg(target_os = "linux")]
fn registered_elsewhere(c: Combo) -> bool {
    use crate::x11util as xu;
    let current = crate::trigger::CONFIG.lock().unwrap_or_else(|e| e.into_inner()).keyboard;
    if Combo::parse(current.id()) == Some(c) {
        return crate::hook_x11::key_grab_failed();
    }
    let mut mods = xu::MOD1;
    if c.ctrl {
        mods |= xu::CONTROL;
    }
    if c.shift {
        mods |= xu::SHIFT;
    }
    xu::combo_taken(mods)
}

#[cfg(not(any(windows, target_os = "linux")))]
fn registered_elsewhere(_c: Combo) -> bool {
    false
}

pub fn status_of(id: &str) -> Option<Status> {
    let c = Combo::parse(id)?;
    let taken = registered_elsewhere(c);
    Some(Status { id: id.into(), taken, owner: if taken { known_owner(c) } else { None } })
}

/// Every keyboard trigger Wheelie offers, and whether another app holds it.
#[tauri::command]
pub fn shortcut_status() -> Vec<Status> {
    COMBOS.iter().filter_map(|id| status_of(id)).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    const ALT: Combo = Combo { alt: true, ctrl: false, shift: false };
    const CTRL_ALT: Combo = Combo { alt: true, ctrl: true, shift: false };

    #[test]
    fn combos_parse() {
        for id in COMBOS {
            assert!(Combo::parse(id).is_some(), "{id}");
        }
        assert_eq!(Combo::parse("off"), None);
    }

    #[test]
    fn labels_match_in_any_order_and_case() {
        assert!(ALT.matches_label("Alt + Space"));
        assert!(CTRL_ALT.matches_label("Ctrl + Alt + Space"));
        assert!(CTRL_ALT.matches_label("alt+ctrl+space"));
        assert!(!ALT.matches_label("Ctrl + Alt + Space"));
        assert!(!ALT.matches_label("Alt + Enter"));
        assert!(Combo { alt: true, ctrl: false, shift: true }.matches_label("Shift + Alt + Space"));
    }

    const RUN: &str = r#"{"properties":{"open_powerlauncher":{"win":false,"ctrl":false,"alt":true,"shift":false,"code":32,"key":""}}}"#;

    #[test]
    fn powertoys_run_on_alt_space() {
        assert!(powertoys_run_uses(RUN, None, ALT));
        assert!(!powertoys_run_uses(RUN, None, CTRL_ALT));
        assert!(powertoys_run_uses(RUN, Some(r#"{"enabled":{"PowerToys Run":true}}"#), ALT));
        assert!(!powertoys_run_uses(RUN, Some(r#"{"enabled":{"PowerToys Run":false}}"#), ALT), "module switched off");
        assert!(!powertoys_run_uses("not json", None, ALT));
    }

    #[test]
    fn flow_launcher_hotkey() {
        assert!(flow_launcher_uses(r#"{"Hotkey":"Alt + Space"}"#, ALT));
        assert!(!flow_launcher_uses(r#"{"Hotkey":"Ctrl + Alt + Space"}"#, ALT));
        assert!(!flow_launcher_uses(r#"{}"#, ALT));
    }
}
