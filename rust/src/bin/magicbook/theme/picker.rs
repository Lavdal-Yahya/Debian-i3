//! Use the desktop's own dmenu for a transient palette chooser and color sample.
use super::{profile, read_state, transition};
use crate::menu;
use anyhow::Result;
use std::path::Path;

pub fn pick(home: &Path) -> Result<()> {
    let mut names = profile::names(home)?;
    if read_state(home)?.is_some() {
        names.push("restore".into());
    }
    let labels: Vec<_> = names.iter().map(|name| profile::label(name)).collect();
    let Some(choice) = menu::choose(home, "Palette", &labels, &[])? else {
        return Ok(());
    };
    let Some(name) = names.iter().find(|name| profile::label(name) == choice) else {
        return Ok(());
    };
    let p = if name == "restore" {
        None
    } else {
        Some(profile::load(home, name)?.0)
    };
    let apply = if p.is_some() {
        format!("Apply {choice}")
    } else {
        "Restore original colors".into()
    };
    let mut colors: Vec<&str> = Vec::new();
    if let Some(p) = &p {
        colors = vec![
            "-nb",
            &p.background,
            "-nf",
            &p.foreground,
            "-sb",
            &p.accent,
            "-sf",
            &p.background,
        ];
    }
    if menu::choose(home, "Desktop colors", &["Cancel", &apply], &colors)? == Some(&apply) {
        transition(home, name, true)?;
    }
    Ok(())
}
