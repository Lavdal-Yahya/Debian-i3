//! Palette lifecycle and recovery.
mod desktop;
mod document;
mod picker;
mod profile;
#[path = "../../../atomic.rs"]
mod storage;

use anyhow::{bail, ensure, Context, Result};
use desktop::{validate_i3, Desktop};
use document::Values;
use rustix::fs::{flock, FlockOperation, OFlags};
use serde::{Deserialize, Serialize};
use std::{
    env,
    fs::{self, File, OpenOptions},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::Path,
};

const STATE: &str = ".local/state/magicbook/palette.json";

#[derive(Serialize, Deserialize, Clone)]
struct State {
    display: String,
    baseline: Values,
    name: String,
    active: Values,
    pending: Option<Values>,
}

impl State {
    fn verify(&self, values: &Values) -> Result<()> {
        ensure!(
            env::var("DISPLAY")? == self.display,
            "palette belongs to a different display"
        );
        ensure!(
            self.active.keys().eq(values.keys()),
            "incompatible palette state"
        );
        for (k, v) in values {
            let recovering = self
                .pending
                .as_ref()
                .is_some_and(|to| to.get(k) == Some(v) || self.baseline.get(k) == Some(v));
            ensure!(
                self.active.get(k) == Some(v) || recovering,
                "independent edit to {k}, refusing to overwrite it"
            );
        }
        Ok(())
    }
}

fn read_state(home: &Path) -> Result<Option<State>> {
    let path = home.join(STATE);
    let meta = match path.symlink_metadata() {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        other => other?,
    };
    ensure!(
        meta.is_file()
            && meta.nlink() == 1
            && meta.uid() == rustix::process::getuid().as_raw()
            && path.canonicalize()? == path
            && meta.len() < 131072,
        "unsafe palette state"
    );
    Ok(Some(serde_json::from_slice(&fs::read(path)?)?))
}

fn save(path: &Path, state: Option<&State>) -> Result<()> {
    match state {
        Some(s) => storage::atomic(path, &serde_json::to_vec(s)?, 0o600)?,
        None => {
            fs::remove_file(path)?;
            File::open(path.parent().unwrap())?.sync_all()?;
        }
    }
    Ok(())
}

// Check each existing ancestor before creating a child. Never populate a
// redirected cache/state tree, even if the final directory is missing.
fn ensure_directory(home: &Path, relative: &Path) -> Result<()> {
    let mut path = home.to_path_buf();
    for part in relative.components() {
        ensure!(
            matches!(part, std::path::Component::Normal(_)),
            "invalid state path"
        );
        path.push(part);
        if let Err(err) = fs::create_dir(&path) {
            if err.kind() != std::io::ErrorKind::AlreadyExists {
                return Err(err.into());
            }
        }
        ensure!(
            path.symlink_metadata()?.is_dir(),
            "redirected theme directory"
        );
    }
    Ok(())
}

fn lock(home: &Path) -> Result<File> {
    let dir = home.join(".cache/magicbook-theme");
    ensure_directory(home, Path::new(".cache/magicbook-theme"))?;
    ensure!(dir.canonicalize()? == dir, "redirected lock directory");
    let file = OpenOptions::new()
        .create(true)
        .append(true)
        .mode(0o600)
        .custom_flags((OFlags::NOFOLLOW | OFlags::NONBLOCK).bits() as i32)
        .open(dir.join("lock"))?;
    let meta = file.metadata()?;
    ensure!(
        meta.is_file() && meta.nlink() == 1 && meta.uid() == rustix::process::getuid().as_raw(),
        "invalid lock file"
    );
    flock(&file, FlockOperation::NonBlockingLockExclusive)
        .context("another desktop change is in progress")?;
    Ok(file)
}

fn transition(home: &Path, name: &str, apply: bool) -> Result<()> {
    if let Some(dir) = env::var_os("XDG_CONFIG_HOME").filter(|v| !v.is_empty()) {
        ensure!(
            Path::new(&dir) == home.join(".config"),
            "this profile requires the default XDG configuration directory"
        );
    }
    let restore = name == "restore";
    let (p, _) = profile::load(home, if restore { "muted-gold" } else { name })?;
    let _lock = if apply { Some(lock(home)?) } else { None };
    let previous = read_state(home)?;
    if restore && previous.is_none() {
        println!("No palette snapshot to restore.");
        return Ok(());
    }
    let desktop = Desktop::capture(home, &p)?;
    let recovering = previous.as_ref().is_some_and(|s| s.pending.is_some());
    if let Some(old) = &previous {
        ensure!(
            !recovering || restore,
            "interrupted change, run magicbook theme restore palette"
        );
        old.verify(&desktop.current)?;
    }
    let target = if restore {
        &previous.as_ref().unwrap().baseline
    } else {
        &desktop.desired
    };
    let files = desktop.plan(target)?;
    if !restore {
        profile::summary(name, &p);
    }
    if !apply {
        desktop.verify_session(home, recovering)?;
        desktop.preview(target);
        println!("Preview only. No settings changed.");
        return Ok(());
    }
    if &desktop.current == target && !restore {
        println!("Already matches. No changes.");
        return Ok(());
    }
    desktop.verify_session(home, recovering)?;
    let path = home.join(STATE);
    let dir = path.parent().unwrap();
    ensure_directory(home, dir.strip_prefix(home)?)?;
    ensure!(dir.canonicalize()? == dir, "redirected state directory");
    validate_i3(dir, &files[0])?;
    let mut journal = previous.clone().unwrap_or(State {
        display: env::var("DISPLAY")?,
        baseline: desktop.current.clone(),
        active: desktop.current.clone(),
        name: "original".into(),
        pending: None,
    });
    // Keep the original pending values during recovery, so a second interruption
    // can still be reconciled with the pre-switch and baseline values.
    if !recovering {
        journal.pending = Some(target.clone());
    }
    save(&path, Some(&journal))?;
    if let Err(err) = desktop.commit(home, &files, target) {
        let rollback = (|| -> Result<()> {
            let actual = Desktop::capture(home, &p)?;
            journal.verify(&actual.current)?;
            actual.verify_session(home, true)?;
            let old_files = actual.plan(&desktop.current)?;
            validate_i3(dir, &old_files[0])?;
            actual.commit(home, &old_files, &desktop.current)?;
            save(&path, previous.as_ref())
        })();
        match rollback {
            Ok(()) => bail!("{err:#}. Previous palette restored"),
            Err(rollback) => bail!(
                "{err:#}. Rollback incomplete: {rollback:#}. Review the conflict and run magicbook theme restore palette"
            ),
        }
    }
    if restore {
        save(&path, None)?;
        println!("Restored the original palette.");
    } else {
        journal.active = target.clone();
        journal.name = name.to_owned();
        journal.pending = None;
        save(&path, Some(&journal))?;
        println!("Applied {name}. To revert, run magicbook theme restore palette.");
    }
    println!("i3 reloaded. Restart GTK applications that retain their old appearance.");
    Ok(())
}

pub fn status(home: &Path) -> Result<()> {
    match read_state(home)? {
        Some(state) => {
            println!("Palette {}. Original settings saved.", state.name);
            if state.pending.is_some() {
                bail!("interrupted palette change, run magicbook theme restore palette")
            }
            let p = profile::load(home, "muted-gold")?.0;
            state.verify(&Desktop::capture(home, &p)?.current)?;
        }
        None => {
            let p = profile::load(home, "muted-gold")?.0;
            if Desktop::capture(home, &p).is_ok_and(|d| {
                d.current
                    .iter()
                    .all(|(k, v)| k.starts_with(".config/gtk-") || d.desired[k] == *v)
            }) {
                println!("Desktop and terminal colors match muted-gold. GTK preference unmanaged. No palette snapshot.");
            } else {
                println!("Using existing desktop settings. No palette snapshot.");
            }
        }
    }
    Ok(())
}

pub fn command(home: &Path, args: &[&str]) -> Result<()> {
    ensure!(
        home.canonicalize()? == home && !rustix::process::getuid().is_root(),
        "use a normal desktop account with a canonical HOME"
    );
    match args {
        ["status"] => status(home),
        ["list"] => profile::list(home),
        ["pick"] => picker::pick(home),
        ["export", name] => {
            println!("{}", profile::load(home, name)?.1.trim_end());
            Ok(())
        }
        ["preview", name] => transition(home, name, false),
        ["apply", "restore"] => bail!("use magicbook theme restore palette"),
        ["apply", name] => transition(home, name, true),
        ["restore", "palette"] | ["restore"] => transition(home, "restore", true),
        _ => bail!("{}", super::USAGE),
    }
}

/// Accept a palette difference only if every managed field still matches
/// the committed snapshot and undoing just those fields reproduces the build.
pub(crate) fn matches_palette(home: &Path, file: &str, text: &str, baseline: &str) -> bool {
    if !document::FILES.contains(&file) {
        return false;
    }
    let Ok(Some(state)) = read_state(home) else {
        return false;
    };
    if state.pending.is_some() {
        return false;
    }
    let Ok((profile, _)) = profile::load(home, "muted-gold") else {
        return false;
    };
    let Ok(doc) = document::Document::read(file, text.to_owned(), &profile, &mut Values::new())
    else {
        return false;
    };
    let mut actual = Values::new();
    doc.capture(&mut actual);
    actual.iter().all(|(k, v)| state.active.get(k) == Some(v))
        && doc.render(&state.baseline).is_ok_and(|s| s == baseline)
}

pub(crate) fn palette_summary(home: &Path) -> Result<Option<String>> {
    let Some(state) = read_state(home)? else {
        return Ok(None);
    };
    ensure!(
        state.pending.is_none() && profile::valid_name(&state.name),
        "invalid or interrupted palette"
    );
    Ok(Some(state.name))
}
