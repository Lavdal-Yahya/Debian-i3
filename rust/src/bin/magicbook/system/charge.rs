//! Distinguish policy, controller readback and observations. Never write a threshold.
use super::{
    host::{number, read},
    json,
    session::query,
    Report,
};
use std::path::Path;

type Pair = (u64, u64);

fn pair(raw: &str) -> Option<Pair> {
    let mut parts = raw.split_whitespace();
    let values = (parts.next()?.parse().ok()?, parts.next()?.parse().ok()?);
    parts.next().is_none().then_some(values)
}

fn setting<'a>(text: &'a str, key: &str) -> Option<&'a str> {
    text.lines().find_map(|line| {
        let (name, value) = line.split_once(": ")?.1.split_once('=')?;
        (name == key).then(|| value.trim_matches('"'))
    })
}

fn policy(text: &str, hardware: Option<Pair>, r: &mut Report) {
    let get = |key| setting(text, key);
    // The installed Huawei plugin shares BAT0 settings even for BAT1.
    let start = get("START_CHARGE_THRESH_BAT0");
    let stop = get("STOP_CHARGE_THRESH_BAT0");
    let restore = get("RESTORE_THRESHOLDS_ON_BAT") == Some("1");
    let enabled = get("TLP_ENABLE") == Some("1") && get("NATACPI_ENABLE") != Some("0");
    let requested = start
        .and_then(|s| s.parse::<u64>().ok())
        .zip(stop.and_then(|s| s.parse::<u64>().ok()));
    let matches = requested.zip(hardware).map(|(a, b)| a == b);
    let (mut message, mut warn) = match requested {
        Some((a, b)) if a <= b && a < 100 && (1..=100).contains(&b) => {
            (format!("start {a}% / stop {b}%"), false)
        }
        None if start.is_none() && stop.is_none() => ("no configured limits".into(), false),
        _ => ("invalid or incomplete charge policy".into(), true),
    };
    if requested.is_some() {
        if !enabled {
            message.push_str(", TLP or charge control disabled");
            warn = true;
        }
        if matches == Some(false) {
            message.push_str(", differs from firmware");
            warn = true;
        }
        message.push_str(if restore {
            ", restore on unplug enabled"
        } else {
            ", restore on unplug off"
        });
    }
    r.add("power","TLP policy",if warn {"warn"} else {"info"},message,
        json!({"start_percent":requested.map(|v|v.0),"stop_percent":requested.map(|v|v.1),
               "matches_firmware":matches,"restore_on_battery":restore,"configured_enabled":enabled}));
}

pub(super) fn huawei(r: &mut Report) -> Option<Pair> {
    let path = Path::new("/sys/devices/platform/huawei-wmi/charge_control_thresholds");
    if !path.exists() {
        return None;
    }
    let limits = read(path).and_then(|s| pair(&s));
    match limits {
        Some((a, b)) => r.add(
            "power",
            "Huawei WMI",
            if a > b || b > 100 { "warn" } else { "info" },
            if (a, b) == (0, 0) {
                "0/0, no usable limit reported".into()
            } else {
                format!("reported start {a}% / stop {b}% (shared with battery)")
            },
            json!({"start_percent":a,"stop_percent":b}),
        ),
        None => r.unavailable("power", "Huawei WMI"),
    }
    if let Some(text) = query("/usr/bin/tlp-stat", &["-c"]) {
        policy(&text, limits, r);
    } else {
        r.unavailable("power", "TLP policy");
    }
    limits
}

fn observation(status: &str, capacity: u64, stop: u64) -> (&'static str, &'static str) {
    match status {
        "Charging" if capacity > stop => (
            "charging_above_stop",
            "charging above reported stop, recheck",
        ),
        "Charging" if capacity == stop => ("at_stop", "at stop, recheck whether charging stops"),
        "Not charging" | "Full" if capacity == stop => {
            ("idle_at_stop", "idle at stop, consistent with limit")
        }
        "Discharging" if capacity > stop => (
            "discharging_above_stop",
            "above stop but discharging normally",
        ),
        _ => ("unverified", "cutoff unverified"),
    }
}

// Optional telemetry from the already running system bus service. Never start it.
fn upower(name: &str, r: &mut Report) {
    if !name.starts_with("BAT") || !name.bytes().all(|c| c.is_ascii_alphanumeric()) {
        return;
    }
    let object = format!("/org/freedesktop/UPower/devices/battery_{name}");
    let Some(raw) = query(
        "/usr/bin/busctl",
        &[
            "--system",
            "--auto-start=no",
            "--json=short",
            "get-property",
            "org.freedesktop.UPower",
            &object,
            "org.freedesktop.UPower.Device",
            "ChargeThresholdEnabled",
            "ChargeStartThreshold",
            "ChargeEndThreshold",
        ],
    ) else {
        return;
    };
    let data: Vec<_> = raw
        .lines()
        .filter_map(|line| serde_json::from_str::<serde_json::Value>(line).ok())
        .collect();
    if let [flag, a, b] = &data[..] {
        if let (Some(enabled), Some(start), Some(stop)) = (
            flag["data"].as_bool(),
            a["data"].as_u64(),
            b["data"].as_u64(),
        ) {
            if start <= 100 && stop <= 100 {
                let state = if enabled { "enabled" } else { "disabled" };
                r.add(
                    "power",
                    &format!("UPower {name}"),
                    "info",
                    format!("{start}/{stop} preset {state}"),
                    json!({"enabled":enabled,"start_percent":start,"stop_percent":stop}),
                );
            }
        }
    }
}

pub(super) fn battery(path: &Path, hardware: Option<Pair>, r: &mut Report) {
    let name = path.file_name().unwrap().to_string_lossy();
    let status = read(path.join("status")).unwrap_or_else(|| "Unknown".into());
    let Some(capacity) = number(path.join("capacity")).filter(|v| *v <= 100) else {
        r.unavailable("power", &name);
        return;
    };
    let low = number(path.join("charge_control_start_threshold"));
    let high = number(path.join("charge_control_end_threshold"));
    let mut msg = format!("{capacity}%  {status}");
    let mut warning = false;
    let mut observed = "unavailable";
    let limits = low.zip(high).or(hardware);
    if let Some((a, b)) = limits {
        if (a, b) == (0, 0) || (a, b) == (0, 100) {
            msg.push_str(", no restrictive limit reported");
            observed = "no_limit";
        } else if a > b || b > 100 {
            warning = true;
            msg.push_str(", invalid thresholds");
        } else {
            let (state, detail) = observation(&status, capacity, b);
            observed = state;
            warning = state == "charging_above_stop";
            msg.push_str(&format!(", reported {a}/{b}, {detail}"));
        }
        if hardware.is_some_and(|w| w != (a, b)) {
            warning = true;
            msg.push_str(", battery and WMI readings disagree");
        }
    } else if low.is_some() || high.is_some() {
        warning = true;
        msg.push_str(", incomplete threshold readback");
    }
    r.add("power",&name,if warning {"warn"} else {"info"},msg,
        json!({"percent":capacity,"state":status,"start_percent":low,"stop_percent":high,
               "observation":observed,"using_wmi_fallback":low.zip(high).is_none() && hardware.is_some()}));
    if hardware.is_some() {
        upower(&name, r);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn limits_are_not_proof_of_enforcement() {
        assert_eq!(
            observation("Discharging", 85, 80).0,
            "discharging_above_stop"
        );
        assert_eq!(observation("Charging", 81, 80).0, "charging_above_stop");
        assert_eq!(observation("Charging", 80, 80).0, "at_stop");
        assert_eq!(observation("Not charging", 80, 80).0, "idle_at_stop");
        assert_eq!(observation("Charging", 55, 80).0, "unverified");
        assert_eq!(pair("40 invalid 80"), None);
        assert_eq!(pair("0 0"), Some((0, 0)));
    }

    #[test]
    fn compares_huawei_shared_policy_with_firmware() {
        let text="defaults.conf L1: TLP_ENABLE=\"1\"\na.conf L2: START_CHARGE_THRESH_BAT0=\"40\"\na.conf L3: STOP_CHARGE_THRESH_BAT0=\"80\"\na.conf L4: RESTORE_THRESHOLDS_ON_BAT=\"1\"";
        let mut r = Report::default();
        policy(text, Some((40, 80)), &mut r);
        assert_eq!(r.warnings, 0);
        assert_eq!(r.rows[0]["data"]["matches_firmware"], true);
        assert_eq!(r.rows[0]["data"]["restore_on_battery"], true);
        policy(text, Some((40, 70)), &mut r);
        assert_eq!(r.warnings, 1);
        policy("a L1: START_CHARGE_THRESH_BAT0=\"40\"", None, &mut r);
        assert_eq!(r.warnings, 2);
    }
}
