//! Blocking local operations. Never merge trees, replace a destination, or
//! substitute permanent deletion if the desktop trash service is unavailable.
use crate::{
    transfer::move_item,
    undo::{Step, Undo},
};
use std::{
    ffi::CString,
    fs, io,
    os::unix::{
        ffi::OsStrExt,
        fs::{symlink, DirBuilderExt, OpenOptionsExt, PermissionsExt},
    },
    path::{Path, PathBuf},
};

pub enum Job {
    Undo(Undo),
    Create(PathBuf, bool),
    Rename(PathBuf, PathBuf),
    Transfer(Vec<PathBuf>, PathBuf, bool),
    Trash(Vec<PathBuf>),
    Duplicate(Vec<PathBuf>),
}

pub fn valid_name(name: &str) -> bool {
    !matches!(name, "" | "." | "..") && !name.contains(['/', '\0'])
}

pub fn rename(source: &Path, dest: &Path) -> io::Result<()> {
    let from = CString::new(source.as_os_str().as_bytes())?;
    let to = CString::new(dest.as_os_str().as_bytes())?;
    // SAFETY: both C strings live through the syscall. NOREPLACE makes
    // collision checking atomic, even with another writer in the directory.
    if unsafe {
        libc::renameat2(
            libc::AT_FDCWD,
            from.as_ptr(),
            libc::AT_FDCWD,
            to.as_ptr(),
            libc::RENAME_NOREPLACE,
        )
    } == 0
    {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

fn copy_tree(src: &Path, dst: &Path, depth: usize) -> io::Result<()> {
    if depth > 128 {
        return Err(io::Error::other("Folder nesting limit reached"));
    }
    let meta = src.symlink_metadata()?;
    if meta.is_symlink() {
        return symlink(fs::read_link(src)?, dst);
    }
    if meta.is_dir() {
        if depth == 0
            && dst
                .parent()
                .unwrap()
                .canonicalize()?
                .starts_with(src.canonicalize()?)
        {
            return Err(io::Error::other("Cannot copy a folder into itself"));
        }
        fs::DirBuilder::new().mode(0o700).create(dst)?;
        for entry in fs::read_dir(src)? {
            let entry = entry?;
            copy_tree(&entry.path(), &dst.join(entry.file_name()), depth + 1)?;
        }
        return Ok(());
    }
    if !meta.is_file() {
        return Err(io::Error::other("Cannot copy a special file"));
    }
    let mut input = fs::File::options()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(src)?;
    let meta = input.metadata()?;
    if !meta.is_file() {
        return Err(io::Error::other("Source changed during copy"));
    }
    let mut output = fs::File::options()
        .write(true)
        .create_new(true)
        .mode(meta.permissions().mode() & 0o777)
        .open(dst)?;
    io::copy(&mut input, &mut output)?;
    output.sync_all()
}

#[derive(Default)]
pub struct Outcome {
    pub touched: Vec<PathBuf>,
    pub undo: Undo,
    pub error: Option<String>,
}

impl Job {
    pub fn run(self) -> Outcome {
        let mut out = Outcome::default();
        if let Err(e) = self.execute(&mut out) {
            out.error = Some(format!(
                "{e}\nEarlier changes or partial copies may remain."
            ));
        }
        out
    }

    fn execute(self, out: &mut Outcome) -> io::Result<()> {
        out.undo.label = match &self {
            Self::Create(_, true) => "New folder",
            Self::Create(_, false) => "New file",
            Self::Rename(..) => "Rename",
            Self::Transfer(_, _, true) => "Move",
            Self::Transfer(_, _, false) => "Copy",
            Self::Duplicate(_) => "Duplicate",
            Self::Trash(_) => "Move to Trash",
            Self::Undo(_) => "Undo",
        };
        match self {
            Self::Undo(undo) => {
                out.undo = undo;
                while let Some(step) = out.undo.steps.last() {
                    step.apply(&mut out.touched).map_err(|e| {
                        io::Error::other(format!(
                            "Could not undo {} at {}. {e}",
                            out.undo.label,
                            step.path().display()
                        ))
                    })?;
                    out.undo.steps.pop();
                }
            }
            Self::Create(p, folder) => {
                let result = if folder {
                    fs::create_dir(&p)
                } else {
                    fs::File::create_new(&p).map(drop)
                };
                result?;
                out.touched.push(p.clone());
                out.undo.steps.push(Step::created(p)?);
            }
            Self::Rename(src, dst) => {
                rename(&src, &dst)?;
                out.touched.extend([src.clone(), dst.clone()]);
                out.undo.steps.push(Step::moved(src, dst)?);
            }
            Self::Transfer(paths, dir, moving) => {
                for src in paths {
                    let dst = dir
                        .join(src.file_name().ok_or_else(|| {
                            io::Error::other("Cannot transfer a filesystem root")
                        })?);
                    let step = if moving {
                        move_item(&src, &dst)?;
                        out.touched.push(src.clone());
                        Step::moved(src, dst.clone())?
                    } else {
                        copy_tree(&src, &dst, 0)?;
                        Step::created(dst.clone())?
                    };
                    out.touched.push(dst);
                    out.undo.steps.push(step);
                }
            }
            Self::Duplicate(paths) => {
                for src in paths {
                    let regular = src.symlink_metadata()?.is_file();
                    let mut n = 1;
                    let dst = loop {
                        let mut name = if regular {
                            src.file_stem()
                        } else {
                            src.file_name()
                        }
                        .ok_or_else(|| io::Error::other("Missing filename"))?
                        .to_owned();
                        name.push(if n == 1 {
                            " (copy)".to_owned()
                        } else {
                            format!(" (copy {n})")
                        });
                        if regular {
                            if let Some(ext) = src.extension() {
                                name.push(".");
                                name.push(ext);
                            }
                        }
                        let dst = src.with_file_name(name);
                        if dst.symlink_metadata().is_err() {
                            break dst;
                        }
                        n += 1;
                    };
                    copy_tree(&src, &dst, 0)?;
                    out.touched.push(dst.clone());
                    out.undo.steps.push(Step::created(dst)?);
                }
            }
            Self::Trash(paths) => {
                for src in paths {
                    out.touched.push(src.clone());
                    out.undo.steps.push(Step::trash(src)?);
                }
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn names() {
        for bad in ["", ".", "..", "/", "../test", "bad\0name", "a/b"] {
            assert!(!valid_name(bad));
        }
        assert!(valid_name(".hidden folder"));
    }

    #[test]
    fn transfers_do_not_clobber_or_follow_links() {
        let dir = std::env::temp_dir().join(format!("magicbook-files-test-{}", std::process::id()));
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        let src = dir.join("source");
        let dst = dir.join("dest");
        fs::create_dir(&src).unwrap();
        fs::create_dir(&dst).unwrap();
        fs::write(src.join("one"), b"original").unwrap();
        symlink("..", src.join("loop")).unwrap();
        assert!(copy_tree(&src, &src.join("nested"), 0).is_err());
        assert!(Job::Transfer(vec![src.clone()], dst.clone(), false)
            .run()
            .error
            .is_none());
        assert_eq!(
            fs::read_link(dst.join("source/loop")).unwrap(),
            Path::new("..")
        );
        fs::write(src.join("one"), b"changed").unwrap();
        let other = dst.join("source/one");
        assert!(rename(&src.join("one"), &other).is_err());
        assert!(copy_tree(&src.join("one"), &other, 0).is_err());
        assert!(Job::Create(other.clone(), false).run().error.is_some());
        assert_eq!(fs::read(other).unwrap(), b"original");
        assert_eq!(fs::read(src.join("one")).unwrap(), b"changed");
        fs::remove_dir_all(dir).unwrap();
    }
}
