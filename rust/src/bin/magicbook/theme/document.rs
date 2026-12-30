//! Identify owned values by directive and position. Never substitute a hex
//! string throughout a file, since a binding or comment may contain it too.
use super::profile::{color, Profile};
use anyhow::{ensure, Context, Result};
use std::{collections::BTreeMap, ops::Range};

pub type Values = BTreeMap<String, String>;
pub const FILES: [&str; 5] = [
    ".config/i3/config",
    ".config/i3status/config",
    ".local/bin/dmenu",
    ".config/gtk-3.0/settings.ini",
    ".config/gtk-4.0/settings.ini",
];

pub struct Document {
    pub text: String,
    spans: Vec<(Range<usize>, String)>,
}

impl Document {
    pub fn read(path: &str, text: String, p: &Profile, desired: &mut Values) -> Result<Self> {
        let mut spans = Vec::new();
        let mut field = |name: &str, range: Range<usize>, value: &str| -> Result<()> {
            let key = format!("{path} {name}");
            ensure!(
                desired.insert(key.clone(), value.to_owned()).is_none(),
                "duplicate {key}"
            );
            spans.push((range, key));
            Ok(())
        };
        let lines: Vec<_> = text
            .split_inclusive('\n')
            .scan(0, |offset, line| {
                let start = *offset;
                *offset += line.len();
                Some((start, line))
            })
            .collect();
        let unique = |name: &str| -> Result<(usize, &str)> {
            let mut matches = lines
                .iter()
                .copied()
                .filter(|(_, l)| l.split_whitespace().next() == Some(name));
            let one = matches
                .next()
                .with_context(|| format!("missing {name} in {path}"))?;
            ensure!(matches.next().is_none(), "ambiguous {name} in {path}");
            Ok(one)
        };
        let bg = p.background.as_str();
        let fg = p.foreground.as_str();
        let ac = p.accent.as_str();
        let sep = p.separator.as_str();
        let muted = p.muted.as_str();
        let surface = p.surface.as_str();
        let border = p.border.as_str();
        let red = p.urgent.as_str();
        let danger = p.urgent_background.as_str();
        let light = p.urgent_text.as_str();
        if path == FILES[0] {
            for (name, values) in [
                ("background", vec![bg]),
                ("statusline", vec![fg]),
                ("separator", vec![sep]),
                ("focused_workspace", vec![ac, ac, bg]),
                ("active_workspace", vec![sep, surface, fg]),
                ("inactive_workspace", vec![bg, bg, muted]),
                ("urgent_workspace", vec![red, danger, light]),
                ("binding_mode", vec![ac, ac, bg]),
                ("client.focused", vec![ac, ac, bg, &p.highlight, ac]),
                ("client.focused_inactive", vec![sep, surface, fg, sep, sep]),
                ("client.unfocused", vec![border, bg, muted, border, border]),
                ("client.urgent", vec![red, danger, light, red, red]),
                (
                    "client.placeholder",
                    vec![border, bg, muted, border, border],
                ),
                ("client.background", vec![bg]),
            ] {
                let (start, line) = unique(name)?;
                let mut tokens = line.split_whitespace().skip(1);
                for (i, value) in values.iter().enumerate() {
                    let old = tokens.next().context("missing i3 color")?;
                    ensure!(color(old), "expected literal i3 color in {name}");
                    let pos = start + (old.as_ptr() as usize - line.as_ptr() as usize);
                    field(&format!("{name}.{}", i + 1), pos..pos + 7, value)?;
                }
                ensure!(tokens.next().is_none(), "unexpected i3 colors in {name}");
            }
        } else if path == FILES[1] {
            for (name, value) in [
                ("color_good", fg),
                ("color_bad", red),
                ("color_degraded", &p.warning),
            ] {
                let (start, line) = unique(name)?;
                let key = line
                    .split_once('=')
                    .context("expected color assignment")?
                    .1
                    .trim();
                ensure!(
                    key.len() == 9
                        && key.starts_with('"')
                        && key.ends_with('"')
                        && color(&key[1..8]),
                    "invalid {name}"
                );
                let pos = start + line.find('#').unwrap();
                field(name, pos..pos + 7, value)?;
            }
            let mut section = "";
            for (offset, line) in &lines {
                let s = line.trim();
                if s.starts_with('#') {
                    continue;
                }
                if s.ends_with('{') {
                    section = s.trim_end_matches('{').trim();
                }
                if s == "}" {
                    section = "";
                }
                let Some((key, _)) = s.split_once('=') else {
                    continue;
                };
                let value = match (section, key.trim()) {
                    ("battery all", "status_chr" | "status_full") => p.charging.as_str(),
                    ("path_exists awake", "format") => fg,
                    ("path_exists awake", "format_down") | ("volume master", "format_muted") => {
                        muted
                    }
                    _ => continue,
                };
                let marker = "foreground='";
                let pos =
                    offset + line.find(marker).context("missing Pango foreground")? + marker.len();
                ensure!(
                    text.get(pos..pos + 7).is_some_and(color)
                        && text.as_bytes().get(pos + 7) == Some(&b'\''),
                    "invalid Pango color"
                );
                field(&format!("{section}.{}", key.trim()), pos..pos + 7, value)?;
            }
            ensure!(spans.len() == 8, "expected all eight i3status color fields");
        } else if path == FILES[2] {
            for (arg, value) in [("-nb", bg), ("-nf", fg), ("-sb", ac), ("-sf", bg)] {
                let marker = format!("{arg} '");
                let mut offsets = lines
                    .iter()
                    .filter(|(_, l)| !l.trim_start().starts_with('#'))
                    .flat_map(|(start, line)| {
                        line.match_indices(&marker)
                            .map(move |(n, s)| start + n + s.len())
                    });
                let pos = offsets.next().context("missing dmenu color")?;
                ensure!(
                    offsets.next().is_none()
                        && text.get(pos..pos + 7).is_some_and(color)
                        && text.as_bytes().get(pos + 7) == Some(&b'\''),
                    "invalid or ambiguous dmenu {arg}"
                );
                field(arg, pos..pos + 7, value)?;
            }
        } else {
            let key = "gtk-application-prefer-dark-theme";
            let mut insert = None;
            let mut existing = None;
            let mut active = false;
            for (offset, line) in &lines {
                let s = line.trim();
                if s.starts_with('[') {
                    active = s == "[Settings]";
                    if active {
                        ensure!(
                            insert.is_none() && line.ends_with('\n'),
                            "invalid GTK Settings section"
                        );
                        insert = Some(offset + line.len());
                    }
                }
                if !active {
                    continue;
                }
                if let Some((k, v)) = s.split_once('=') {
                    if k.trim() == key {
                        ensure!(
                            existing.is_none() && matches!(v.trim(), "true" | "false" | "1" | "0"),
                            "ambiguous GTK preference"
                        );
                        existing = Some(*offset..offset + line.len());
                    }
                }
            }
            let at = insert.context("missing GTK Settings section")?;
            field(
                key,
                existing.unwrap_or(at..at),
                &format!("{key} = {}\n", u8::from(p.dark)),
            )?;
        }
        spans.sort_by_key(|(r, _)| r.start);
        Ok(Self { text, spans })
    }

    pub fn capture(&self, values: &mut Values) {
        for (r, k) in &self.spans {
            values.insert(k.clone(), self.text[r.clone()].to_owned());
        }
    }
    pub fn render(&self, values: &Values) -> Result<String> {
        let mut text = self.text.clone();
        for (r, k) in self.spans.iter().rev() {
            let v = values.get(k).context("incomplete palette snapshot")?;
            if k.ends_with(" gtk-application-prefer-dark-theme") {
                ensure!(
                    v.is_empty()
                        || (v.lines().count() == 1
                            && v.trim().split_once('=').is_some_and(|(key, val)| key.trim()
                                == "gtk-application-prefer-dark-theme"
                                && matches!(val.trim(), "true" | "false" | "0" | "1"))),
                    "invalid GTK preference in snapshot"
                );
                ensure!(
                    v.is_empty() || v.ends_with('\n') || r.end == self.text.len(),
                    "unterminated GTK key would join a later edit"
                );
            } else {
                ensure!(color(v), "invalid stored color");
            }
            text.replace_range(r.clone(), v);
        }
        Ok(text)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;
    #[test]
    fn edits_only_owned_fields() {
        let p = super::super::profile::load(Path::new("/"), "harbor")
            .unwrap()
            .0;
        for (path, text) in FILES.into_iter().zip([
            include_str!("../../../../../configs/i3/config"),
            include_str!("../../../../../configs/i3status/config"),
            include_str!("../../../../../scripts/dmenu"),
            "[Settings]\ngtk-cursor-theme-size = 24\n",
            "[Settings]\ngtk-application-prefer-dark-theme=false\n[Other]\nx=1\n",
        ]) {
            let mut desired = Values::new();
            let original = format!("# leave #191714 alone\n{text}");
            let d = Document::read(path, original.clone(), &p, &mut desired).unwrap();
            let mut old = Values::new();
            d.capture(&mut old);
            let new = d.render(&desired).unwrap();
            assert_ne!(new, original);
            assert!(new.starts_with("# leave #191714 alone"));
            let d = Document::read(path, new, &p, &mut Values::new()).unwrap();
            assert_eq!(d.render(&old).unwrap(), original);
        }
    }
}
