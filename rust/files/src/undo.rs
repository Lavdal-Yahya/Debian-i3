//! One in-memory history per window. Never replace a file to undo an action.
use crate::transfer::{move_item, snapshot, Stamp, Tree};
use gtk::{gio, glib, prelude::*};
use std::{
    fs, io,
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
};

pub enum Step {
    Created(PathBuf, Tree),
    Moved {
        current: PathBuf,
        original: PathBuf,
        stamp: Stamp,
        info: Option<(PathBuf, Stamp)>,
    },
}

#[derive(Default)]
pub struct Undo {
    pub label: &'static str,
    pub steps: Vec<Step>,
}

impl Step {
    pub fn path(&self) -> &Path {
        match self {
            Self::Created(path, _) => path,
            Self::Moved { original, .. } => original,
        }
    }

    pub fn created(path: PathBuf) -> io::Result<Self> {
        let tree = snapshot(&path)?;
        Ok(Self::Created(path, tree))
    }

    pub fn moved(original: PathBuf, current: PathBuf) -> io::Result<Self> {
        let stamp = Stamp::read(&current)?;
        Ok(Self::Moved {
            current,
            original,
            stamp,
            info: None,
        })
    }

    pub fn trash(original: PathBuf) -> io::Result<Self> {
        let stamp = Stamp::read(&original)?;
        let roots = trash_roots(&original)?;
        gio::File::for_path(&original)
            .trash(gio::Cancellable::NONE)
            .map_err(io::Error::other)?;
        // GIO chooses the on-disk name, including any collision suffix.
        // Never infer it from a basename or restore a different trash entry.
        let mut found = None;
        for root in roots {
            let Ok(files) = fs::read_dir(root.join("files")) else {
                continue;
            };
            for entry in files.flatten() {
                let current = entry.path();
                if Stamp::read(&current).ok().as_ref() != Some(&stamp) {
                    continue;
                }
                let mut name = entry.file_name();
                name.push(".trashinfo");
                let info = root.join("info").join(name);
                let Ok(token) = Stamp::read(&info) else {
                    continue;
                };
                if found.is_some() {
                    return Err(io::Error::other(
                        "Item is in Trash. Restore it manually because its identity is ambiguous.",
                    ));
                }
                found = Some((current, info, token));
            }
        }
        let (current, info, token) = found.ok_or_else(|| {
            io::Error::other("Item is in Trash. Use the desktop Trash to restore this item.")
        })?;
        Ok(Self::Moved {
            current,
            original,
            stamp,
            info: Some((info, token)),
        })
    }

    pub fn apply(&self, touched: &mut Vec<PathBuf>) -> io::Result<()> {
        let changed = || {
            io::Error::other(
                "The item has changed since this action. Undo stopped to protect your files.",
            )
        };
        match self {
            Self::Created(path, tree) => {
                if snapshot(path)? != *tree {
                    return Err(changed());
                }
                gio::File::for_path(path)
                    .trash(gio::Cancellable::NONE)
                    .map_err(io::Error::other)?;
                touched.push(path.clone());
            }
            Self::Moved {
                current,
                original,
                stamp,
                info,
            } => {
                if Stamp::read(current)? != *stamp {
                    return Err(changed());
                }
                if let Some((path, token)) = info {
                    if Stamp::read(path)? != *token {
                        return Err(changed());
                    }
                }
                move_item(current, original)?;
                if let Some((path, token)) = info {
                    if Stamp::read(path).ok().as_ref() == Some(token) {
                        let _ = fs::remove_file(path);
                    }
                }
                touched.extend([current.clone(), original.clone()]);
            }
        }
        Ok(())
    }
}

fn trash_roots(path: &Path) -> io::Result<Vec<PathBuf>> {
    let mut roots = vec![glib::user_data_dir().join("Trash")];
    let mut top = path
        .parent()
        .ok_or_else(|| io::Error::other("Cannot trash a root"))?
        .canonicalize()?;
    let dev = top.metadata()?.dev();
    while let Some(parent) = top.parent() {
        if parent.metadata()?.dev() != dev {
            break;
        }
        top = parent.to_owned();
    }
    // SAFETY: geteuid has no preconditions.
    let uid = unsafe { libc::geteuid() };
    roots.push(top.join(".Trash").join(uid.to_string()));
    roots.push(top.join(format!(".Trash-{uid}")));
    roots.sort();
    roots.dedup();
    Ok(roots)
}
