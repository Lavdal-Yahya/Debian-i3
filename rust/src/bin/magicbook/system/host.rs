//! Linux kernel counters. Exclude device serials, user names and mount sources.
use super::{json, Report};
use std::{fs, path::Path};

pub(super) fn read(p: impl AsRef<Path>) -> Option<String> {
    Some(fs::read_to_string(p).ok()?.trim().into())
}
pub(super) fn number(p: impl AsRef<Path>) -> Option<u64> {
    read(p)?.parse().ok()
}
fn mem(text: &str, key: &str) -> Option<u64> {
    text.lines().find_map(|l| {
        l.strip_prefix(key)?
            .strip_prefix(':')?
            .split_whitespace()
            .next()?
            .parse()
            .ok()
    })
}

pub fn system(r: &mut Report) {
    if let Some(raw) = read("/usr/share/magicbook/build.json") {
        if let Ok(build) = serde_json::from_str::<serde_json::Value>(&raw) {
            let field = |key: &str| build[key].as_str().unwrap_or("unknown");
            let detail = format!(
                "{} {}  {}  {}  {}  {}",
                field("name"),
                field("version"),
                field("date"),
                field("commit"),
                field("base"),
                build["packages"]
            );
            r.add("system", "build", "info", detail, build);
        } else {
            r.unavailable("system", "build");
        }
    }
    let release = read("/etc/os-release").unwrap_or_default();
    let os = release
        .lines()
        .find_map(|l| l.strip_prefix("PRETTY_NAME="))
        .unwrap_or("unknown OS")
        .trim_matches('"');
    let kernel = read("/proc/sys/kernel/osrelease").unwrap_or_else(|| "unknown".into());
    let arch = std::env::consts::ARCH;
    r.add(
        "system",
        "platform",
        "info",
        format!("{os}, {kernel} {arch}"),
        json!({"os":os,"kernel":kernel,"arch":arch}),
    );
    if let Some(uptime) =
        read("/proc/uptime").and_then(|s| s.split('.').next()?.parse::<u64>().ok())
    {
        r.add(
            "system",
            "uptime",
            "info",
            format!("{} h {} min", uptime / 3600, uptime / 60 % 60),
            json!({"seconds":uptime}),
        );
    } else {
        r.unavailable("system", "uptime");
    }
    let m = read("/proc/meminfo").unwrap_or_default();
    for (name, a, b, meaning) in [
        ("memory", "MemAvailable", "MemTotal", "available"),
        ("swap", "SwapFree", "SwapTotal", "free"),
    ] {
        if let (Some(n), Some(total)) = (mem(&m, a), mem(&m, b)) {
            r.add(
                "system",
                name,
                "info",
                format!("{} of {} MiB {meaning}", n / 1024, total / 1024),
                json!({"total_kib":total,"value_kib":n,"metric":meaning}),
            );
        } else {
            r.unavailable("system", name);
        }
    }
}

fn zram(text: &str) -> Option<(u64, u64, i32)> {
    let mut fields = text
        .lines()
        .map(|s| s.split_whitespace())
        .find(|f| f.clone().next() == Some("/dev/zram0"))?;
    Some((
        fields.nth(2)?.parse().ok()?,
        fields.next()?.parse().ok()?,
        fields.next()?.parse().ok()?,
    ))
}
pub fn storage(r: &mut Report) {
    if let Ok(v) = rustix::fs::statvfs("/") {
        let total = v.f_blocks.saturating_mul(v.f_frsize);
        let free = v.f_bavail.saturating_mul(v.f_frsize);
        r.add(
            "storage",
            "root filesystem",
            if free < total / 20 { "warn" } else { "info" },
            format!(
                "{:.1} of {:.1} GiB available",
                free as f64 / 1073741824.,
                total as f64 / 1073741824.
            ),
            json!({"available_bytes":free,"total_bytes":total}),
        );
    } else {
        r.unavailable("storage", "root filesystem");
    }
    let Some(swaps) = read("/proc/swaps") else {
        r.unavailable("storage", "zram0");
        return;
    };
    let Some((size, used, priority)) = zram(&swaps) else {
        r.add(
            "storage",
            "zram0",
            "fail",
            "not in the active swap list",
            json!(null),
        );
        return;
    };
    let algo = read("/sys/block/zram0/comp_algorithm")
        .and_then(|s| Some(s.split_once('[')?.1.split_once(']')?.0.to_owned()));
    let phys = read("/sys/block/zram0/mm_stat")
        .and_then(|s| s.split_whitespace().nth(2)?.parse::<u64>().ok());
    let expected = read("/proc/meminfo")
        .and_then(|s| mem(&s, "MemTotal"))
        .map(|v| v / 2);
    let ok = algo.as_deref() == Some("lz4")
        && priority == 100
        && expected.is_some_and(|v| v.abs_diff(size) <= v / 100);
    let mut msg = format!(
        "{}  {} / {} MiB swap used, priority {priority}",
        algo.as_deref().unwrap_or("unknown"),
        used / 1024,
        size / 1024
    );
    if let Some(bytes) = phys {
        msg.push_str(&format!(", {} MiB RAM allocated", bytes / 1048576));
    }
    if !ok {
        msg.push_str(" (expected lz4, half RAM, priority 100)");
    }
    r.add("storage","zram0",if ok{"ok"}else{"warn"},msg,json!({"algorithm":algo,"priority":priority,"size_kib":size,"used_kib":used,"allocated_bytes":phys}));
}

// Refuse ambiguous panels, including systems with multiple GPU drivers.
pub(crate) fn panel(root: &Path) -> Option<String> {
    let mut names = fs::read_dir(root)
        .ok()?
        .filter_map(|entry| {
            let e = entry.ok()?;
            let name = e.file_name().into_string().ok()?;
            (name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_-.".contains(&b))
                && number(e.path().join("max_brightness"))? > 0)
                .then_some(name)
        })
        .collect::<Vec<_>>();
    if names.len() == 1 {
        names.pop()
    } else {
        None
    }
}

pub fn power(r: &mut Report) {
    let limits = super::charge::huawei(r);
    let mut battery_found = false;
    for entry in fs::read_dir("/sys/class/power_supply")
        .into_iter()
        .flatten()
        .flatten()
    {
        let path = entry.path();
        match read(path.join("type")).as_deref() {
            Some("Battery") if read(path.join("scope")).as_deref() != Some("Device") => {
                battery_found = true;
                super::charge::battery(&path, limits, r);
            }
            Some("Mains") => {
                if let Some(v) = number(path.join("online")) {
                    r.add(
                        "power",
                        "AC",
                        "info",
                        if v == 1 { "online" } else { "offline" },
                        json!({"online":v==1}),
                    );
                }
            }
            _ => {}
        }
    }
    if !battery_found {
        r.add(
            "power",
            "battery",
            "info",
            "no system battery detected",
            json!({"present":false}),
        );
    }
    let root = Path::new("/sys/class/backlight");
    let Some(device) = panel(root) else {
        if fs::read_dir(root).is_ok_and(|mut entries| entries.next().is_none()) {
            r.add(
                "power",
                "panel brightness",
                "info",
                "no panel backlight",
                json!({"present":false}),
            );
        } else {
            r.unavailable("power", "panel brightness");
        }
        return;
    };
    let backlight = root.join(&device);
    if let (Some(now), Some(max)) = (
        number(backlight.join("brightness")),
        number(backlight.join("max_brightness")).filter(|v| *v > 0),
    ) {
        let percent = now as f64 * 100. / max as f64;
        r.add(
            "power",
            "panel brightness",
            "info",
            format!("{percent:.1}%"),
            json!({"percent":percent,"raw":now,"max":max,"device":device}),
        );
    } else {
        r.unavailable("power", "panel brightness");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn backlight_selection() {
        let root = std::env::temp_dir().join(format!("mb-backlight-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let add = |name: &str| {
            fs::create_dir(root.join(name)).unwrap();
            fs::write(root.join(name).join("max_brightness"), "100").unwrap();
        };
        assert_eq!(panel(&root), None);
        add("amdgpu_bl1");
        assert_eq!(panel(&root).as_deref(), Some("amdgpu_bl1"));
        add("acpi_video0");
        assert_eq!(panel(&root), None);
        add("intel_backlight");
        assert_eq!(panel(&root), None);
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn exact_counters() {
        assert_eq!(mem("SwapFree: 7 kB\nMemFree: 8 kB\n", "MemAvailable"), None);
        assert_eq!(mem("MemAvailable:  1832 kB", "MemAvailable"), Some(1832));
        assert_eq!(
            zram("/dev/zram01 partition 7 2 0\n/dev/zram0 partition 1234 3 100"),
            Some((1234, 3, 100))
        );
        assert_eq!(zram("/dev/zram0 broken"), None);
    }
}
