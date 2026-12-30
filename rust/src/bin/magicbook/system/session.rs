use super::{json, Report};
use std::{
    collections::BTreeMap,
    fs,
    os::unix::fs::MetadataExt,
    path::Path,
    process::{Command, Stdio},
};

// No shell expansion, pager or interactive prompts. A broken bus should not
// prevent reporting the remaining independent subsystems.
pub(super) fn query(cmd: &str, args: &[&str]) -> Option<String> {
    let out = Command::new("/usr/bin/timeout")
        .args(["-k", "1", "3", cmd])
        .args(args)
        .env("LC_ALL", "C")
        .env("SYSTEMD_COLORS", "0")
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8(out.stdout).ok()?.trim().into())
}

pub(super) fn counts(home: &Path) -> BTreeMap<String, usize> {
    let uid = rustix::process::getuid().as_raw();
    let mut result = BTreeMap::new();
    for p in fs::read_dir("/proc").into_iter().flatten().flatten() {
        if p.file_name().to_string_lossy().parse::<u32>().is_err()
            || !p.metadata().is_ok_and(|m| m.uid() == uid)
        {
            continue;
        }
        // Debian may launch i3 as x-session-manager. The process comm field
        // also truncates long names, including i3-battery-icons.
        let Ok(exe) = fs::read_link(p.path().join("exe")) else {
            continue;
        };
        let name = if exe == home.join(".local/libexec/magicbook/i3-battery-icons")
            || exe == Path::new("/usr/libexec/magicbook/i3-battery-icons")
        {
            "i3-battery-icons"
        } else if exe == Path::new("/usr/bin/pipewire")
            && fs::read_to_string(p.path().join("comm")).is_ok_and(|s| s.trim() == "pipewire-pulse")
        {
            "pipewire-pulse"
        } else if exe.parent() == Some(Path::new("/usr/bin")) {
            exe.file_name().and_then(|s| s.to_str()).unwrap_or("")
        } else {
            continue;
        };
        *result.entry(name.to_owned()).or_default() += 1;
    }
    result
}

pub fn desktop(home: &Path, c: &BTreeMap<String, usize>, r: &mut Report) {
    for name in ["i3", "i3bar", "i3status", "picom", "nm-applet", "xss-lock"] {
        let n = c.get(name).copied().unwrap_or_default();
        r.add(
            "desktop",
            name,
            if n == 1 { "ok" } else { "warn" },
            format!("{n} running for this user"),
            json!({"processes":n}),
        );
    }
    let filters = c.get("i3-battery-icons").copied().unwrap_or(0);
    r.add(
        "desktop",
        "Rust battery filter",
        if filters == 1 { "ok" } else { "warn" },
        format!("{filters} running for this user"),
        json!({"processes":filters}),
    );
    match crate::theme::palette_summary(home) {
        Ok(Some(name)) => r.add(
            "desktop",
            "palette",
            "info",
            format!("{name}, restore point present"),
            json!({"name":name,"saved":true}),
        ),
        Ok(None) => r.add(
            "desktop",
            "palette",
            "info",
            "no managed restore point",
            json!({"saved":false}),
        ),
        Err(_) => r.add(
            "desktop",
            "palette",
            "warn",
            "check pending changes with magicbook theme status",
            json!(null),
        ),
    }
}

fn idle(text: &str) -> Option<(u32, Option<bool>, Option<u32>)> {
    let tail = text.split_once("Screen Saver:")?.1;
    let secs = tail
        .split_once("timeout:")?
        .1
        .split_whitespace()
        .next()?
        .parse()
        .ok()?;
    if tail.contains("does not have the DPMS") {
        return Some((secs, None, None));
    }
    let off = tail
        .split_once("Off:")?
        .1
        .split_whitespace()
        .next()?
        .parse()
        .ok()?;
    let enabled = match tail.split_once("DPMS is ")?.1.split_whitespace().next()? {
        "Enabled" => true,
        "Disabled" => false,
        _ => return None,
    };
    Some((secs, Some(enabled), Some(off)))
}

pub fn display(home: &Path, r: &mut Report) {
    let panel = std::env::var("MAGICBOOK_INTERNAL_OUTPUT")
        .ok()
        .filter(|s| !s.is_empty());
    if let Some(text) = query("/usr/bin/xrandr", &["--current"]) {
        let mut seen = false;
        for line in text.lines().filter(|s| !s.starts_with(char::is_whitespace)) {
            let mut parts = line.split_whitespace();
            let Some(name) = parts.next() else { continue };
            let Some(state @ ("connected" | "disconnected")) = parts.next() else {
                continue;
            };
            seen = true;
            let primary = line.split_whitespace().any(|s| s == "primary");
            let geometry = parts.find(|s| {
                s.starts_with(|c: char| c.is_ascii_digit())
                    && s.contains('x')
                    && (s.contains('+') || s.contains('-'))
            });
            let mut detail = geometry
                .unwrap_or(if state == "connected" {
                    "connected, inactive"
                } else {
                    "disconnected"
                })
                .to_owned();
            if primary {
                detail.push_str(" primary");
            }
            r.add(
                "display",
                name,
                if panel.as_deref() == Some(name) && (state != "connected" || geometry.is_none()) {
                    "warn"
                } else {
                    "info"
                },
                detail,
                json!({"connected":state=="connected","primary":primary,"geometry":geometry}),
            );
        }
        if !seen {
            r.unavailable("display", "outputs");
        }
    } else {
        r.unavailable("display", "outputs");
    }
    let marker = home.join(".cache/i3-awake/enabled").is_file();
    if let Some((timeout, dpms, off)) = query("/usr/bin/xset", &["q"]).and_then(|s| idle(&s)) {
        let ok = if marker {
            timeout == 0 && dpms != Some(true)
        } else {
            timeout == 600 && (dpms.is_none() || (dpms == Some(true) && off == Some(600)))
        };
        let mut msg = format!(
            "marker {}, saver {timeout}s, DPMS {}",
            if marker { "on" } else { "off" },
            match (dpms, off) {
                (Some(true), Some(s)) => format!("off after {s}s"),
                (Some(false), _) => "disabled".into(),
                _ => "unsupported".into(),
            }
        );
        if !ok {
            msg.push_str(" (profile mismatch)");
        }
        r.add(
            "display",
            "keep-awake",
            if ok { "ok" } else { "warn" },
            msg,
            json!({"marker":marker,"saver_seconds":timeout,"dpms_enabled":dpms,"off_seconds":off}),
        );
    } else {
        r.unavailable("display", "X saver / DPMS");
    }
}

const SYSTEM: &[&str] = &[
    "NetworkManager.service",
    "lightdm.service",
    "tlp.service",
    "fstrim.timer",
    "zramswap.service",
    "docker.service",
    "docker.socket",
    "containerd.service",
];
const USER: &[&str] = &[
    "pipewire.service",
    "pipewire-pulse.service",
    "wireplumber.service",
];

fn unit_level(name: &str, load: &str, active: &str, boot: &str) -> &'static str {
    if matches!(
        name,
        "docker.service" | "docker.socket" | "containerd.service"
    ) {
        if load == "not-found" {
            return "info";
        }
        if boot.starts_with("enabled") {
            return "fail";
        }
        if !matches!(boot, "disabled" | "masked" | "masked-runtime") || active == "failed" {
            return "warn";
        }
        return "ok";
    }
    if load != "loaded" || active == "failed" {
        return "fail";
    }
    if active != "active" || !matches!(boot, "enabled" | "static" | "indirect") {
        return "warn";
    }
    "ok"
}

pub fn services(r: &mut Report) {
    for (scope, units) in [("system services", SYSTEM), ("user services", USER)] {
        let mut args = vec![
            "--no-pager",
            "--no-ask-password",
            "show",
            "-p",
            "Id,LoadState,ActiveState,SubState,UnitFileState",
        ];
        if scope == "user services" {
            args.insert(0, "--user");
        }
        args.extend_from_slice(units);
        let Some(text) = query("/usr/bin/systemctl", &args) else {
            r.unavailable(scope, "systemd");
            continue;
        };
        let rows: Vec<BTreeMap<_, _>> = text
            .split("\n\n")
            .map(|block| block.lines().filter_map(|s| s.split_once('=')).collect())
            .collect();
        for name in units {
            let Some(row) = rows.iter().find(|row| row.get("Id") == Some(name)) else {
                r.unavailable(scope, name);
                continue;
            };
            let get = |k| {
                row.get(k)
                    .copied()
                    .filter(|v| !v.is_empty())
                    .unwrap_or("unknown")
            };
            let (load, active, sub, boot) = (
                get("LoadState"),
                get("ActiveState"),
                get("SubState"),
                get("UnitFileState"),
            );
            let level = unit_level(name, load, active, boot);
            let mut msg = if load == "loaded" {
                format!("{active}/{sub}, {boot}")
            } else {
                load.into()
            };
            if matches!(
                *name,
                "docker.service" | "docker.socket" | "containerd.service"
            ) && boot.starts_with("enabled")
            {
                msg.push_str(" (expected on-demand only)");
            }
            r.add(
                scope,
                name,
                level,
                msg,
                json!({"load":load,"active":active,"substate":sub,"unit_file":boot}),
            );
        }
    }
}

pub fn network(r: &mut Report) {
    let Some(out) = query(
        "/usr/bin/nmcli",
        &["-t", "-f", "STATE,CONNECTIVITY,WIFI", "general", "status"],
    ) else {
        r.unavailable("network", "NetworkManager");
        return;
    };
    let parts = out.split(':').collect::<Vec<_>>();
    if let [state, connectivity, wifi] = parts[..] {
        r.add(
            "network",
            "NetworkManager",
            if connectivity == "full" {
                "info"
            } else {
                "warn"
            },
            format!("{state}, connectivity {connectivity}, Wi-Fi {wifi}"),
            json!({"state":state,"connectivity":connectivity,"wifi":wifi}),
        );
    } else {
        r.unavailable("network", "NetworkManager");
    }
}

fn volume(s: &str) -> Vec<u32> {
    s.split_whitespace()
        .filter_map(|t| t.strip_suffix('%')?.parse().ok())
        .collect()
}
pub fn audio(c: &BTreeMap<String, usize>, r: &mut Report) {
    // Avoid activating a stopped audio server via its socket.
    if !c.contains_key("pipewire-pulse") {
        r.unavailable("audio", "pipewire-pulse");
        return;
    }
    let levels = query("/usr/bin/pactl", &["get-sink-volume", "@DEFAULT_SINK@"])
        .map(|s| volume(&s))
        .unwrap_or_default();
    if levels.is_empty() {
        r.unavailable("audio", "volume");
    } else {
        let text = levels
            .iter()
            .map(|n| format!("{n}%"))
            .collect::<Vec<_>>()
            .join(" / ");
        r.add(
            "audio",
            "output channels",
            "info",
            text,
            json!({"percent":levels}),
        );
    }
    for (name, cmd, device) in [
        ("output", "get-sink-mute", "@DEFAULT_SINK@"),
        ("microphone", "get-source-mute", "@DEFAULT_SOURCE@"),
    ] {
        match query("/usr/bin/pactl", &[cmd, device]).as_deref() {
            Some(s @ ("Mute: yes" | "Mute: no")) => r.add(
                "audio",
                name,
                "info",
                if s == "Mute: yes" { "muted" } else { "unmuted" },
                json!({"muted":s=="Mute: yes"}),
            ),
            _ => r.unavailable("audio", name),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn blanks_and_levels() {
        assert_eq!(
            idle("Screen Saver:\n timeout:  0 cycle: 600\n Off: 600\n DPMS is Disabled"),
            Some((0, Some(false), Some(600)))
        );
        assert_eq!(
            idle("Screen Saver: timeout: 600 cycle: 600\nServer does not have the DPMS Extension"),
            Some((600, None, None))
        );
        assert_eq!(idle("Screen Saver: timeout: 0"), None);
        assert_eq!(
            volume("left: 2 / 12% / -40 dB, right: 3 / 125% / +1 dB"),
            [12, 125]
        );
    }
    #[test]
    fn runtime_and_boot_are_distinct() {
        assert_eq!(
            unit_level("docker.service", "loaded", "active", "disabled"),
            "ok"
        );
        assert_eq!(
            unit_level("docker.socket", "loaded", "inactive", "enabled"),
            "fail"
        );
        assert_eq!(
            unit_level("containerd.service", "not-found", "inactive", "unknown"),
            "info"
        );
        assert_eq!(
            unit_level("tlp.service", "loaded", "failed", "enabled"),
            "fail"
        );
        assert_eq!(
            unit_level("tlp.service", "loaded", "active", "enabled"),
            "ok"
        );
    }
}
