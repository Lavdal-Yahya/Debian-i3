//! Small explicit operations with the same scope as the existing i3 bindings.
use super::{drift, host};
use anyhow::{ensure, Context, Result};
use std::{
    path::Path,
    process::{Command, ExitCode},
};

#[derive(Debug, PartialEq)]
enum Operation<'a> {
    Awake(&'a str),
    Display,
    Brightness(u8),
    Volume(u8),
    Mute(bool),
}
pub(crate) fn percent(s: &str, min: u8) -> Option<u8> {
    if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok().filter(|n| (min..=100).contains(n))
}
fn parse<'a>(args: &[&'a str]) -> Option<Operation<'a>> {
    match args {
        ["awake", v @ ("on" | "off" | "toggle")] => Some(Operation::Awake(v)),
        ["display", "apply"] => Some(Operation::Display),
        ["brightness", "set", s] => Some(Operation::Brightness(percent(s, 1)?)),
        ["audio", "set", s] => Some(Operation::Volume(percent(s, 0)?)),
        ["audio", value @ ("mute" | "unmute")] => Some(Operation::Mute(*value == "mute")),
        _ => None,
    }
}

fn perform(home: &Path, op: Operation, dry: bool) -> Result<()> {
    ensure!(
        !rustix::process::getuid().is_root(),
        "run these controls as the desktop user"
    );
    let helper = |name: &str| {
        drift::helper(home, name).with_context(|| {
            format!("{name} missing, redirected or changed. Inspect magicbook drift")
        })
    };
    let preview_display = dry && matches!(op, Operation::Display);
    let (program, args, description) = match op {
        Operation::Awake(v) => (
            helper("awake-toggle")?,
            vec![v.into()],
            format!("keep-awake {v} for this X session"),
        ),
        Operation::Display => (
            helper("monitor-setup")?,
            if dry {
                vec!["--dry-run".into()]
            } else {
                vec![]
            },
            "run monitor-setup using current connector detection and profile overrides".into(),
        ),
        Operation::Brightness(n) => {
            let Some(device) = host::panel(Path::new("/sys/class/backlight")) else {
                if dry {
                    println!("No unambiguous panel backlight available. No changes.");
                    return Ok(());
                }
                anyhow::bail!(
                    "No unambiguous panel backlight available. Check magicbook status power"
                );
            };
            (
                "/usr/bin/brightnessctl".into(),
                vec![
                    "-c".into(),
                    "backlight".into(),
                    "-d".into(),
                    device.clone(),
                    format!(
                        "--min-value={}",
                        host::number(
                            Path::new("/sys/class/backlight")
                                .join(&device)
                                .join("max_brightness")
                        )
                        .context("panel disconnected")?
                        .div_ceil(100)
                    ),
                    "set".into(),
                    format!("{n}%"),
                ],
                format!("set {device} to {n}%"),
            )
        }
        Operation::Volume(n) => (
            "/usr/bin/pactl".into(),
            vec![
                "set-sink-volume".into(),
                "@DEFAULT_SINK@".into(),
                format!("{n}%"),
            ],
            format!("set default output volume to {n}%"),
        ),
        Operation::Mute(mute) => (
            "/usr/bin/pactl".into(),
            vec![
                "set-sink-mute".into(),
                "@DEFAULT_SINK@".into(),
                u8::from(mute).to_string(),
            ],
            format!("{} default output", if mute { "mute" } else { "unmute" }),
        ),
    };
    ensure!(crate::executable(&program), "control executable is missing");
    if preview_display && std::env::var_os("DISPLAY").is_none_or(|s| s.is_empty()) {
        println!("No X display available to preview the layout. No changes.");
        return Ok(());
    }
    if dry && !preview_display {
        println!("Would {description}. No changes.");
        return Ok(());
    }
    let result = Command::new("/usr/bin/timeout")
        .args(["-k", "2", "35"])
        .arg(program)
        .args(args)
        .env("PATH", "/usr/bin:/bin")
        .env_remove("BASH_ENV")
        .env_remove("ENV")
        .status()?;
    ensure!(
        !matches!(result.code(), Some(124 | 137)),
        "Control timed out. Check the current state before retrying"
    );
    ensure!(
        result.success(),
        "control failed ({result}). Check the current state with magicbook status"
    );
    if !dry {
        println!("Completed request to {description}.");
    }
    Ok(())
}

pub fn dispatch(home: &Path, args: &[&str]) -> ExitCode {
    let (params, dry) = match args {
        [params @ .., "--dry-run"] => (params, true),
        _ => (args, false),
    };
    let Some(op) = parse(params) else {
        eprintln!("{}", crate::USAGE);
        return ExitCode::from(2);
    };
    match perform(home, op, dry) {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("{err:#}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn values_are_bounded() {
        assert_eq!(parse(&["audio", "set", "0"]), Some(Operation::Volume(0)));
        assert_eq!(
            parse(&["brightness", "set", "100"]),
            Some(Operation::Brightness(100))
        );
        for s in ["0", "101", "-1", "+10", "1%", "1; reboot", "9999"] {
            assert!(parse(&["brightness", "set", s]).is_none());
        }
        assert!(parse(&["audio", "mute", "now"]).is_none());
        assert!(parse(&["display", "off"]).is_none());
    }
}
