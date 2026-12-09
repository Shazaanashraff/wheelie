//! The reminder pop-up window: placing it in a screen corner and showing it without taking focus.
//!
//! The page (`src/toast/main.ts`) decides *what* to show and how tall that is; this decides *where*.
//! The window is small, transparent and always on top, and is resized to fit its cards, so it never
//! covers more of the screen than the cards themselves.

use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Vertical {
    Top,
    Bottom,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Horizontal {
    Left,
    Center,
    Right,
}

/// "top-right", "bottom-center" and so on. Anything unrecognised falls back to top right.
pub fn parse_pos(s: &str) -> (Vertical, Horizontal) {
    let (v, h) = s.split_once('-').unwrap_or(("top", "right"));
    let v = if v == "bottom" { Vertical::Bottom } else { Vertical::Top };
    let h = match h {
        "left" => Horizontal::Left,
        "center" => Horizontal::Center,
        _ => Horizontal::Right,
    };
    (v, h)
}

/// Where the window's top-left corner goes, in physical pixels.
///
/// `area` is the part of the monitor apps may use (x, y, width, height), so the bottom positions
/// clear the taskbar. `margin` is the gap to the screen edge and may be negative (the window then
/// reaches past the edge, which is only transparent padding).
pub fn place(area: (i32, i32, i32, i32), size: (i32, i32), pos: (Vertical, Horizontal), margin: i32) -> (i32, i32) {
    let (ax, ay, aw, ah) = area;
    let x = match pos.1 {
        Horizontal::Left => ax + margin,
        Horizontal::Center => ax + (aw - size.0) / 2,
        Horizontal::Right => ax + aw - size.0 - margin,
    };
    let y = match pos.0 {
        Vertical::Top => ay + margin,
        Vertical::Bottom => ay + ah - size.1 - margin,
    };
    (x, y)
}

/// Size the pop-up window to its cards, put it in the chosen corner of the chosen screen, and show
/// it. `w`, `h` and `margin` are logical pixels; `screen` is "pointer" or "main".
#[tauri::command]
pub fn toast_layout(app: AppHandle, w: f64, h: f64, pos: String, margin: f64, screen: String) {
    let Some(win) = app.get_webview_window("toast") else { return };
    let mon = if screen == "main" {
        win.primary_monitor().ok().flatten()
    } else {
        let (cx, cy) = win.cursor_position().map(|p| (p.x as i32, p.y as i32)).unwrap_or((0, 0));
        crate::monitor_at(&win, cx, cy)
    };
    let Some(mon) = mon else { return };
    let scale = mon.scale_factor();
    let wa = mon.work_area();
    let area = (wa.position.x, wa.position.y, wa.size.width as i32, wa.size.height as i32);
    let size = ((w * scale).round() as i32, (h * scale).round() as i32);
    let (x, y) = place(area, size, parse_pos(&pos), (margin * scale).round() as i32);
    // Position, size, position again: moving between monitors with different scaling can make
    // Windows resize the window under us (the overlay does the same, see prepare() in main.rs).
    let _ = win.set_position(PhysicalPosition::new(x, y));
    let _ = win.set_size(PhysicalSize::new(size.0.max(1) as u32, size.1.max(1) as u32));
    let _ = win.set_position(PhysicalPosition::new(x, y));
    crate::winutil::show_without_focus(&win);
}

#[tauri::command]
pub fn toast_hide(app: AppHandle) {
    if let Some(win) = app.get_webview_window("toast") {
        let _ = win.hide();
    }
}

/// "Open list" on a reminder: the overlay listens for this and opens the To-do tool.
#[tauri::command]
pub fn toast_open_list(app: AppHandle) {
    let _ = app.emit("app:open-tool", "todo");
}

#[cfg(test)]
mod tests {
    use super::*;
    use Horizontal::*;
    use Vertical::*;

    // A 1920x1080 screen with a 48 px taskbar along the bottom.
    const AREA: (i32, i32, i32, i32) = (0, 0, 1920, 1032);
    const SIZE: (i32, i32) = (360, 140);

    #[test]
    fn six_spots_on_one_screen() {
        assert_eq!(place(AREA, SIZE, (Top, Left), 16), (16, 16));
        assert_eq!(place(AREA, SIZE, (Top, Center), 16), (780, 16));
        assert_eq!(place(AREA, SIZE, (Top, Right), 16), (1544, 16));
        assert_eq!(place(AREA, SIZE, (Bottom, Left), 16), (16, 876));
        assert_eq!(place(AREA, SIZE, (Bottom, Center), 16), (780, 876));
        assert_eq!(place(AREA, SIZE, (Bottom, Right), 16), (1544, 876));
    }

    #[test]
    fn bottom_spots_sit_above_the_taskbar() {
        // The work area ends at 1032, not at the screen's 1080, so the window does too.
        let (_, y) = place(AREA, SIZE, (Bottom, Right), 0);
        assert_eq!(y + SIZE.1, 1032);
    }

    #[test]
    fn a_second_monitor_keeps_its_own_origin() {
        // A monitor to the left of the main one, and another above it.
        assert_eq!(place((-1920, 0, 1920, 1080), SIZE, (Top, Right), 16), (-376, 16));
        assert_eq!(place((0, -1080, 2560, 1080), SIZE, (Bottom, Left), 16), (16, -156));
    }

    #[test]
    fn size_and_margin_scale_with_dpi() {
        // At 150%: a 340 wide card plus padding is 360 logical = 540 physical; 16 logical = 24.
        let size = ((360.0_f64 * 1.5).round() as i32, (100.0_f64 * 1.5).round() as i32);
        let margin = (16.0_f64 * 1.5).round() as i32;
        assert_eq!(place((0, 0, 2880, 1620), size, (Top, Right), margin), (2880 - 540 - 24, 24));
    }

    #[test]
    fn a_negative_margin_pushes_the_window_past_the_edge() {
        // The page asks for margin 0 with 10 px of padding around the card: the card is flush.
        assert_eq!(place(AREA, SIZE, (Top, Left), -10), (-10, -10));
    }

    #[test]
    fn positions_parse_and_bad_ones_fall_back_to_top_right() {
        assert_eq!(parse_pos("bottom-left"), (Bottom, Left));
        assert_eq!(parse_pos("top-center"), (Top, Center));
        assert_eq!(parse_pos("top-right"), (Top, Right));
        assert_eq!(parse_pos("middle"), (Top, Right));
        assert_eq!(parse_pos(""), (Top, Right));
    }
}
