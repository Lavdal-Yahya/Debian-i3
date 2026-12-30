//! Desktop diagnostics and explicit profile actions.
mod center;
mod menu;
mod system;
mod theme;
use std::{env, fs, os::unix::fs::PermissionsExt, path::Path, process::ExitCode};

const MANIFEST: &str = include_str!("../../../../lib/desktop-files");

fn executable(p: &Path) -> bool {
    p.metadata()
        .is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
}

fn references(line: &str) -> impl Iterator<Item = &str> {
    line.split(".local/bin/")
        .skip(1)
        .map(|part| {
            part.split(|c: char| !(c.is_ascii_alphanumeric() || "_-.".contains(c)))
                .next()
                .unwrap_or("")
        })
        .filter(|name| !name.is_empty())
}

fn xdg_eligible(entry: &str) -> bool {
    let mut in_main = false;
    let mut has_exec = false;
    for line in entry.lines().map(str::trim) {
        if line.starts_with('[') {
            in_main = line == "[Desktop Entry]";
        }
        if !in_main {
            continue;
        }
        if line == "Hidden=true"
            || line
                .strip_prefix("OnlyShowIn=")
                .is_some_and(|v| !v.split(';').any(|x| x == "i3"))
            || line
                .strip_prefix("NotShowIn=")
                .is_some_and(|v| v.split(';').any(|x| x == "i3"))
        {
            return false;
        }
        has_exec |= line.starts_with("Exec=");
    }
    has_exec
}

fn files_path(home: &Path) -> std::path::PathBuf {
    let local = home.join(".local/bin/magicbook-files");
    if local.exists() || local.is_symlink() {
        local
    } else {
        "/usr/bin/magicbook-files".into()
    }
}

fn check(home: &Path, report: &mut system::Report) {
    for file in MANIFEST.lines() {
        let (kind, name) = file.split_once('/').expect("invalid built-in manifest");
        let script = kind == "scripts";
        let dir = if script { ".local/bin" } else { ".config" };
        let p = home.join(dir).join(name);
        if !p.is_file() || p.is_symlink() || (script && !executable(&p)) {
            report.note(
                "required",
                "fail",
                format!("missing or unusable ~/{dir}/{name}"),
            );
        }
    }
    let path = env::var_os("PATH").unwrap_or_default();
    for app in [
        "i3",
        "i3status",
        "picom",
        "xrandr",
        "xset",
        "flock",
        "pkill",
        "timeout",
        "i3-msg",
        "systemctl",
        "scrot",
        "grabc",
        "xclip",
        "xss-lock",
        "i3lock",
        "pactl",
        "nm-applet",
        "dex",
        "brightnessctl",
        "xfce4-terminal",
        "thunar",
        "firefox-esr",
    ] {
        if !env::split_paths(&path).any(|dir| executable(&dir.join(app))) {
            report.note("required", "fail", format!("missing command {app}"));
        }
    }
    for tool in ["dmenu", "dmenu_path", "dmenu_run"] {
        if !executable(&Path::new("/usr/bin").join(tool)) {
            report.note("required", "fail", format!("missing system {tool}"));
        }
    }
    let config = fs::read_to_string(home.join(".config/i3/config")).unwrap_or_default();
    let lines: Vec<_> = config
        .lines()
        .map(str::trim)
        .filter(|s| !s.starts_with('#'))
        .collect();
    for line in &lines {
        for name in references(line) {
            if !executable(&home.join(".local/bin").join(name)) {
                report.note("required", "fail", format!("unresolved i3 helper {name}"));
            }
        }
    }
    if lines
        .iter()
        .any(|line| line.contains(".local/bin/desktop-launch "))
    {
        for (binding, name, app) in [
            ("code", "VS Code", Path::new("/usr/bin/code").to_owned()),
            ("files", "MagicBook Files", files_path(home)),
            (
                "center",
                "Control Center and themes",
                home.join(".local/bin/magicbook"),
            ),
        ] {
            if !lines
                .iter()
                .any(|s| s.ends_with(&format!("desktop-launch {binding}")))
            {
                continue;
            }
            let redirected = app.starts_with(home)
                && app.is_symlink()
                && !(app.ends_with("magicbook")
                    && app
                        .canonicalize()
                        .is_ok_and(|p| p == Path::new("/usr/bin/magicbook")));
            if !executable(&app) || redirected {
                report.note("optional", "warn", format!("{name} shortcut unavailable"));
            }
        }
    }
    if !lines
        .iter()
        .any(|s| s.starts_with("status_command ") && s.contains(".local/bin/battery-filter"))
    {
        report.note(
            "optional",
            "warn",
            "i3 configuration does not select battery-filter",
        );
    }
    let native = home.join(".local/libexec/magicbook/i3-battery-icons");
    report.note(
        "battery-filter",
        "info",
        format!(
            "battery-filter would select {}",
            if executable(&native)
                && native
                    .canonicalize()
                    .is_ok_and(|p| p == native
                        || p == Path::new("/usr/libexec/magicbook/i3-battery-icons"))
            {
                "Rust"
            } else if executable(&home.join(".local/bin/i3-battery-icons"))
                && !home.join(".local/bin/i3-battery-icons").is_symlink()
            {
                "Python fallback"
            } else {
                "unmodified i3status output"
            }
        ),
    );
    if lines
        .iter()
        .any(|s| s.starts_with("exec ") && s.contains("dex --autostart"))
    {
        for app in ["picom", "nm-applet"] {
            let file = format!("autostart/{app}.desktop");
            let local = home.join(".config").join(&file);
            let p = if local.exists() {
                local
            } else {
                Path::new("/etc/xdg").join(file)
            };
            let direct = lines
                .iter()
                .any(|s| s.starts_with("exec ") && s.split_whitespace().any(|v| v == app));
            let xdg = fs::read_to_string(p).is_ok_and(|entry| xdg_eligible(&entry));
            if !direct && !xdg {
                report.note(
                    "optional",
                    "warn",
                    format!("{app} has no detected i3 or XDG launch path"),
                );
            } else if direct && xdg {
                report.note(
                    "optional",
                    "warn",
                    format!("{app} has possible i3 and XDG launch paths"),
                );
            }
        }
    }
    for cmd in ["/usr/bin/xfconf-query", "/usr/bin/i3-msg"] {
        if !executable(Path::new(cmd)) {
            report.note(
                "optional",
                "warn",
                format!("palette integration requires {cmd}"),
            );
        }
    }
}

const USAGE: &str = "magicbook center
magicbook status [system|storage|power|desktop|display|services|network|audio] [--json]
magicbook check|drift|doctor [--json]
magicbook awake on|off|toggle [--dry-run]
magicbook brightness set 1..100 [--dry-run]
magicbook audio set 0..100 [--dry-run]
magicbook audio mute|unmute [--dry-run]
magicbook display apply [--dry-run]
magicbook theme list|status|pick
magicbook theme export NAME
magicbook theme preview NAME|restore
magicbook theme apply NAME
magicbook theme restore [palette]";

fn main() -> ExitCode {
    let args: Vec<_> = env::args().skip(1).collect();
    let args: Vec<_> = args.iter().map(String::as_str).collect();
    if matches!(&args[..], ["--help"] | ["-h"] | [_, "--help" | "-h"]) {
        println!("{USAGE}");
        return ExitCode::SUCCESS;
    }
    let Some(home) = env::var_os("HOME").filter(|h| Path::new(h).is_absolute()) else {
        eprintln!("HOME must be absolute");
        return ExitCode::from(2);
    };
    let root = Path::new(&home);
    if let Some(code) = system::dispatch(root, &args) {
        return code;
    }
    let result = match &args[..] {
        ["center"] => center::open(root),
        ["theme", rest @ ..] => theme::command(root, rest),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("{err:#}");
            if args == ["theme", "pick"] && !rustix::process::getuid().is_root() {
                let _ = menu::message(root, "Theme error", &format!("{err:#}"));
            }
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn literal_helpers() {
        let names: Vec<_> =
            references("exec ~/.local/bin/awake-toggle | \"$HOME/.local/bin/battery-filter\"")
                .collect();
        assert_eq!(names, ["awake-toggle", "battery-filter"]);
    }
    #[test]
    fn xdg_visibility() {
        let app = "[Desktop Entry]\nExec=picom\n";
        assert!(xdg_eligible(app));
        for line in ["Hidden=true", "OnlyShowIn=GNOME;", "NotShowIn=KDE;i3;"] {
            assert!(!xdg_eligible(&format!("{app}{line}")));
        }
        assert!(xdg_eligible(&format!(
            "{app}NoDisplay=true\nNotShowIn=GNOME;"
        )));
    }
}
