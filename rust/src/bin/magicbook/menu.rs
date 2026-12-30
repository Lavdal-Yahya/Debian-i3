//! One transient Dmenu process per screen. Only numeric input accepts free text.
use anyhow::{ensure, Context, Result};
use std::{
    io::Write,
    path::Path,
    process::{Command, Stdio},
};

fn run(home: &Path, prompt: &str, items: &[&str], colors: &[&str]) -> Result<Option<String>> {
    let path = home.join(".local/bin/dmenu");
    ensure!(
        path.is_file() && path.canonicalize()? == path,
        "expected local dmenu wrapper"
    );
    let mut cmd = Command::new(path);
    let rows = items.len().min(12).to_string();
    cmd.args(["-i", "-l", &rows, "-p", prompt]);
    cmd.args(colors);
    let mut child = cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
    let write = child
        .stdin
        .take()
        .unwrap()
        .write_all(items.join("\n").as_bytes());
    let output = child.wait_with_output()?;
    if output.status.code() == Some(1) {
        return Ok(None);
    }
    write?;
    ensure!(output.status.success(), "dmenu failed");
    let raw = String::from_utf8(output.stdout)?;
    let choice = raw.strip_suffix('\n').unwrap_or(&raw);
    // Dmenu can emit more than one row via Ctrl+Enter.
    ensure!(
        !choice.contains(['\n', '\r', '\0']),
        "Choose one menu item at a time"
    );
    Ok(Some(choice.to_owned()))
}

pub fn choose<'a>(
    home: &Path,
    prompt: &str,
    items: &[&'a str],
    colors: &[&str],
) -> Result<Option<&'a str>> {
    let Some(choice) = run(home, prompt, items, colors)? else {
        return Ok(None);
    };
    Ok(items.iter().copied().find(|item| *item == choice))
}

pub fn percentage(home: &Path, prompt: &str, min: u8) -> Result<Option<u8>> {
    let Some(text) = run(home, prompt, &[], &[])? else {
        return Ok(None);
    };
    if text.is_empty() {
        return Ok(None);
    }
    crate::system::percent(&text, min)
        .map(Some)
        .with_context(|| format!("Enter a whole number from {min} to 100"))
}

pub fn message(home: &Path, title: &str, text: &str) -> Result<()> {
    let rows: Vec<_> = text
        .lines()
        .filter(|line| !line.trim().is_empty())
        .collect();
    choose(home, title, &rows, &[])?;
    Ok(())
}
