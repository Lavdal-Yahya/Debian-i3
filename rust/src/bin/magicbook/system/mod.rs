//! A one-shot report. Command output is parsed into allowlisted fields only.
mod actions;
mod charge;
pub(crate) use actions::percent;
mod drift;
pub(crate) use drift::helper;
pub(crate) mod host;
mod session;
use serde_json::{json, Value};
use std::{path::Path, process::ExitCode};

#[derive(Default)]
pub struct Report {
    rows: Vec<Value>,
    errors: usize,
    warnings: usize,
}

impl Report {
    pub fn add(
        &mut self,
        section: &str,
        key: &str,
        level: &str,
        detail: impl AsRef<str>,
        data: Value,
    ) {
        self.errors += usize::from(level == "fail");
        self.warnings += usize::from(level == "warn");
        self.rows.push(
            json!({"section":section,"key":key,"level":level,"detail":detail.as_ref(),"data":data}),
        );
    }
    pub fn note(&mut self, key: &str, level: &str, detail: impl AsRef<str>) {
        self.add("profile", key, level, detail, Value::Null);
    }
    fn unavailable(&mut self, section: &str, key: &str) {
        self.add(section, key, "warn", "unavailable", Value::Null);
    }
    fn print(&self, command: &str, machine: bool) {
        if machine {
            println!(
                "{}",
                json!({"schema":1,"command":command,"errors":self.errors,"warnings":self.warnings,"items":self.rows})
            );
            return;
        }
        let mut section = "";
        for row in &self.rows {
            let group = row["section"].as_str().unwrap();
            let level = row["level"].as_str().unwrap();
            if command == "doctor" && level != "warn" && level != "fail" {
                continue;
            }
            if group != section && command != "check" {
                section = group;
                println!("\n{}", group.to_ascii_uppercase());
            }
            let key = row["key"].as_str().unwrap();
            let msg = row["detail"].as_str().unwrap();
            if group == "profile" {
                println!("{:<5} {msg}", level.to_uppercase());
            } else {
                println!("{:<5} {key:<22} {msg}", level.to_uppercase());
            }
        }
        if command == "check" {
            println!(
                "Checked {} profile files. {} error(s).",
                super::MANIFEST.lines().count(),
                self.errors
            );
        } else {
            println!(
                "\n{} results, {} warning(s), {} error(s).",
                self.rows.len(),
                self.warnings,
                self.errors
            );
        }
    }
}

pub fn dispatch(home: &Path, args: &[&str]) -> Option<ExitCode> {
    let (&first, _) = args.split_first()?;
    if matches!(first, "brightness" | "audio" | "display" | "awake") {
        return Some(actions::dispatch(home, args));
    }
    if !matches!(first, "check" | "status" | "doctor" | "drift") {
        return None;
    }
    let (args, machine) = match args {
        [rest @ .., "--json"] => (rest, true),
        _ => (args, false),
    };
    let section = match args {
        [_] => "",
        ["status", s @ ("system" | "storage" | "power" | "services" | "display" | "network" | "audio"
        | "desktop")] => *s,
        _ => {
            eprintln!("{}", super::USAGE);
            return Some(ExitCode::from(2));
        }
    };
    let mut report = Report::default();
    if matches!(first, "doctor" | "check") {
        super::check(home, &mut report);
    }
    if matches!(first, "doctor" | "drift") {
        drift::inspect(home, &mut report);
    }
    if matches!(first, "doctor" | "status") {
        let show = |name: &str| section.is_empty() || section == name;
        if show("system") {
            host::system(&mut report);
        }
        if show("storage") {
            host::storage(&mut report);
        }
        if show("power") {
            host::power(&mut report);
        }
        let counts = if show("desktop") || show("audio") {
            session::counts(home)
        } else {
            Default::default()
        };
        if show("desktop") {
            session::desktop(home, &counts, &mut report);
        }
        if show("display") {
            session::display(home, &mut report);
        }
        if show("services") {
            session::services(&mut report);
        }
        if show("network") {
            session::network(&mut report);
        }
        if show("audio") {
            session::audio(&counts, &mut report);
        }
    }
    report.print(first, machine);
    Some(if report.errors == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    })
}
