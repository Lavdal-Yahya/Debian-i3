use super::{
    document::{Document, Values, FILES},
    profile::{color, Profile},
    storage::atomic,
};
use anyhow::{ensure, Context, Result};
use std::{
    fs,
    os::unix::fs::{MetadataExt, PermissionsExt},
    path::Path,
    process::Command,
};

const TERM: &str = "xfce4-terminal";
const PROPS: [&str; 7] = [
    "/color-background",
    "/color-foreground",
    "/color-cursor",
    "/color-cursor-foreground",
    "/color-selection",
    "/color-selection-background",
    "/color-palette",
];

fn run(program: &str, args: &[&str]) -> Result<String> {
    let out = Command::new("/usr/bin/timeout")
        .args(["-k", "1", "5", program])
        .args(args)
        .env("LC_ALL", "C")
        .output()
        .with_context(|| format!("running {program}"))?;
    ensure!(out.status.success(), "{program} failed ({})", out.status);
    Ok(String::from_utf8(out.stdout)?)
}

fn xfconf(args: &[&str]) -> Result<String> {
    let mut cmd = vec!["-c", TERM];
    cmd.extend_from_slice(args);
    run("/usr/bin/xfconf-query", &cmd)
}

fn terminal() -> Result<Values> {
    let output = xfconf(&["-lv"])?;
    let get = |prop: &str| -> Result<&str> {
        output
            .lines()
            .filter_map(|line| line.split_once(char::is_whitespace))
            .find(|(k, _)| *k == prop)
            .map(|(_, v)| v.trim())
            .with_context(|| format!("missing Xfconf {prop}"))
    };
    for prop in [
        "/color-use-theme",
        "/color-cursor-use-default",
        "/color-selection-use-default",
    ] {
        ensure!(
            get(prop)? == "false",
            "Xfce Terminal overrides {prop}, use explicit colors first"
        );
    }
    let mut values = Values::new();
    for prop in PROPS {
        let value = get(prop)?;
        validate_color(prop, value)?;
        values.insert(format!("{TERM} {prop}"), value.to_owned());
    }
    Ok(values)
}

fn validate_color(prop: &str, value: &str) -> Result<()> {
    let count = if prop == "/color-palette" { 16 } else { 1 };
    ensure!(
        value.split(';').count() == count && value.split(';').all(color),
        "invalid terminal value for {prop}"
    );
    Ok(())
}

fn read(path: &Path) -> Result<(String, u32)> {
    let meta = path.symlink_metadata()?;
    ensure!(
        meta.is_file()
            && meta.nlink() == 1
            && meta.uid() == rustix::process::getuid().as_raw()
            && path.canonicalize()? == path
            && meta.len() <= 1048576,
        "expected an owned regular file at {}",
        path.display()
    );
    Ok((fs::read_to_string(path)?, meta.permissions().mode()))
}

pub struct Desktop {
    docs: Vec<(Document, u32)>,
    pub current: Values,
    pub desired: Values,
}

impl Desktop {
    pub fn capture(home: &Path, p: &Profile) -> Result<Self> {
        let mut docs = vec![];
        let mut current = Values::new();
        let mut desired = Values::new();
        for file in FILES {
            let (text, mode) = read(&home.join(file)).with_context(|| format!("reading {file}"))?;
            let d = Document::read(file, text, p, &mut desired)
                .with_context(|| format!("parsing {file}"))?;
            d.capture(&mut current);
            docs.push((d, mode));
        }
        current.extend(terminal()?);
        let palette = p.ansi.join(";");
        for (prop, v) in PROPS.into_iter().zip([
            &p.background,
            &p.foreground,
            &p.foreground,
            &p.background,
            &p.background,
            &p.accent,
            &palette,
        ]) {
            desired.insert(format!("{TERM} {prop}"), v.clone());
        }
        Ok(Self {
            docs,
            current,
            desired,
        })
    }

    pub fn plan(&self, target: &Values) -> Result<Vec<String>> {
        ensure!(
            self.current.keys().eq(target.keys()),
            "incompatible palette snapshot"
        );
        for prop in PROPS {
            validate_color(prop, &target[&format!("{TERM} {prop}")])?;
        }
        self.docs.iter().map(|(d, _)| d.render(target)).collect()
    }

    pub fn preview(&self, target: &Values) {
        for file in FILES.into_iter().chain([TERM]) {
            let changes: Vec<_> = self
                .current
                .iter()
                .filter(|(key, v)| key.starts_with(&format!("{file} ")) && target[*key] != **v)
                .collect();
            if changes.is_empty() {
                continue;
            }
            println!("\n{file}");
            for (k, old) in changes {
                let display = |s: &str| {
                    if s.is_empty() {
                        "(unset)".to_owned()
                    } else {
                        s.trim().to_owned()
                    }
                };
                let label = &k[file.len() + 1..];
                if label == "/color-palette" {
                    for (idx, (a, b)) in old.split(';').zip(target[k].split(';')).enumerate() {
                        if a != b {
                            println!("  ANSI {idx:02}  {a} -> {b}");
                        }
                    }
                } else if label == "gtk-application-prefer-dark-theme" {
                    let mode = |s: &str| match s.trim().split_once('=').map(|(_, v)| v.trim()) {
                        Some("1" | "true") => "dark",
                        Some(_) => "light",
                        None => "system default",
                    };
                    println!("  GTK preference  {} -> {}", mode(old), mode(&target[k]));
                } else {
                    println!("  {label}  {} -> {}", display(old), display(&target[k]));
                }
            }
        }
        if &self.current == target {
            println!("Already matches. No changes.");
        } else {
            println!("\nApplying this palette will reload i3. Some GTK apps need a restart.");
        }
    }

    // Check the running WM, including any unsaved-on-screen config drift.
    pub fn verify_session(&self, home: &Path, pending: bool) -> Result<()> {
        let version: serde_json::Value =
            serde_json::from_str(&run("/usr/bin/i3-msg", &["-r", "-t", "get_version"])?)?;
        ensure!(
            version["loaded_config_file_name"].as_str() == home.join(FILES[0]).to_str(),
            "i3 is using a different configuration"
        );
        let config = &self.docs[0].0.text;
        ensure!(
            !config
                .lines()
                .any(|l| matches!(l.split_whitespace().next(), Some("exec_always" | "include"))),
            "automatic reload refused for include or exec_always"
        );
        if !pending {
            verify_loaded(config)?;
        }
        Ok(())
    }

    pub fn commit(&self, home: &Path, files: &[String], target: &Values) -> Result<()> {
        for ((name, (doc, mode)), new) in FILES.into_iter().zip(&self.docs).zip(files) {
            if &doc.text == new {
                continue;
            }
            let path = home.join(name);
            ensure!(
                read(&path)? == (doc.text.clone(), *mode),
                "{name} changed during operation"
            );
            atomic(&path, new.as_bytes(), *mode)?;
        }
        for prop in PROPS {
            let k = format!("{TERM} {prop}");
            if self.current[&k] == target[&k] {
                continue;
            }
            ensure!(
                xfconf(&["-p", prop])?.trim() == self.current[&k],
                "terminal changed during operation"
            );
            xfconf(&["-p", prop, "-s", &target[&k]])?;
        }
        for (path, new) in FILES.into_iter().zip(files) {
            ensure!(
                read(&home.join(path))?.0 == *new,
                "{path} changed before reload"
            );
        }
        for (k, v) in terminal()? {
            ensure!(target[&k] == v, "terminal verification failed for {k}");
        }
        let result: serde_json::Value =
            serde_json::from_str(&run("/usr/bin/i3-msg", &["-r", "reload"])?)?;
        ensure!(result[0]["success"] == true, "i3 reload was rejected");
        verify_loaded(&files[0])
    }
}

fn verify_loaded(config: &str) -> Result<()> {
    let loaded: serde_json::Value =
        serde_json::from_str(&run("/usr/bin/i3-msg", &["-r", "-t", "get_config"])?)?;
    ensure!(
        loaded["config"].as_str() == Some(config),
        "running i3 configuration differs from disk, review changes before reloading"
    );
    Ok(())
}

pub fn validate_i3(dir: &Path, config: &str) -> Result<()> {
    use std::{io::Write, os::unix::fs::OpenOptionsExt};
    let tmp = dir.join(format!("check-{}.conf", std::process::id()));
    let mut file = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(0o600)
        .open(&tmp)?;
    let result = (|| -> Result<()> {
        file.write_all(config.as_bytes())?;
        let out = Command::new("/usr/bin/timeout")
            .args(["-k", "1", "5", "/usr/bin/i3"])
            .arg("-C")
            .arg("-c")
            .arg(&tmp)
            .output()?;
        ensure!(
            out.status.success(),
            "generated i3 configuration failed validation"
        );
        Ok(())
    })();
    fs::remove_file(tmp)?;
    result
}
