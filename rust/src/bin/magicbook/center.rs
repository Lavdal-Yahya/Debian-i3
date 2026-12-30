//! Keyboard-driven, on-demand desktop controls. Labels are never shell commands.
use crate::{menu, theme};
use anyhow::{ensure, Context, Result};
use std::{env, os::unix::process::CommandExt, path::Path, process::Command};

type Page = &'static [(&'static str, Action)];
#[derive(Clone, Copy)]
enum Action {
    Submenu(Page),
    Cli(&'static [&'static str]),
    Launch(&'static str, &'static [&'static str]),
    Themes,
    Restore,
    Layout,
    Brightness,
    Volume,
}
use Action::*;

const ROOT: Page = &[
    (
        "Appearance",
        Submenu(&[
            ("Choose theme", Themes),
            ("Current theme", Cli(&["theme", "status"])),
            ("Restore original colors", Restore),
        ]),
    ),
    (
        "System",
        Submenu(&[
            ("System information and memory", Cli(&["status", "system"])),
            ("Storage and swap", Cli(&["status", "storage"])),
            ("Battery and power", Cli(&["status", "power"])),
            ("Desktop processes", Cli(&["status", "desktop"])),
            ("System and user services", Cli(&["status", "services"])),
            (
                "Caffeinate  /  Toggle keep awake",
                Cli(&["awake", "toggle"]),
            ),
        ]),
    ),
    (
        "Display",
        Submenu(&[
            (
                "Connected monitors and timeout",
                Cli(&["status", "display"]),
            ),
            ("Apply display layout", Layout),
            ("Set brightness", Brightness),
        ]),
    ),
    (
        "Audio",
        Submenu(&[
            ("Audio status", Cli(&["status", "audio"])),
            ("Set volume", Volume),
            ("Mute speakers", Cli(&["audio", "mute"])),
            ("Unmute speakers", Cli(&["audio", "unmute"])),
        ]),
    ),
    (
        "Capture",
        Submenu(&[
            ("Copy area screenshot", Launch("screenshot-copy", &["area"])),
            ("Copy full screenshot", Launch("screenshot-copy", &["full"])),
            ("Pick color to clipboard", Launch("color-picker-copy", &[])),
        ]),
    ),
    ("Network information", Cli(&["status", "network"])),
    (
        "Diagnostics",
        Submenu(&[
            ("System health", Cli(&["doctor"])),
            ("Configuration integrity", Cli(&["drift"])),
            ("Installation checks", Cli(&["check"])),
        ]),
    ),
    (
        "Applications",
        Submenu(&[
            (
                "MagicBook Files  /  Experimental",
                Launch("desktop-launch", &["files"]),
            ),
            ("Visual Studio Code", Launch("desktop-launch", &["code"])),
        ]),
    ),
    ("Keyboard shortcuts", Launch("keybindings", &[])),
    ("Power menu", Launch("power-menu", &[])),
];

// Reuse CLI validation, helper integrity checks, timeouts and human-readable
// reports. A diagnostic with a failing exit status still has useful output.
fn output(args: &[&str]) -> Result<(bool, String)> {
    let result = Command::new("/usr/bin/timeout")
        .args(["-k", "2", "45"])
        .arg(env::current_exe()?)
        .args(args)
        .output()?;
    ensure!(
        !matches!(result.status.code(), Some(124 | 137)),
        "Request timed out. Check the current state before retrying."
    );
    let text = format!(
        "{}\n{}",
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&result.stderr)
    );
    Ok((result.status.success(), text))
}

fn report(home: &Path, title: &str, args: &[&str]) -> Result<()> {
    let (ok, text) = output(args)?;
    let title = if ok {
        title.to_owned()
    } else {
        format!("{title}  /  Check failed")
    };
    menu::message(home, &title, &text)
}

fn execute(home: &Path, title: &str, action: Action) -> Result<()> {
    match action {
        Submenu(page) => browse(home, title, page, "Back"),
        Cli(args) => report(home, title, args),
        Launch(name, args) => {
            let path = crate::system::helper(home, name).with_context(|| {
                format!("{name} missing, redirected or changed. Run magicbook drift")
            })?;
            Err(Command::new(path).args(args).exec()).context("Unable to launch desktop helper")
        }
        Themes => theme::command(home, &["pick"]),
        Restore => {
            if menu::choose(
                home,
                "Restore original colors?",
                &["Cancel", "Restore"],
                &[],
            )? == Some("Restore")
            {
                report(home, title, &["theme", "restore", "palette"])?;
            }
            Ok(())
        }
        Layout => {
            let (ok, preview) = output(&["display", "apply", "--dry-run"])?;
            if !ok {
                return menu::message(home, "Display preview failed", &preview);
            }
            let mut rows = vec!["Cancel", "Apply layout"];
            rows.extend(preview.lines().filter(|line| !line.is_empty()));
            if menu::choose(home, "Display preview", &rows, &[])? == Some("Apply layout") {
                report(home, title, &["display", "apply"])?;
            }
            Ok(())
        }
        Brightness | Volume => {
            let (cmd, prompt, min) = if matches!(action, Brightness) {
                ("brightness", "Brightness  /  Enter 1-100", 1)
            } else {
                ("audio", "Volume  /  Enter 0-100", 0)
            };
            if let Some(value) = menu::percentage(home, prompt, min)? {
                report(home, title, &[cmd, "set", &value.to_string()])?;
            }
            Ok(())
        }
    }
}

fn available(home: &Path, action: Action) -> bool {
    match action {
        Submenu(page) => page.iter().any(|(_, item)| available(home, *item)),
        Launch("desktop-launch", ["files"]) => {
            let path = crate::files_path(home);
            !path.is_symlink() && crate::executable(&path)
        }
        Launch("desktop-launch", ["code"]) => crate::executable(Path::new("/usr/bin/code")),
        Brightness => {
            crate::system::host::panel(Path::new("/sys/class/backlight")).is_some()
                && crate::executable(Path::new("/usr/bin/brightnessctl"))
        }
        _ => true,
    }
}

fn browse(home: &Path, title: &str, page: Page, exit: &str) -> Result<()> {
    let mut labels: Vec<_> = page
        .iter()
        .filter(|(_, action)| available(home, *action))
        .map(|(label, _)| *label)
        .collect();
    labels.push(exit);
    while let Some(choice) = menu::choose(home, title, &labels, &[])? {
        let Some((label, action)) = page.iter().find(|(label, _)| *label == choice) else {
            break;
        };
        if let Err(err) = execute(home, label, *action) {
            menu::message(home, "Control Center  /  Error", &format!("{err:#}"))?;
        }
    }
    Ok(())
}

pub fn open(home: &Path) -> Result<()> {
    ensure!(
        !rustix::process::getuid().is_root() && home.canonicalize()? == home,
        "use a normal desktop account with a canonical HOME"
    );
    browse(home, "MagicBook Control Center", ROOT, "Close")
}
