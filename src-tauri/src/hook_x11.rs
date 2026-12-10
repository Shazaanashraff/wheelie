//! X11 input capture for Linux: the counterpart of `hook_win.rs`.
//!
//! X has no "see every key and swallow some" hook, so the trigger is taken with grabs instead.
//! Alt+Space (or the chosen combination) and the chosen mouse button are grabbed on the root
//! window, which sends exactly those presses to Wheelie and to nobody else; that is how they
//! are swallowed. Everything else is left alone. Three more things are needed:
//!
//! * While the ring waits for a click (sticky), 1-8 and Esc are grabbed too, so they pick a
//!   slice or close it even when the window manager gave the ring no keyboard focus.
//! * Pointer position while the trigger is held is read by polling every few milliseconds.
//! * Clicks outside the ring are seen through XInput2 raw button events, which arrive without
//!   taking the click away from the app under it.
//!
//! Like `hook_win.rs` this is thin OS glue: every decision is made by `trigger::Machine`. The
//! thread sleeps in `poll(2)` on the X connection and a wake-up pipe, so it costs nothing while
//! the wheel is not in use. `wake` makes it look again after the settings or the overlay mode
//! changed.
//!
//! Wayland has no way to do any of this. Wheelie asks for an X11 window system (see `main`), so
//! under Wayland it only reaches X11 apps through XWayland.

use std::collections::HashSet;
use std::os::fd::AsRawFd;
use std::sync::atomic::{AtomicBool, AtomicI32, Ordering};
use std::sync::mpsc::Sender;
use std::sync::{Mutex, MutexGuard, OnceLock};

use x11rb::connection::Connection;
use x11rb::protocol::xinput::{self, ConnectionExt as _};
use x11rb::protocol::xkb::{self, ConnectionExt as _};
use x11rb::protocol::xproto::{ButtonIndex, ConnectionExt as _, EventMask, GrabMode, ModMask};
use x11rb::protocol::Event as XEvent;
use x11rb::rust_connection::RustConnection;

use crate::trigger::{Config, Event, KeyInput, Keyboard, Machine, Mouse, MouseBtn, Out, Overlay, OverlayMode, CONFIG, OVERLAY, VK_ESCAPE, VK_LMENU, VK_RMENU, VK_SPACE};
use crate::x11util::{self as xu, BoxErr, Keymap};

static MACHINE: Mutex<Machine> = Mutex::new(Machine::new());
static TX: OnceLock<Sender<Event>> = OnceLock::new();
/// Write end of the wake-up pipe, or -1.
static WAKE: AtomicI32 = AtomicI32::new(-1);
/// The grab for the chosen keyboard shortcut was refused: another app holds it.
static KEY_GRAB_FAILED: AtomicBool = AtomicBool::new(false);
/// The grabs for the current settings are in place.
static READY: AtomicBool = AtomicBool::new(false);

fn machine() -> MutexGuard<'static, Machine> {
    MACHINE.lock().unwrap_or_else(|e| e.into_inner())
}

fn cfg() -> Config {
    *CONFIG.lock().unwrap_or_else(|e| e.into_inner())
}

fn overlay() -> Overlay {
    *OVERLAY.lock().unwrap_or_else(|e| e.into_inner())
}

fn send(ev: Event) {
    if let Some(tx) = TX.get() {
        let _ = tx.send(ev);
    }
}

/// Make the hook thread re-read the settings and the overlay mode. Cheap; call it after either
/// changes.
pub fn wake() {
    let fd = WAKE.load(Ordering::Relaxed);
    if fd >= 0 {
        // A full pipe or a closed one both mean "already awake" or "gone": nothing to do.
        unsafe { libc::write(fd, [1u8].as_ptr().cast(), 1) };
    }
}

/// Another app already holds Wheelie's keyboard shortcut, so the wheel cannot open with it.
pub fn key_grab_failed() -> bool {
    KEY_GRAB_FAILED.load(Ordering::SeqCst)
}

// ----- what to grab -------------------------------------------------------------

/// What the grabs should be, given the settings and what the overlay is showing.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
struct Wanted {
    keyboard: Keyboard,
    mouse: Mouse,
    /// The ring waits for a click: 1-8 and Esc are ours.
    sticky: bool,
}

fn wanted() -> Wanted {
    let c = cfg();
    Wanted { keyboard: c.keyboard, mouse: c.mouse, sticky: overlay().mode == OverlayMode::Sticky }
}

/// Modifiers the shortcut needs, besides the lock keys.
fn base_mods(k: Keyboard) -> Option<u16> {
    match k {
        Keyboard::Off => None,
        Keyboard::AltSpace => Some(xu::MOD1),
        Keyboard::CtrlAltSpace => Some(xu::MOD1 | xu::CONTROL),
        Keyboard::AltShiftSpace => Some(xu::MOD1 | xu::SHIFT),
    }
}

/// X button number of a mouse trigger.
fn button_of(m: Mouse) -> Option<u8> {
    match m {
        Mouse::Off => None,
        Mouse::Middle => Some(2),
        Mouse::X1 => Some(8),
        Mouse::X2 => Some(9),
    }
}

enum Grab {
    Key(u8, u16),
    Button(u8),
}

#[derive(Default)]
struct Grabs {
    want: Option<Wanted>,
    held: Vec<Grab>,
}

impl Grabs {
    fn release(&mut self, conn: &RustConnection, root: u32) {
        for g in self.held.drain(..) {
            match g {
                Grab::Key(code, mods) => xu::ungrab_key(conn, root, code, mods),
                Grab::Button(b) => {
                    let _ = conn.ungrab_button(ButtonIndex::from(b), root, ModMask::ANY);
                }
            }
        }
        let _ = conn.flush();
    }

    /// Take the grabs `want` calls for, replacing whatever was held.
    fn apply(&mut self, conn: &RustConnection, root: u32, keys: &Keymap, want: Wanted) {
        self.release(conn, root);
        self.want = Some(want);

        let mut failed = false;
        if let (Some(base), Some(space)) = (base_mods(want.keyboard), keys.keycode(xu::XK_SPACE)) {
            let mut taken = Vec::new();
            for lock in xu::LOCK_STATES {
                let mods = base | lock;
                if xu::grab_key(conn, root, space, mods) {
                    taken.push(Grab::Key(space, mods));
                } else if lock == 0 {
                    // Someone else holds the plain shortcut: do not half-own it with Num Lock on.
                    failed = true;
                    break;
                }
            }
            if failed {
                for g in taken {
                    if let Grab::Key(code, mods) = g {
                        xu::ungrab_key(conn, root, code, mods);
                    }
                }
            } else {
                self.held.extend(taken);
            }
        }
        KEY_GRAB_FAILED.store(failed, Ordering::SeqCst);

        if let Some(b) = button_of(want.mouse) {
            let mask = EventMask::BUTTON_PRESS | EventMask::BUTTON_RELEASE;
            let ok = conn
                .grab_button(false, root, mask, GrabMode::ASYNC, GrabMode::ASYNC, x11rb::NONE, x11rb::NONE, ButtonIndex::from(b), ModMask::ANY)
                .is_ok_and(|c| c.check().is_ok());
            if ok {
                self.held.push(Grab::Button(b));
            } else {
                eprintln!("wheelie: another app holds mouse button {b}");
            }
        }

        if want.sticky {
            let mut codes: HashSet<u8> = HashSet::new();
            let syms = (0x31..=0x38).chain(xu::XK_KP_1..=xu::XK_KP_1 + 7).chain([xu::XK_ESCAPE]);
            for sym in syms {
                if let Some(code) = keys.keycode(sym) {
                    codes.insert(code);
                }
            }
            for code in codes {
                if xu::grab_key(conn, root, code, xu::ANY) {
                    self.held.push(Grab::Key(code, xu::ANY));
                }
            }
        }
        let _ = conn.flush();
    }
}

// ----- turning X events into trigger input ---------------------------------------

/// What `trigger::Machine` is told a key is.
fn vk_of(keys: &Keymap, code: u8) -> u32 {
    for &sym in keys.syms_of(code) {
        match sym {
            xu::XK_SPACE => return VK_SPACE,
            xu::XK_ESCAPE => return VK_ESCAPE,
            // Digits: the virtual-key codes are the ASCII codes.
            0x31..=0x38 => return sym,
            // Keypad digits: 0x61.. in virtual-key codes.
            xu::XK_KP_1..=0xffb8 => return 0x61 + (sym - xu::XK_KP_1),
            xu::XK_ALT_L => return VK_LMENU,
            xu::XK_ALT_R => return VK_RMENU,
            _ => {}
        }
    }
    0
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Held {
    No,
    Key,
    Mouse,
}

struct State {
    held: Held,
    last_pos: (i32, i32),
}

impl State {
    /// Pass a decision of the machine on, and note whether the trigger is down.
    fn dispatch(&mut self, out: Out, source: Held) {
        match out.event {
            Some(Event::Down { x, y }) => {
                self.held = source;
                // The pointer is where the press was: only a real move is a Move, as on Windows.
                self.last_pos = (x, y);
            }
            Some(Event::Up) => {
                if self.held == Held::Key {
                    // The wheel closed: stop an app that saw a bare Alt tap from showing its menu.
                    std::thread::spawn(xu::tap_unassigned_key);
                }
                self.held = Held::No;
            }
            _ => {}
        }
        if let Some(ev) = out.event {
            send(ev);
        }
    }

    fn key(&mut self, keys: &Keymap, code: u8, up: bool, state: u16, at: (i16, i16)) {
        let vk = vk_of(keys, code);
        if !up {
            if let Some(ev) = overlay().sticky_key(vk) {
                send(ev);
                return;
            }
        }
        if vk == 0 {
            return;
        }
        let out = machine().key(
            &cfg(),
            KeyInput { vk, up, alt: state & xu::MOD1 != 0, ctrl: state & xu::CONTROL != 0, shift: state & xu::SHIFT != 0, cursor: (at.0 as i32, at.1 as i32) },
        );
        self.dispatch(out, Held::Key);
    }

    fn button(&mut self, code: u8, up: bool, at: (i16, i16)) {
        let btn = match code {
            2 => MouseBtn::Middle,
            8 => MouseBtn::X1,
            9 => MouseBtn::X2,
            _ => return,
        };
        let out = machine().mouse_button(&cfg(), btn, up, (at.0 as i32, at.1 as i32));
        self.dispatch(out, Held::Mouse);
    }

    fn pointer_moved(&mut self, pos: (i32, i32)) {
        if pos != self.last_pos {
            self.last_pos = pos;
            let out = machine().mouse_move(pos);
            self.dispatch(out, self.held);
        }
    }
}

// ----- the thread ---------------------------------------------------------------

fn pointer(conn: &RustConnection, root: u32) -> Option<(i32, i32)> {
    let p = conn.query_pointer(root).ok()?.reply().ok()?;
    Some((p.root_x as i32, p.root_y as i32))
}

/// XInput2 raw button presses reach us even when another client has the click, which is how a
/// click outside the ring is noticed. Not fatal if the server lacks it.
fn watch_raw_buttons(conn: &RustConnection, root: u32) -> Result<(), BoxErr> {
    conn.xinput_xi_query_version(2, 0)?.reply()?;
    let all_master: xinput::DeviceId = 1;
    conn.xinput_xi_select_events(root, &[xinput::EventMask { deviceid: all_master, mask: vec![xinput::XIEventMask::RAW_BUTTON_PRESS] }])?.check()?;
    Ok(())
}

/// Without this, holding a key makes X send a release and a press for every repeat, and the
/// wheel would close and reopen while the shortcut is held.
fn detectable_auto_repeat(conn: &RustConnection) -> Result<(), BoxErr> {
    conn.xkb_use_extension(1, 0)?.reply()?;
    let flag = xkb::PerClientFlag::DETECTABLE_AUTO_REPEAT;
    conn.xkb_per_client_flags(xkb::ID::USE_CORE_KBD.into(), flag, flag, xkb::BoolCtrl::from(0u8), xkb::BoolCtrl::from(0u8), xkb::BoolCtrl::from(0u8))?.reply()?;
    Ok(())
}

fn drain(fd: i32) {
    let mut buf = [0u8; 64];
    while unsafe { libc::read(fd, buf.as_mut_ptr().cast(), buf.len()) } > 0 {}
}

fn run(wake_read: i32) -> Result<(), BoxErr> {
    let (conn, root) = xu::connect()?;
    if let Err(e) = watch_raw_buttons(&conn, root) {
        eprintln!("wheelie: clicks outside the ring will not close it: {e}");
    }
    if let Err(e) = detectable_auto_repeat(&conn) {
        eprintln!("wheelie: holding the shortcut may flicker: {e}");
    }

    let mut keys = Keymap::load(&conn)?;
    let mut grabs = Grabs::default();
    let mut st = State { held: Held::No, last_pos: (i32::MIN, i32::MIN) };
    let xfd = conn.stream().as_raw_fd();

    loop {
        let want = wanted();
        if grabs.want != Some(want) {
            grabs.apply(&conn, root, &keys, want);
            READY.store(true, Ordering::SeqCst);
        }

        while let Some(ev) = conn.poll_for_event()? {
            match ev {
                XEvent::KeyPress(e) => st.key(&keys, e.detail, false, u16::from(e.state), (e.root_x, e.root_y)),
                XEvent::KeyRelease(e) => st.key(&keys, e.detail, true, u16::from(e.state), (e.root_x, e.root_y)),
                XEvent::ButtonPress(e) => st.button(e.detail, false, (e.root_x, e.root_y)),
                XEvent::ButtonRelease(e) => st.button(e.detail, true, (e.root_x, e.root_y)),
                XEvent::XinputRawButtonPress(e) => {
                    // The trigger button is handled by its grab; this is for every other click.
                    if button_of(cfg().mouse).map(u32::from) != Some(e.detail) {
                        if let Some(pos) = pointer(&conn, root) {
                            if overlay().dismisses(pos) {
                                send(Event::Outside);
                            }
                        }
                    }
                }
                XEvent::MappingNotify(_) => {
                    // The layout changed: the keycodes behind Space, 1-8 and Esc may have moved.
                    if let Ok(k) = Keymap::load(&conn) {
                        keys = k;
                        grabs.want = None;
                    }
                }
                _ => {}
            }
        }
        conn.flush()?;
        if grabs.want != Some(wanted()) {
            continue;
        }

        // While the trigger is held, look at the pointer every few milliseconds. Otherwise sleep
        // until X or `wake` has something for us.
        let timeout = if st.held != Held::No { 8 } else { -1 };
        let mut fds = [libc::pollfd { fd: xfd, events: libc::POLLIN, revents: 0 }, libc::pollfd { fd: wake_read, events: libc::POLLIN, revents: 0 }];
        unsafe { libc::poll(fds.as_mut_ptr(), fds.len() as libc::nfds_t, timeout) };
        if fds[1].revents & libc::POLLIN != 0 {
            drain(wake_read);
        }
        if st.held != Held::No {
            if let Some(pos) = pointer(&conn, root) {
                st.pointer_moved(pos);
            }
        }
    }
}

/// Start the input thread. Events go to `tx`, as with the Windows hooks.
pub fn spawn(tx: Sender<Event>) {
    let _ = TX.set(tx);
    let mut fds = [0i32; 2];
    if unsafe { libc::pipe2(fds.as_mut_ptr(), libc::O_NONBLOCK | libc::O_CLOEXEC) } != 0 {
        eprintln!("wheelie: could not create the wake-up pipe; settings changes may take a moment");
        fds = [-1, -1];
    }
    WAKE.store(fds[1], Ordering::Relaxed);
    let wake_read = fds[0];
    std::thread::Builder::new()
        .name("wheelie-x11".into())
        .spawn(move || {
            if let Err(e) = run(wake_read) {
                eprintln!("wheelie: input capture stopped: {e}");
            }
        })
        .expect("spawn input thread");
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc;
    use std::time::{Duration, Instant};
    use x11rb::protocol::xproto::{BUTTON_PRESS_EVENT, BUTTON_RELEASE_EVENT, KEY_PRESS_EVENT, KEY_RELEASE_EVENT};
    use x11rb::protocol::xtest::ConnectionExt as _;

    #[test]
    fn keys_are_named_for_the_trigger_logic() {
        // 8: Esc, 9: Space, 10: "1", 11: keypad 1, 12: Alt_L, 13: Alt_R, 14: a letter.
        let k = Keymap::new(8, 2, vec![xu::XK_ESCAPE, 0, xu::XK_SPACE, 0, 0x31, 0x21, 0xff9c, xu::XK_KP_1, xu::XK_ALT_L, 0, xu::XK_ALT_R, 0, 0x61, 0x41]);
        assert_eq!(vk_of(&k, 8), VK_ESCAPE);
        assert_eq!(vk_of(&k, 9), VK_SPACE);
        assert_eq!(vk_of(&k, 10), 0x31);
        assert_eq!(vk_of(&k, 11), 0x61, "keypad 1, found past its Num-Lock-off keysym");
        assert_eq!(vk_of(&k, 12), VK_LMENU);
        assert_eq!(vk_of(&k, 13), VK_RMENU);
        assert_eq!(vk_of(&k, 14), 0);
        assert_eq!(vk_of(&k, 99), 0);
    }

    #[test]
    fn shortcuts_and_buttons_map_to_grabs() {
        assert_eq!(base_mods(Keyboard::Off), None);
        assert_eq!(base_mods(Keyboard::AltSpace), Some(xu::MOD1));
        assert_eq!(base_mods(Keyboard::CtrlAltSpace), Some(xu::MOD1 | xu::CONTROL));
        assert_eq!(base_mods(Keyboard::AltShiftSpace), Some(xu::MOD1 | xu::SHIFT));
        assert_eq!([Mouse::Off, Mouse::Middle, Mouse::X1, Mouse::X2].map(button_of), [None, Some(2), Some(8), Some(9)]);
    }

    /// The next event that is not a pointer move (the pointer may legitimately move meanwhile).
    fn expect(rx: &mpsc::Receiver<Event>, what: &str) -> Event {
        loop {
            match rx.recv_timeout(Duration::from_secs(3)) {
                Ok(Event::Move { .. }) => continue,
                Ok(ev) => return ev,
                Err(_) => panic!("no event for {what}"),
            }
        }
    }

    /// End to end against a real X server, with synthetic input from XTEST. Needs a display:
    /// CI runs it as `xvfb-run -a cargo test`. Without one it does nothing.
    #[test]
    fn alt_space_and_the_middle_button_open_and_close_the_wheel() {
        if std::env::var_os("DISPLAY").is_none() {
            eprintln!("no X display: skipping the end-to-end input test");
            return;
        }
        let (tx, rx) = mpsc::channel();
        spawn(tx);
        let start = Instant::now();
        while !READY.load(Ordering::SeqCst) {
            assert!(start.elapsed() < Duration::from_secs(5), "the grabs were never taken");
            std::thread::sleep(Duration::from_millis(20));
        }

        let (conn, root) = xu::connect().unwrap();
        let keys = Keymap::load(&conn).unwrap();
        let (alt, space) = (keys.keycode(xu::XK_ALT_L).unwrap(), keys.keycode(xu::XK_SPACE).unwrap());
        let fake = |kind: u8, detail: u8| {
            conn.xtest_fake_input(kind, detail, 0, root, 0, 0, 0).unwrap();
            conn.flush().unwrap();
        };

        // Alt + Space held, then let go.
        assert!(!key_grab_failed());
        fake(KEY_PRESS_EVENT, alt);
        fake(KEY_PRESS_EVENT, space);
        assert!(matches!(expect(&rx, "Alt+Space down"), Event::Down { .. }));
        fake(KEY_RELEASE_EVENT, space);
        assert_eq!(expect(&rx, "Alt+Space up"), Event::Up);
        fake(KEY_RELEASE_EVENT, alt);

        // Holding the middle button.
        fake(BUTTON_PRESS_EVENT, 2);
        assert!(matches!(expect(&rx, "middle button down"), Event::Down { .. }));
        fake(BUTTON_RELEASE_EVENT, 2);
        assert_eq!(expect(&rx, "middle button up"), Event::Up);

        // Wheelie holds Alt+Space itself, so that shortcut reads as taken, and a free one does not.
        assert!(xu::combo_taken(xu::MOD1));
        assert!(!xu::combo_taken(xu::MOD1 | xu::CONTROL));
    }
}
