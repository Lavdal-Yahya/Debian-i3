use super::{json, Report};
use crate::theme;
use std::{
    fs,
    os::unix::fs::PermissionsExt,
    path::{Path, PathBuf},
};

const BASELINE: &[(&str, &str)] = include!(concat!(env!("OUT_DIR"), "/baseline.rs"));

fn destination(entry: &str) -> String {
    match entry {
        "configs/zram/zramswap" => "/etc/default/zramswap".into(),
        "configs/xorg/90-magicbook-touchpad.conf" => {
            "/etc/X11/xorg.conf.d/90-magicbook-touchpad.conf".into()
        }
        _ if entry.starts_with("scripts/") => entry.replacen("scripts/", ".local/bin/", 1),
        _ => entry.replacen("configs/", ".config/", 1),
    }
}

fn render(entry: &str, template: &str, home: &Path) -> String {
    if entry == "configs/i3status/config" {
        let escaped = home
            .to_string_lossy()
            .replace('\\', "\\\\")
            .replace('"', "\\\"");
        let mut s = template.replace("__HOME__", &escaped);
        if !s.ends_with('\n') {
            s.push('\n');
        }
        s
    } else {
        template.into()
    }
}

fn compare(home: &Path, entry: &str, template: &str) -> (&'static str, &'static str) {
    let rel = destination(entry);
    let path = home.join(&rel);
    let meta = match path.symlink_metadata() {
        Ok(meta) => meta,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return ("fail", "missing"),
        Err(_) => return ("fail", "unreadable"),
    };
    if !meta.is_file() || path.canonicalize().ok().as_ref() != Some(&path) {
        return ("fail", "redirected or irregular file");
    }
    if entry.starts_with("scripts/") && meta.permissions().mode() & 0o100 == 0 {
        return ("fail", "missing owner execute bit");
    }
    if meta.len() > 1048576 {
        return ("fail", "file exceeds 1 MiB");
    }
    let Ok(text) = fs::read_to_string(&path) else {
        return ("fail", "unreadable or non-UTF-8");
    };
    let baseline = render(entry, template, home);
    if text == baseline {
        return ("ok", "matches build");
    }
    if theme::matches_palette(home, &rel, &text, &baseline) {
        return ("ok", "managed palette");
    }
    ("fail", "changed since build")
}

pub fn helper(home: &Path, name: &str) -> Option<PathBuf> {
    let (entry, text) = BASELINE
        .iter()
        .find(|(entry, _)| entry.strip_prefix("scripts/") == Some(name))?;
    (compare(home, entry, text) == ("ok", "matches build")).then(|| home.join(destination(entry)))
}

pub fn inspect(home: &Path, report: &mut Report) {
    for &(entry, template) in BASELINE {
        let (level, msg) = compare(home, entry, template);
        report.add(
            "drift",
            entry,
            level,
            msg,
            json!({"matches":level=="ok","managed":msg=="managed palette"}),
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn portable_render() {
        assert_eq!(
            render(
                "configs/i3status/config",
                "__HOME__/x",
                Path::new("/tmp/a \"b\\c")
            ),
            "/tmp/a \\\"b\\\\c/x\n"
        );
        assert_eq!(
            render("scripts/dmenu", "__HOME__", Path::new("/tmp")),
            "__HOME__"
        );
        assert_eq!(BASELINE.len(), crate::MANIFEST.lines().count() + 2);
        assert_eq!(destination("scripts/dmenu"), ".local/bin/dmenu");
    }
}
