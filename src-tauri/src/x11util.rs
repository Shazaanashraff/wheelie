//! Small X11 helpers for Linux: looking up keys, pressing keys, moving the pointer and asking
//! whether a shortcut is free. Each call opens its own short connection, so none of it needs
//! the hook thread's state. Failures are not fatal anywhere: the caller loses one nicety.

use std::error::Error;
use std::time::Duration;

use x11rb::connection::Connection;
use x11rb::protocol::xproto::{ConnectionExt as _, GrabMode, KeyButMask, ModMask, KEY_PRESS_EVENT, KEY_RELEASE_EVENT};
use x11rb::protocol::xtest::ConnectionExt as _;
use x11rb::rust_connection::RustConnection;

pub type BoxErr = Box<dyn Error + Send + Sync>;

// Modifier bits, the same in key events and in grabs.
pub const SHIFT: u16 = 1 << 0;
pub const LOCK: u16 = 1 << 1;
pub const CONTROL: u16 = 1 << 2;
/// Alt on every desktop in common use.
pub const MOD1: u16 = 1 << 3;
/// Num Lock.
pub const MOD2: u16 = 1 << 4;
/// "Any modifier", for grabs only.
pub const ANY: u16 = 1 << 15;

/// A grab only matches when the lock keys are in the state it names, so every combination of
/// Caps Lock and Num Lock is grabbed.
pub const LOCK_STATES: [u16; 4] = [0, LOCK, MOD2, LOCK | MOD2];

// Keysyms (X11/keysymdef.h).
pub const XK_SPACE: u32 = 0x20;
pub const XK_V: u32 = 0x76;
pub const XK_ESCAPE: u32 = 0xff1b;
pub const XK_CONTROL_L: u32 = 0xffe3;
pub const XK_ALT_L: u32 = 0xffe9;
pub const XK_ALT_R: u32 = 0xffea;
pub const XK_KP_1: u32 = 0xffb1;

/// The keyboard layout: which keycode types which keysym.
pub struct Keymap {
    min: u8,
    per: usize,
    syms: Vec<u32>,
}

impl Keymap {
    pub fn new(min: u8, per: usize, syms: Vec<u32>) -> Keymap {
        Keymap { min, per, syms }
    }

    pub fn load(conn: &impl Connection) -> Result<Keymap, BoxErr> {
        let setup = conn.setup();
        let (min, max) = (setup.min_keycode, setup.max_keycode);
        let reply = conn.get_keyboard_mapping(min, max - min + 1)?.reply()?;
        let per = reply.keysyms_per_keycode as usize;
        if per == 0 {
            return Err("the X server reports an empty keyboard map".into());
        }
        Ok(Keymap::new(min, per, reply.keysyms))
    }

    /// The keysyms a key can type, in layout order (layout 1 unshifted, shifted, layout 2, ...).
    pub fn syms_of(&self, code: u8) -> &[u32] {
        let Some(i) = code.checked_sub(self.min) else { return &[] };
        let start = i as usize * self.per;
        self.syms.get(start..start + self.per).unwrap_or(&[])
    }

    /// The first key that types `sym` in any layout.
    pub fn keycode(&self, sym: u32) -> Option<u8> {
        self.syms.chunks_exact(self.per).position(|k| k.contains(&sym)).map(|i| self.min + i as u8)
    }

    /// A key that types nothing, for a harmless synthetic key press.
    pub fn unassigned(&self) -> Option<u8> {
        self.syms.chunks_exact(self.per).rposition(|k| k.iter().all(|&s| s == 0)).map(|i| self.min + i as u8)
    }
}

pub fn connect() -> Result<(RustConnection, u32), BoxErr> {
    let (conn, screen) = RustConnection::connect(None)?;
    let root = conn.setup().roots[screen].root;
    Ok((conn, root))
}

/// Ask for a passive grab of `code` with exactly the modifiers `mods`. False when another
/// client already holds that key combination (or the server refuses).
pub fn grab_key(conn: &impl Connection, root: u32, code: u8, mods: u16) -> bool {
    conn.grab_key(false, root, ModMask::from(mods), code, GrabMode::ASYNC, GrabMode::ASYNC).is_ok_and(|c| c.check().is_ok())
}

pub fn ungrab_key(conn: &impl Connection, root: u32, code: u8, mods: u16) {
    let _ = conn.ungrab_key(code, root, ModMask::from(mods));
}

/// Is Space with these modifiers held by another client? Tries to take it and lets go again.
pub fn combo_taken(mods: u16) -> bool {
    let Ok((conn, root)) = connect() else { return false };
    let Ok(keys) = Keymap::load(&conn) else { return false };
    let Some(space) = keys.keycode(XK_SPACE) else { return false };
    if grab_key(&conn, root, space, mods) {
        ungrab_key(&conn, root, space, mods);
        let _ = conn.flush();
        return false;
    }
    true
}

fn fake_key(conn: &RustConnection, root: u32, code: u8, down: bool) -> Result<(), BoxErr> {
    let kind = if down { KEY_PRESS_EVENT } else { KEY_RELEASE_EVENT };
    conn.xtest_fake_input(kind, code, 0, root, 0, 0, 0)?;
    Ok(())
}

/// Round trip to the server, so synthetic events are queued before we disconnect.
fn settle(conn: &RustConnection) -> Result<(), BoxErr> {
    conn.get_input_focus()?.reply()?;
    Ok(())
}

/// Send Ctrl+V to whatever window now has focus.
pub fn send_paste() {
    let _ = try_send_paste();
}

fn try_send_paste() -> Result<(), BoxErr> {
    let (conn, root) = connect()?;
    let keys = Keymap::load(&conn)?;
    let (Some(ctrl), Some(v)) = (keys.keycode(XK_CONTROL_L), keys.keycode(XK_V)) else {
        return Err("no Ctrl or V key on this keyboard".into());
    };
    // If the user is still holding Alt or Shift from the trigger, wait: the app would
    // otherwise see Ctrl+Alt+V.
    let busy = u16::from(KeyButMask::MOD1) | u16::from(KeyButMask::SHIFT);
    for _ in 0..80 {
        if u16::from(conn.query_pointer(root)?.reply()?.mask) & busy == 0 {
            break;
        }
        std::thread::sleep(Duration::from_millis(15));
    }
    for (code, down) in [(ctrl, true), (v, true), (v, false), (ctrl, false)] {
        fake_key(&conn, root, code, down)?;
    }
    conn.flush()?;
    settle(&conn)
}

/// Press and release a key that types nothing. After the wheel closes, an app that watched Alt
/// go down and up with nothing in between (Firefox, for one) would show its menu bar; a key
/// pressed in between stops that.
pub fn tap_unassigned_key() {
    let _ = try_tap();
}

fn try_tap() -> Result<(), BoxErr> {
    let (conn, root) = connect()?;
    let code = Keymap::load(&conn)?.unassigned().ok_or("no spare key code")?;
    fake_key(&conn, root, code, true)?;
    fake_key(&conn, root, code, false)?;
    conn.flush()?;
    settle(&conn)
}

/// Move the pointer to a screen position (physical pixels).
pub fn set_cursor_pos(x: i32, y: i32) {
    let _ = try_warp(x, y);
}

fn try_warp(x: i32, y: i32) -> Result<(), BoxErr> {
    let (conn, root) = connect()?;
    let clamp = |v: i32| v.clamp(i16::MIN as i32, i16::MAX as i32) as i16;
    conn.warp_pointer(x11rb::NONE, root, 0, 0, 0, 0, clamp(x), clamp(y))?;
    conn.flush()?;
    settle(&conn)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Keycodes 8..=11 with two keysyms each; 11 types nothing.
    fn map() -> Keymap {
        Keymap::new(8, 2, vec![XK_ESCAPE, 0, XK_SPACE, 0, 0x31, 0x21, 0, 0])
    }

    #[test]
    fn keys_are_found_by_keysym() {
        let m = map();
        assert_eq!(m.keycode(XK_ESCAPE), Some(8));
        assert_eq!(m.keycode(XK_SPACE), Some(9));
        assert_eq!(m.keycode(0x21), Some(10), "a shifted keysym counts");
        assert_eq!(m.keycode(XK_V), None);
    }

    #[test]
    fn a_key_lists_its_keysyms() {
        let m = map();
        assert_eq!(m.syms_of(10), [0x31, 0x21]);
        assert!(m.syms_of(7).is_empty(), "below the first keycode");
        assert!(m.syms_of(200).is_empty(), "past the last");
    }

    #[test]
    fn a_spare_key_is_one_that_types_nothing() {
        assert_eq!(map().unassigned(), Some(11));
        assert_eq!(Keymap::new(8, 1, vec![XK_SPACE]).unassigned(), None);
    }
}
