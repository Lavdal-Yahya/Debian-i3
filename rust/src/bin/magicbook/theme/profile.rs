use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use std::{
    fs,
    io::{self, IsTerminal},
    path::Path,
};

// Launch order is also the order shown by the desktop picker.
macro_rules! palette {
    ($id:literal, $label:literal) => {
        (
            $id,
            $label,
            include_str!(concat!("../../../../themes/", $id, ".json")),
        )
    };
}

const BUILTINS: &[(&str, &str, &str)] = &[
    palette!("muted-gold", "Muted Gold"),
    palette!("eclipse", "Eclipse"),
    palette!("slate", "Slate"),
    palette!("dune", "Dune"),
    palette!("porcelain", "Porcelain"),
    palette!("section-9", "Section 9"),
    palette!("hangar", "Hangar"),
    palette!("signal", "Signal"),
    palette!("porcelain-dark", "Porcelain Dark"),
    palette!("phosphor", "Phosphor"),
];

// Keep old commands and local scripts working without listing retired presets.
const LEGACY: &[(&str, &str, &str)] = &[palette!("harbor", "Harbor"), palette!("paper", "Paper")];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Profile {
    pub background: String,
    pub foreground: String,
    pub accent: String,
    pub highlight: String,
    pub muted: String,
    pub separator: String,
    pub surface: String,
    pub border: String,
    pub urgent: String,
    pub urgent_background: String,
    pub urgent_text: String,
    pub warning: String,
    pub charging: String,
    pub dark: bool,
    pub ansi: [String; 16],
}

pub fn color(s: &str) -> bool {
    s.len() == 7 && s.starts_with('#') && s[1..].bytes().all(|b| b.is_ascii_hexdigit())
}

fn rgb(hex: &str) -> [u8; 3] {
    [1, 3, 5].map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap())
}

fn contrast(a: &str, b: &str) -> f64 {
    let lum = |hex| {
        let [r, g, b] = rgb(hex).map(|v| {
            let c = v as f64 / 255.;
            if c <= 0.04045 {
                c / 12.92
            } else {
                ((c + 0.055) / 1.055).powf(2.4)
            }
        });
        0.2126 * r + 0.7152 * g + 0.0722 * b
    };
    let (x, y) = (lum(a), lum(b));
    (x.max(y) + 0.05) / (x.min(y) + 0.05)
}

pub(super) fn valid_name(name: &str) -> bool {
    (1..=48).contains(&name.len())
        && name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
        && !matches!(name, "normal" | "crt" | "restore")
        && !name.starts_with('-')
}
fn builtin(name: &str) -> Option<&'static str> {
    BUILTINS
        .iter()
        .chain(LEGACY)
        .find(|(id, _, _)| *id == name)
        .map(|(_, _, json)| *json)
}

pub fn load(home: &Path, name: &str) -> Result<(Profile, String)> {
    ensure!(valid_name(name), "invalid palette name");
    let source = if let Some(json) = builtin(name) {
        json.to_owned()
    } else {
        let file = home
            .join(".config/magicbook/themes")
            .join(format!("{name}.json"));
        ensure!(
            file.is_file() && file.canonicalize()? == file && file.metadata()?.len() <= 16384,
            "unknown or unsafe palette {name}. Run magicbook theme list"
        );
        fs::read_to_string(file)?
    };
    let p: Profile = serde_json::from_str(&source).context("invalid theme JSON")?;
    for c in [
        &p.foreground,
        &p.background,
        &p.accent,
        &p.highlight,
        &p.muted,
        &p.separator,
        &p.surface,
        &p.border,
        &p.urgent,
        &p.urgent_background,
        &p.urgent_text,
        &p.warning,
        &p.charging,
    ]
    .into_iter()
    .chain(&p.ansi)
    {
        ensure!(color(c), "all colors must be #RRGGBB")
    }
    for (fg, bg) in [
        (&p.foreground, &p.background),
        (&p.background, &p.accent),
        (&p.foreground, &p.surface),
        (&p.urgent_text, &p.urgent_background),
        (&p.muted, &p.background),
        (&p.urgent, &p.background),
        (&p.warning, &p.background),
        (&p.charging, &p.background),
    ] {
        ensure!(
            contrast(fg, bg) >= 4.5,
            "insufficient text contrast for {fg} on {bg} (minimum 4.5:1)"
        );
    }
    Ok((p, source))
}

pub fn summary(name: &str, p: &Profile) {
    let mut chips = String::new();
    if io::stdout().is_terminal() && std::env::var_os("NO_COLOR").is_none() {
        for hex in [
            &p.background,
            &p.surface,
            &p.muted,
            &p.foreground,
            &p.accent,
            &p.urgent,
        ] {
            let [r, g, b] = rgb(hex);
            chips.push_str(&format!("\x1b[48;2;{r};{g};{b}m   "));
        }
        chips.push_str("\x1b[0m  ");
    }
    println!(
        "{name:<16} {chips}{} on {}   accent {}   {:.1}:1   GTK {}",
        p.foreground,
        p.background,
        p.accent,
        contrast(&p.foreground, &p.background),
        if p.dark { "dark" } else { "light" }
    );
}

pub fn label(name: &str) -> &str {
    BUILTINS
        .iter()
        .find(|(id, _, _)| *id == name)
        .map_or(name, |(_, label, _)| *label)
}

pub fn names(home: &Path) -> Result<Vec<String>> {
    let mut names: Vec<_> = BUILTINS.iter().map(|(id, _, _)| (*id).to_owned()).collect();
    let dir = home.join(".config/magicbook/themes");
    if dir.try_exists()? {
        ensure!(dir.canonicalize()? == dir, "redirected theme directory");
        for file in fs::read_dir(dir)? {
            let file = file?;
            if let Some(n) = file
                .file_name()
                .to_str()
                .and_then(|f| f.strip_suffix(".json"))
            {
                if valid_name(n) && builtin(n).is_none() {
                    names.push(n.to_owned());
                }
            }
        }
    }
    names[BUILTINS.len()..].sort();
    Ok(names)
}

pub fn list(home: &Path) -> Result<()> {
    let mut invalid = false;
    for name in names(home)? {
        match load(home, &name) {
            Ok((p, _)) => summary(&name, &p),
            Err(err) => {
                invalid = true;
                eprintln!("{name}: {err:#}")
            }
        }
    }
    if invalid {
        bail!("one or more palettes are invalid")
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn known_profiles() {
        for (name, _, _) in BUILTINS.iter().chain(LEGACY) {
            load(Path::new("/"), name).unwrap();
        }
    }
    #[test]
    fn launch_defaults() {
        let home = Path::new("/");
        let gold = load(home, BUILTINS[0].0).unwrap().0;
        assert_eq!(BUILTINS[0].0, "muted-gold");
        assert_eq!(gold.background, "#191714");
        assert_eq!(gold.foreground, "#c8b58f");
        assert_eq!(gold.accent, "#b5a07a");
        assert!(builtin("amber").is_none());
        for (id, title, _) in BUILTINS {
            assert_eq!(label(id), *title);
            assert_eq!(load(home, id).unwrap().0.dark, *id != "porcelain");
        }
        assert_eq!(label("my-local-theme"), "my-local-theme");
    }
    #[test]
    fn no_paths_or_injection() {
        for s in ["../foo", "crt", "normal", "--help", ""] {
            assert!(!valid_name(s))
        }
        assert!(!color("#12345;"));
        assert!(!color("1234567"));
        assert!(color("#aBc123"));
        assert_eq!(contrast("#222222", "#222222"), 1.0);
    }
}
