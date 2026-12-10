//! Platform-independent "hold to open" trigger logic.
//!
//! The Windows hook code (`hook_win.rs`) feeds raw key / mouse events in here,
//! and this state machine decides (a) whether to swallow the event so the
//! foreground app never sees it and (b) whether to emit a ring event.
//! Keeping it free of OS calls means it is unit-testable anywhere.

use std::sync::Mutex;

pub const VK_SPACE: u32 = 0x20;
pub const VK_MENU: u32 = 0x12; // Alt
pub const VK_LMENU: u32 = 0xA4;
pub const VK_RMENU: u32 = 0xA5;
pub const VK_ESCAPE: u32 = 0x1B;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Keyboard {
    Off,
    AltSpace,
    CtrlAltSpace,
    AltShiftSpace,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Mouse {
    Off,
    Middle,
    X1,
    X2,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum MouseBtn {
    Middle,
    X1,
    X2,
}

#[derive(Clone, Copy, Debug)]
pub struct Config {
    pub keyboard: Keyboard,
    pub mouse: Mouse,
    /// Open the ring in the middle of the screen (the pointer jumps there) instead of at the pointer.
    pub center: bool,
}

impl Config {
    pub const DEFAULT: Config = Config {
        keyboard: Keyboard::AltSpace,
        mouse: Mouse::Middle,
        center: false,
    };
}

/// Shared by the hook thread and the `set_trigger_config` command.
pub static CONFIG: Mutex<Config> = Mutex::new(Config::DEFAULT);

impl Keyboard {
    pub fn parse(s: &str) -> Self {
        match s {
            "alt+space" => Keyboard::AltSpace,
            "ctrl+alt+space" => Keyboard::CtrlAltSpace,
            "alt+shift+space" => Keyboard::AltShiftSpace,
            _ => Keyboard::Off,
        }
    }

    /// The settings id, as the UI stores it.
    pub fn id(self) -> &'static str {
        match self {
            Keyboard::Off => "off",
            Keyboard::AltSpace => "alt+space",
            Keyboard::CtrlAltSpace => "ctrl+alt+space",
            Keyboard::AltShiftSpace => "alt+shift+space",
        }
    }
}

impl Mouse {
    pub fn parse(s: &str) -> Self {
        match s {
            "middle" => Mouse::Middle,
            "x1" => Mouse::X1,
            "x2" => Mouse::X2,
            _ => Mouse::Off,
        }
    }
    fn matches(self, b: MouseBtn) -> bool {
        matches!(
            (self, b),
            (Mouse::Middle, MouseBtn::Middle) | (Mouse::X1, MouseBtn::X1) | (Mouse::X2, MouseBtn::X2)
        )
    }
}

/// What the app should do in response to the hold.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Event {
    /// Trigger pressed; cursor is at (x, y) in physical screen pixels.
    Down { x: i32, y: i32 },
    /// Cursor moved while the trigger is held.
    Move { x: i32, y: i32 },
    /// Trigger released.
    Up,
    /// A mouse button went down outside the overlay window while the ring or a panel waits for input.
    Outside,
    /// A number key (index 0..7) while the ring waits for a click.
    Pick(u8),
    /// Esc while the ring waits for a click.
    Escape,
}

/// What the overlay is showing, as far as the input hooks need to know.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum OverlayMode {
    Idle,
    /// The ring is up while the trigger is held.
    Held,
    /// The ring stayed up after a quick tap and waits for a click or a number key.
    Sticky,
    /// A tool panel is open.
    Panel,
}

impl OverlayMode {
    pub fn parse(s: &str) -> Self {
        match s {
            "held" => OverlayMode::Held,
            "sticky" => OverlayMode::Sticky,
            "panel" => OverlayMode::Panel,
            _ => OverlayMode::Idle,
        }
    }
}

/// The overlay's mode and where its window is on screen (physical px). The UI sets the mode,
/// the hooks read it.
#[derive(Clone, Copy, Debug)]
pub struct Overlay {
    pub mode: OverlayMode,
    /// Window rectangle: left, top, right, bottom.
    pub rect: (i32, i32, i32, i32),
}

impl Overlay {
    pub const fn new() -> Self {
        Overlay { mode: OverlayMode::Idle, rect: (0, 0, 0, 0) }
    }

    pub fn contains(&self, (x, y): (i32, i32)) -> bool {
        let (l, t, r, b) = self.rect;
        x >= l && x < r && y >= t && y < b
    }

    /// A click at `pt` should dismiss what is showing: it is outside the window while the ring is
    /// up (held or waiting for a click) or a panel is open. Clicks inside the window are the
    /// page's to handle. The trigger's own button never gets here: its hook handles it first.
    pub fn dismisses(&self, pt: (i32, i32)) -> bool {
        matches!(self.mode, OverlayMode::Held | OverlayMode::Sticky | OverlayMode::Panel) && !self.contains(pt)
    }

    /// Keys the hooks answer themselves while the ring waits for a click: 1-8 (top row or number
    /// pad) pick a slice and Esc closes. Done here, they work even when Windows refused to give
    /// the ring keyboard focus.
    pub fn sticky_key(&self, vk: u32) -> Option<Event> {
        if self.mode != OverlayMode::Sticky {
            return None;
        }
        match vk {
            0x31..=0x38 => Some(Event::Pick((vk - 0x31) as u8)),
            0x61..=0x68 => Some(Event::Pick((vk - 0x61) as u8)),
            VK_ESCAPE => Some(Event::Escape),
            _ => None,
        }
    }
}

pub static OVERLAY: Mutex<Overlay> = Mutex::new(Overlay::new());

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Source {
    None,
    Key,
    Mouse,
}

#[derive(Debug)]
pub struct Out {
    pub swallow: bool,
    pub event: Option<Event>,
}

const PASS: Out = Out { swallow: false, event: None };

pub struct KeyInput {
    pub vk: u32,
    pub up: bool,
    pub alt: bool,
    pub ctrl: bool,
    pub shift: bool,
    pub cursor: (i32, i32),
}

pub struct Machine {
    source: Source,
    /// After Alt is released before Space, the later Space key-up must still be
    /// swallowed so the foreground app does not see a stray release.
    swallow_space_up: bool,
}

impl Machine {
    pub const fn new() -> Self {
        Machine { source: Source::None, swallow_space_up: false }
    }

    pub fn key(&mut self, cfg: &Config, k: KeyInput) -> Out {
        if k.vk == VK_SPACE {
            if !k.up {
                if self.source == Source::Key {
                    // Auto-repeat while held.
                    return Out { swallow: true, event: None };
                }
                let combo = match cfg.keyboard {
                    Keyboard::Off => false,
                    Keyboard::AltSpace => k.alt && !k.ctrl && !k.shift,
                    Keyboard::CtrlAltSpace => k.alt && k.ctrl && !k.shift,
                    Keyboard::AltShiftSpace => k.alt && k.shift && !k.ctrl,
                };
                if combo && self.source == Source::None {
                    self.source = Source::Key;
                    return Out {
                        swallow: true,
                        event: Some(Event::Down { x: k.cursor.0, y: k.cursor.1 }),
                    };
                }
                return PASS;
            }
            // Space released.
            if self.source == Source::Key {
                self.source = Source::None;
                self.swallow_space_up = false;
                return Out { swallow: true, event: Some(Event::Up) };
            }
            if self.swallow_space_up {
                self.swallow_space_up = false;
                return Out { swallow: true, event: None };
            }
            return PASS;
        }

        // Alt released first: end the hold, but let the Alt release through.
        if k.up && matches!(k.vk, VK_MENU | VK_LMENU | VK_RMENU) && self.source == Source::Key {
            self.source = Source::None;
            self.swallow_space_up = true;
            return Out { swallow: false, event: Some(Event::Up) };
        }
        PASS
    }

    pub fn mouse_button(&mut self, cfg: &Config, btn: MouseBtn, up: bool, pos: (i32, i32)) -> Out {
        if !cfg.mouse.matches(btn) {
            return PASS;
        }
        if !up {
            if self.source == Source::None {
                self.source = Source::Mouse;
                return Out { swallow: true, event: Some(Event::Down { x: pos.0, y: pos.1 }) };
            }
            return PASS;
        }
        if self.source == Source::Mouse {
            self.source = Source::None;
            return Out { swallow: true, event: Some(Event::Up) };
        }
        PASS
    }

    pub fn mouse_move(&mut self, pos: (i32, i32)) -> Out {
        if self.source != Source::None {
            Out { swallow: false, event: Some(Event::Move { x: pos.0, y: pos.1 }) }
        } else {
            PASS
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ALT_SPACE: Config = Config { keyboard: Keyboard::AltSpace, mouse: Mouse::Middle, center: false };

    fn space(up: bool, alt: bool, ctrl: bool) -> KeyInput {
        KeyInput { vk: VK_SPACE, up, alt, ctrl, shift: false, cursor: (100, 200) }
    }
    fn alt_up() -> KeyInput {
        KeyInput { vk: VK_LMENU, up: true, alt: false, ctrl: false, shift: false, cursor: (0, 0) }
    }

    #[test]
    fn alt_space_hold_and_release() {
        let mut m = Machine::new();
        let d = m.key(&ALT_SPACE, space(false, true, false));
        assert!(d.swallow);
        assert_eq!(d.event, Some(Event::Down { x: 100, y: 200 }));
        // key repeat is swallowed, no new event
        let r = m.key(&ALT_SPACE, space(false, true, false));
        assert!(r.swallow && r.event.is_none());
        let u = m.key(&ALT_SPACE, space(true, true, false));
        assert!(u.swallow);
        assert_eq!(u.event, Some(Event::Up));
    }

    #[test]
    fn plain_space_passes_through() {
        let mut m = Machine::new();
        let d = m.key(&ALT_SPACE, space(false, false, false));
        assert!(!d.swallow && d.event.is_none());
        let u = m.key(&ALT_SPACE, space(true, false, false));
        assert!(!u.swallow && u.event.is_none());
    }

    #[test]
    fn ctrl_alt_space_does_not_trigger_alt_space_mode() {
        let mut m = Machine::new();
        let d = m.key(&ALT_SPACE, space(false, true, true));
        assert!(!d.swallow && d.event.is_none());
    }

    #[test]
    fn ctrl_alt_space_mode() {
        let cfg = Config { keyboard: Keyboard::CtrlAltSpace, mouse: Mouse::Off, center: false };
        let mut m = Machine::new();
        assert!(m.key(&cfg, space(false, true, false)).event.is_none());
        assert!(m.key(&cfg, space(false, true, true)).event.is_some());
    }

    #[test]
    fn alt_released_before_space_ends_hold_and_swallows_space_up() {
        let mut m = Machine::new();
        m.key(&ALT_SPACE, space(false, true, false));
        let a = m.key(&ALT_SPACE, alt_up());
        assert!(!a.swallow, "Alt release must reach the app");
        assert_eq!(a.event, Some(Event::Up));
        let s = m.key(&ALT_SPACE, space(true, false, false));
        assert!(s.swallow && s.event.is_none());
        // and only once
        let s2 = m.key(&ALT_SPACE, space(true, false, false));
        assert!(!s2.swallow);
    }

    #[test]
    fn keyboard_off_never_triggers() {
        let cfg = Config { keyboard: Keyboard::Off, mouse: Mouse::Off, center: false };
        let mut m = Machine::new();
        assert!(!m.key(&cfg, space(false, true, false)).swallow);
    }

    #[test]
    fn middle_button_hold_move_release() {
        let mut m = Machine::new();
        let d = m.mouse_button(&ALT_SPACE, MouseBtn::Middle, false, (5, 6));
        assert!(d.swallow);
        assert_eq!(d.event, Some(Event::Down { x: 5, y: 6 }));
        let mv = m.mouse_move((9, 9));
        assert!(!mv.swallow);
        assert_eq!(mv.event, Some(Event::Move { x: 9, y: 9 }));
        let u = m.mouse_button(&ALT_SPACE, MouseBtn::Middle, true, (9, 9));
        assert!(u.swallow);
        assert_eq!(u.event, Some(Event::Up));
        // moves after release emit nothing
        assert!(m.mouse_move((1, 1)).event.is_none());
    }

    #[test]
    fn other_mouse_button_passes() {
        let mut m = Machine::new();
        let d = m.mouse_button(&ALT_SPACE, MouseBtn::X1, false, (0, 0));
        assert!(!d.swallow && d.event.is_none());
    }

    #[test]
    fn x2_button_when_configured() {
        let cfg = Config { keyboard: Keyboard::Off, mouse: Mouse::X2, center: false };
        let mut m = Machine::new();
        assert!(m.mouse_button(&cfg, MouseBtn::X2, false, (0, 0)).swallow);
        assert!(m.mouse_button(&cfg, MouseBtn::X2, true, (0, 0)).swallow);
    }

    #[test]
    fn second_trigger_ignored_while_active() {
        let mut m = Machine::new();
        m.key(&ALT_SPACE, space(false, true, false));
        let d = m.mouse_button(&ALT_SPACE, MouseBtn::Middle, false, (0, 0));
        assert!(!d.swallow && d.event.is_none());
        // and its release must not end the keyboard hold
        let u = m.mouse_button(&ALT_SPACE, MouseBtn::Middle, true, (0, 0));
        assert!(!u.swallow && u.event.is_none());
    }

    #[test]
    fn config_parsing() {
        assert_eq!(Keyboard::parse("alt+space"), Keyboard::AltSpace);
        assert_eq!(Keyboard::parse("nope"), Keyboard::Off);
        assert_eq!(Mouse::parse("x1"), Mouse::X1);
        assert_eq!(Mouse::parse("off"), Mouse::Off);
        for k in [Keyboard::Off, Keyboard::AltSpace, Keyboard::CtrlAltSpace, Keyboard::AltShiftSpace] {
            assert_eq!(Keyboard::parse(k.id()), k);
        }
    }

    #[test]
    fn alt_shift_space_mode() {
        let cfg = Config { keyboard: Keyboard::AltShiftSpace, mouse: Mouse::Off, center: false };
        let mut m = Machine::new();
        assert!(m.key(&cfg, space(false, true, false)).event.is_none(), "plain Alt+Space is left alone");
        let d = m.key(&cfg, KeyInput { shift: true, ..space(false, true, false) });
        assert!(d.swallow && d.event.is_some());
    }

    #[test]
    fn alt_space_mode_ignores_alt_shift_space() {
        let mut m = Machine::new();
        let d = m.key(&ALT_SPACE, KeyInput { shift: true, ..space(false, true, false) });
        assert!(!d.swallow && d.event.is_none());
    }

    #[test]
    fn overlay_dismisses_only_outside_while_showing() {
        let mut o = Overlay { mode: OverlayMode::Panel, rect: (100, 100, 800, 800) };
        assert!(o.dismisses((50, 400)));
        assert!(!o.dismisses((400, 400)), "inside the window the page decides");
        o.mode = OverlayMode::Held;
        assert!(o.dismisses((50, 400)), "a click elsewhere cancels a ring that is still held");
        assert!(!o.dismisses((400, 400)));
        o.mode = OverlayMode::Sticky;
        assert!(o.dismisses((900, 400)));
        o.mode = OverlayMode::Idle;
        assert!(!o.dismisses((900, 400)));
    }

    #[test]
    fn sticky_ring_takes_number_keys_and_escape() {
        let mut o = Overlay { mode: OverlayMode::Sticky, rect: (0, 0, 10, 10) };
        assert_eq!(o.sticky_key(0x31), Some(Event::Pick(0)));
        assert_eq!(o.sticky_key(0x38), Some(Event::Pick(7)));
        assert_eq!(o.sticky_key(0x63), Some(Event::Pick(2)), "number pad 3");
        assert_eq!(o.sticky_key(0x39), None, "9 is not a slot");
        assert_eq!(o.sticky_key(VK_ESCAPE), Some(Event::Escape));
        o.mode = OverlayMode::Panel;
        assert_eq!(o.sticky_key(0x31), None, "panels get their own keys");
        assert_eq!(OverlayMode::parse("sticky"), OverlayMode::Sticky);
        assert_eq!(OverlayMode::parse("whatever"), OverlayMode::Idle);
    }
}
