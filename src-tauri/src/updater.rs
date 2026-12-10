//! Updates from GitHub Releases.
//!
//! Each release carries a `latest.json` (written by the release workflow) that points at its
//! installer and the installer's signature. GitHub's "latest release" link skips pre-releases,
//! and Wheelie's releases are betas, so instead of a fixed URL Wheelie asks GitHub's public
//! releases list for the newest version and hands that release's `latest.json` to Tauri's
//! updater. The updater checks the signature against the public key in `tauri.conf.json`
//! before it installs anything, so only builds signed by the release workflow get through.
//!
//! No token is involved: the repository is public, so reading releases needs none.
//!
//! When it runs: a check shortly after Wheelie starts installs straight away (passive
//! installer, then Wheelie restarts itself). Later checks, every few hours, only download;
//! the update installs at the next start, or when "Install now" is clicked in the app, so
//! the wheel is never interrupted while it is in use. All of it can be switched off.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Emitter};
use tauri_plugin_updater::{Update, UpdaterExt};

const RELEASES_API: &str = "https://api.github.com/repos/Shazaanashraff/wheelie/releases?per_page=20";
const FIRST_CHECK: Duration = Duration::from_secs(15);
const EVERY: Duration = Duration::from_secs(6 * 60 * 60);

/// "Install updates automatically" in General. The app sends the saved value on start.
static AUTO: AtomicBool = AtomicBool::new(true);
/// A check is running.
static BUSY: AtomicBool = AtomicBool::new(false);

#[derive(Serialize, Clone, Debug, Default)]
pub struct Status {
    /// idle, checking, none, ready, installing or error.
    pub state: &'static str,
    /// The version found, for ready and installing.
    pub version: Option<String>,
    pub error: Option<String>,
}

struct Shared {
    status: Status,
    /// Downloaded and verified, waiting to be installed.
    pending: Option<(Update, Vec<u8>)>,
}

static SHARED: Mutex<Shared> = Mutex::new(Shared { status: Status { state: "idle", version: None, error: None }, pending: None });

fn shared() -> std::sync::MutexGuard<'static, Shared> {
    SHARED.lock().unwrap_or_else(|e| e.into_inner())
}

fn set_status(app: &AppHandle, status: Status) {
    shared().status = status.clone();
    let _ = app.emit("update:status", status);
}

fn status(state: &'static str, version: Option<String>, error: Option<String>) -> Status {
    Status { state, version, error }
}

/// From GitHub's releases list (JSON), the `latest.json` URL of the newest release that is
/// newer than `current`. Drafts never count; pre-releases only count while the running
/// version is itself a pre-release, so people on a stable version stay on stable ones.
pub fn pick_release(releases_json: &str, current: &str) -> Option<String> {
    let current = semver::Version::parse(current).ok()?;
    let list: serde_json::Value = serde_json::from_str(releases_json).ok()?;
    let mut best: Option<(semver::Version, String)> = None;
    for r in list.as_array()? {
        if r["draft"].as_bool().unwrap_or(true) {
            continue;
        }
        if r["prerelease"].as_bool().unwrap_or(false) && current.pre.is_empty() {
            continue;
        }
        let Some(v) = r["tag_name"].as_str().and_then(|t| semver::Version::parse(t.trim_start_matches('v')).ok()) else { continue };
        if v <= current || best.as_ref().is_some_and(|(b, _)| v <= *b) {
            continue;
        }
        let asset = r["assets"].as_array().and_then(|a| a.iter().find(|x| x["name"] == "latest.json"));
        if let Some(url) = asset.and_then(|x| x["browser_download_url"].as_str()) {
            best = Some((v, url.to_string()));
        }
    }
    best.map(|(_, url)| url)
}

async fn latest_json_url(current: &str) -> Result<Option<String>, String> {
    let client = reqwest::Client::builder()
        .user_agent(format!("Wheelie/{current}"))
        .timeout(Duration::from_secs(20))
        .build()
        .map_err(|e| e.to_string())?;
    let body = client
        .get(RELEASES_API)
        .header("Accept", "application/vnd.github+json")
        .send()
        .await
        .and_then(|r| r.error_for_status())
        .map_err(|e| e.to_string())?
        .text()
        .await
        .map_err(|e| e.to_string())?;
    Ok(pick_release(&body, current))
}

/// Look for a newer release and download it. Returns the update with its verified bytes.
async fn fetch(app: &AppHandle) -> Result<Option<(Update, Vec<u8>)>, String> {
    let current = app.package_info().version.to_string();
    let Some(url) = latest_json_url(&current).await? else { return Ok(None) };
    let url = url.parse::<tauri::Url>().map_err(|e| e.to_string())?;
    let updater = app
        .updater_builder()
        .endpoints(vec![url])
        .map_err(|e| e.to_string())?
        .timeout(Duration::from_secs(120))
        .build()
        .map_err(|e| e.to_string())?;
    let Some(update) = updater.check().await.map_err(|e| e.to_string())? else { return Ok(None) };
    let bytes = update.download(|_, _| {}, || {}).await.map_err(|e| e.to_string())?;
    Ok(Some((update, bytes)))
}

/// Run the installer. On Windows this starts it and exits Wheelie; the installer restarts it.
/// On Linux the AppImage is replaced in place, and Wheelie starts the new one itself.
fn install(app: &AppHandle, update: Update, bytes: Vec<u8>) -> Result<(), String> {
    set_status(app, status("installing", Some(update.version.clone()), None));
    let result = update.install(bytes).map_err(|e| e.to_string());
    #[cfg(not(windows))]
    if result.is_ok() {
        app.restart();
    }
    result
}

/// Only an AppImage can replace itself. A .deb or .rpm is updated by downloading the newer package.
fn can_self_update() -> bool {
    cfg!(not(target_os = "linux")) || std::env::var_os("APPIMAGE").is_some()
}

const PACKAGE_NOTE: &str = "This copy was installed from a .deb or .rpm package, which cannot update itself. Download the newer package from the releases page.";

/// One check. With `install_now`, an update found is installed straight away.
async fn check(app: &AppHandle, install_now: bool) -> Status {
    if !can_self_update() {
        let next = status("error", None, Some(PACKAGE_NOTE.into()));
        set_status(app, next.clone());
        return next;
    }
    if BUSY.swap(true, Ordering::SeqCst) {
        return update_status();
    }
    set_status(app, status("checking", None, None));
    let result = fetch(app).await;
    BUSY.store(false, Ordering::SeqCst);
    let next = match result {
        Ok(None) => status("none", None, None),
        Err(e) => status("error", None, Some(e)),
        Ok(Some((update, bytes))) => {
            let version = update.version.clone();
            if install_now {
                match install(app, update, bytes) {
                    Ok(()) => status("installing", Some(version), None),
                    Err(e) => status("error", Some(version), Some(e)),
                }
            } else {
                shared().pending = Some((update, bytes));
                status("ready", Some(version), None)
            }
        }
    };
    set_status(app, next.clone());
    next
}

/// Check shortly after start (installing anything found), then every few hours (download only).
pub fn spawn(app: AppHandle) {
    if !can_self_update() {
        return;
    }
    std::thread::Builder::new()
        .name("wheelie-updater".into())
        .spawn(move || {
            std::thread::sleep(FIRST_CHECK);
            let mut first = true;
            loop {
                let waiting = shared().pending.is_some();
                if AUTO.load(Ordering::SeqCst) && !waiting {
                    tauri::async_runtime::block_on(check(&app, first));
                }
                first = false;
                std::thread::sleep(EVERY);
            }
        })
        .expect("spawn updater thread");
}

#[tauri::command]
pub fn set_auto_update(on: bool) {
    AUTO.store(on, Ordering::SeqCst);
}

#[tauri::command]
pub fn update_status() -> Status {
    shared().status.clone()
}

/// "Check now" in the app: looks and downloads, but leaves installing to "Install now".
#[tauri::command]
pub async fn update_check(app: AppHandle) -> Status {
    check(&app, false).await
}

/// "Install now" in the app, for an update that has been downloaded.
#[tauri::command]
pub fn update_install(app: AppHandle) -> Status {
    let pending = shared().pending.take(); // the lock is released here, before anything else locks it
    let Some((update, bytes)) = pending else { return update_status() };
    let version = update.version.clone();
    let next = match install(&app, update, bytes) {
        Ok(()) => status("installing", Some(version), None),
        Err(e) => status("error", Some(version), Some(e)),
    };
    set_status(&app, next.clone());
    next
}

#[cfg(test)]
mod tests {
    use super::*;

    fn release(tag: &str, pre: bool, draft: bool, with_json: bool) -> String {
        let assets = if with_json {
            format!(r#"[{{"name":"latest.json","browser_download_url":"https://example.com/{tag}/latest.json"}}]"#)
        } else {
            "[]".into()
        };
        format!(r#"{{"tag_name":"{tag}","prerelease":{pre},"draft":{draft},"assets":{assets}}}"#)
    }

    fn list(items: &[String]) -> String {
        format!("[{}]", items.join(","))
    }

    #[test]
    fn newest_newer_release_wins() {
        let l = list(&[release("v0.1.0-beta.3", true, false, true), release("v0.1.0-beta.4", true, false, true), release("v0.1.0-beta.2", true, false, true)]);
        assert_eq!(pick_release(&l, "0.1.0-beta.2").as_deref(), Some("https://example.com/v0.1.0-beta.4/latest.json"));
    }

    #[test]
    fn nothing_when_up_to_date() {
        let l = list(&[release("v0.1.0-beta.2", true, false, true), release("v0.1.0-beta.1", true, false, true)]);
        assert_eq!(pick_release(&l, "0.1.0-beta.2"), None);
    }

    #[test]
    fn releases_without_latest_json_are_skipped() {
        // Releases made before the updater existed have no latest.json.
        let l = list(&[release("v0.1.0-beta.3", true, false, false)]);
        assert_eq!(pick_release(&l, "0.1.0-beta.2"), None);
    }

    #[test]
    fn drafts_never_count() {
        let l = list(&[release("v0.2.0", false, true, true)]);
        assert_eq!(pick_release(&l, "0.1.0"), None);
    }

    #[test]
    fn stable_installs_skip_prereleases_but_betas_get_stable() {
        let l = list(&[release("v0.2.0-beta.1", true, false, true), release("v0.1.1", false, false, true)]);
        assert_eq!(pick_release(&l, "0.1.0").as_deref(), Some("https://example.com/v0.1.1/latest.json"));
        let l = list(&[release("v0.1.0", false, false, true)]);
        assert_eq!(pick_release(&l, "0.1.0-beta.2").as_deref(), Some("https://example.com/v0.1.0/latest.json"), "a beta moves on to the stable release");
    }

    #[test]
    fn bad_input_is_ignored() {
        assert_eq!(pick_release("not json", "0.1.0"), None);
        assert_eq!(pick_release("[]", "not a version"), None);
        assert_eq!(pick_release(r#"[{"tag_name":"latest","draft":false,"assets":[]}]"#, "0.1.0"), None);
    }
}
