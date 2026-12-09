//! Starting apps, folders and links from the text a launcher slot or the Apps tool holds.
//!
//! Windows' shell takes `notepad.exe` or `C:\...\app.exe` as it is. Linux has no "open this
//! name": links and paths that exist go to the desktop's default handler (`xdg-open`), and
//! anything else is a command to run, with its arguments. The planning is plain data in, plan
//! out, so it is tested on every OS.

use std::path::Path;
use std::process::{Command, Stdio};

#[derive(Debug, PartialEq, Eq)]
pub enum Plan {
    /// Hand this to the desktop's default handler.
    Open(String),
    /// Run this program.
    Run { program: String, args: Vec<String> },
}

/// `~` and `~/x` mean the home folder, as in a shell. Anything else is returned unchanged.
pub fn expand_home(text: &str, home: Option<&Path>) -> String {
    let Some(home) = home else { return text.to_string() };
    let home = home.to_string_lossy();
    if text == "~" {
        return home.into_owned();
    }
    // Joined with "/" by hand: this is only used where paths use it, and tests run anywhere.
    match text.strip_prefix("~/") {
        Some(rest) => format!("{}/{}", home.trim_end_matches('/'), rest),
        None => text.to_string(),
    }
}

/// Split a command line on spaces, keeping "double" or 'single' quoted parts together. No
/// escapes and no shell: this is only meant for `firefox --private-window`.
pub fn split_command(line: &str) -> Vec<String> {
    let mut parts = Vec::new();
    let mut cur = String::new();
    let mut in_part = false;
    let mut quote: Option<char> = None;
    for c in line.chars() {
        match (quote, c) {
            (Some(q), c) if c == q => quote = None,
            (Some(_), c) => cur.push(c),
            (None, '"' | '\'') => {
                quote = Some(c);
                in_part = true;
            }
            (None, c) if c.is_whitespace() => {
                if in_part {
                    parts.push(std::mem::take(&mut cur));
                    in_part = false;
                }
            }
            (None, c) => {
                cur.push(c);
                in_part = true;
            }
        }
    }
    if in_part {
        parts.push(cur);
    }
    parts
}

fn is_link(text: &str) -> bool {
    text.contains("://") || text.starts_with("mailto:") || text.starts_with("tel:")
}

/// Decide how to start `target` on Linux. `exists` says whether a path is there, `executable`
/// whether it is a program file (opening one of those would show it in an editor, not run it).
pub fn plan(target: &str, home: Option<&Path>, exists: impl Fn(&str) -> bool, executable: impl Fn(&str) -> bool) -> Plan {
    let t = expand_home(target.trim(), home);
    if is_link(&t) {
        return Plan::Open(t);
    }
    if executable(&t) {
        return Plan::Run { program: t, args: vec![] };
    }
    if exists(&t) {
        return Plan::Open(t);
    }
    let mut words = split_command(&t).into_iter();
    match words.next() {
        Some(program) => Plan::Run { program: expand_home(&program, home), args: words.map(|a| expand_home(&a, home)).collect() },
        None => Plan::Open(t),
    }
}

#[cfg(unix)]
fn is_executable(path: &str) -> bool {
    use std::os::unix::fs::PermissionsExt;
    std::fs::metadata(path).is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
}

#[cfg(not(unix))]
fn is_executable(_path: &str) -> bool {
    false
}

/// Start `target` and return at once. The child is left running on its own.
pub fn start(target: &str) -> Result<(), String> {
    if cfg!(windows) {
        return open::that_detached(target).map_err(|e| e.to_string());
    }
    let home = std::env::var_os("HOME").map(std::path::PathBuf::from);
    match plan(target, home.as_deref(), |p| Path::new(p).exists(), is_executable) {
        Plan::Open(t) => open::that_detached(t).map_err(|e| e.to_string()),
        Plan::Run { program, args } => {
            let mut child = Command::new(&program)
                .args(&args)
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()
                .map_err(|e| format!("could not start {program}: {e}"))?;
            // Reap it when it ends, so it does not linger as a zombie while Wheelie runs.
            std::thread::spawn(move || {
                let _ = child.wait();
            });
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const HOME: &str = "/home/ada";
    fn home() -> Option<&'static Path> {
        Some(Path::new(HOME))
    }
    fn none(_: &str) -> bool {
        false
    }
    fn only(path: &'static str) -> impl Fn(&str) -> bool {
        move |p| p == path
    }

    #[test]
    fn home_shorthand() {
        assert_eq!(expand_home("~", home()), "/home/ada");
        assert_eq!(expand_home("~/Documents", home()), "/home/ada/Documents");
        assert_eq!(expand_home("~ada/x", home()), "~ada/x", "other users' homes are left alone");
        assert_eq!(expand_home("a~b", home()), "a~b");
        assert_eq!(expand_home("~/x", None), "~/x", "no home known");
    }

    #[test]
    fn commands_split_on_spaces_and_quotes() {
        assert_eq!(split_command("firefox --private-window"), ["firefox", "--private-window"]);
        assert_eq!(split_command("  a   b  "), ["a", "b"]);
        assert_eq!(split_command(r#""/opt/My App/run" --x 'two words'"#), ["/opt/My App/run", "--x", "two words"]);
        assert_eq!(split_command(r#"a "" b"#), ["a", "", "b"], "an empty quoted argument is kept");
        assert!(split_command("   ").is_empty());
    }

    #[test]
    fn links_and_existing_paths_are_opened() {
        assert_eq!(plan("https://example.com/a b", home(), none, none), Plan::Open("https://example.com/a b".into()));
        assert_eq!(plan("mailto:me@example.com", home(), none, none), Plan::Open("mailto:me@example.com".into()));
        assert_eq!(plan("/home/ada/My Docs", home(), only("/home/ada/My Docs"), none), Plan::Open("/home/ada/My Docs".into()));
        assert_eq!(plan("~", home(), only("/home/ada"), none), Plan::Open("/home/ada".into()));
        assert_eq!(plan("~/Pictures", home(), only("/home/ada/Pictures"), none), Plan::Open("/home/ada/Pictures".into()));
    }

    #[test]
    fn anything_else_is_a_command() {
        assert_eq!(plan("firefox", home(), none, none), Plan::Run { program: "firefox".into(), args: vec![] });
        assert_eq!(
            plan("code ~/project --new-window", home(), none, none),
            Plan::Run { program: "code".into(), args: vec!["/home/ada/project".into(), "--new-window".into()] }
        );
        assert_eq!(plan("\"/opt/My App/run\" -v", home(), none, none), Plan::Run { program: "/opt/My App/run".into(), args: vec!["-v".into()] });
    }

    #[test]
    fn a_program_file_is_run_not_opened() {
        let exe = only("/usr/bin/firefox");
        assert_eq!(plan("/usr/bin/firefox", home(), &exe, &exe), Plan::Run { program: "/usr/bin/firefox".into(), args: vec![] });
        assert_eq!(plan("/usr/bin/firefox", home(), &exe, none), Plan::Open("/usr/bin/firefox".into()), "present but not a program");
    }

    #[test]
    fn a_path_with_spaces_that_exists_is_not_split() {
        assert_eq!(plan("/srv/my app/run.sh", home(), only("/srv/my app/run.sh"), none), Plan::Open("/srv/my app/run.sh".into()));
    }
}
