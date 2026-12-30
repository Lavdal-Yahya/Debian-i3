//! Cross-device moves. Publish a verified private copy before touching the source.
use super::operations::rename;
use std::{
    collections::BTreeMap,
    fs,
    io::{self, Read},
    os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
    process::Command,
};

#[derive(Debug, PartialEq, Eq, Clone)]
pub struct Stamp {
    dev: u64,
    ino: u64,
    mode: u32,
    owner: (u32, u32),
    size: u64,
    modified: (i64, i64),
}

impl Stamp {
    pub fn read(p: &Path) -> io::Result<Self> {
        let m = p.symlink_metadata()?;
        Ok(Self {
            dev: m.dev(),
            ino: m.ino(),
            mode: m.mode(),
            owner: (m.uid(), m.gid()),
            // Undoing a nested operation can change a directory's timestamps.
            // The manifest below records its actual children instead.
            size: if m.is_dir() { 0 } else { m.len() },
            modified: if m.is_dir() {
                (0, 0)
            } else {
                (m.mtime(), m.mtime_nsec())
            },
        })
    }
    fn dir(&self) -> bool {
        self.mode & libc::S_IFMT == libc::S_IFDIR
    }
    fn regular(&self) -> bool {
        self.mode & libc::S_IFMT == libc::S_IFREG
    }
}

pub type Tree = BTreeMap<PathBuf, Stamp>;

pub fn snapshot(root: &Path) -> io::Result<Tree> {
    fn visit(root: &Path, name: PathBuf, tree: &mut Tree, depth: usize) -> io::Result<()> {
        if depth > 128 {
            return Err(io::Error::other("Folder nesting limit reached"));
        }
        let path = if depth == 0 {
            root.to_owned()
        } else {
            root.join(&name)
        };
        let stamp = Stamp::read(&path)?;
        if !stamp.dir() && !stamp.regular() && stamp.mode & libc::S_IFMT != libc::S_IFLNK {
            return Err(io::Error::other("Special files cannot be transferred"));
        }
        if depth > 0 && tree[Path::new("")].dev != stamp.dev {
            return Err(io::Error::other("Folder contains a mounted filesystem"));
        }
        let dir = stamp.dir();
        tree.insert(name.clone(), stamp);
        if dir {
            for entry in fs::read_dir(path)? {
                visit(root, name.join(entry?.file_name()), tree, depth + 1)?;
            }
        }
        Ok(())
    }
    let mut tree = Tree::new();
    visit(root, PathBuf::new(), &mut tree, 0)?;
    Ok(tree)
}

fn at(root: &Path, name: &Path) -> PathBuf {
    if name.as_os_str().is_empty() {
        root.to_owned()
    } else {
        root.join(name)
    }
}

fn open(p: &Path) -> io::Result<fs::File> {
    fs::File::options()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(p)
}

fn verify(src: &Path, dst: &Path, before: &Tree) -> io::Result<Tree> {
    let copied = snapshot(dst)?;
    if !before.keys().eq(copied.keys()) {
        return Err(io::Error::other("Copy is incomplete"));
    }
    let (mut a, mut b) = (vec![0u8; 128 * 1024], vec![0u8; 128 * 1024]);
    for (name, stamp) in before.iter().rev() {
        let (left, right) = (at(src, name), at(dst, name));
        let saved = &copied[name];
        if saved.mode != stamp.mode || saved.size != stamp.size || saved.owner != stamp.owner {
            return Err(io::Error::other(
                "Destination cannot reproduce file type, size, ownership or permissions",
            ));
        }
        if stamp.regular() {
            let (mut input, mut output) = (open(&left)?, open(&right)?);
            output.sync_all()?;
            loop {
                let n = input.read(&mut a)?;
                if n == 0 {
                    break;
                }
                output.read_exact(&mut b[..n])?;
                if a[..n] != b[..n] {
                    return Err(io::Error::other("Contents differ after copy"));
                }
            }
        } else if stamp.dir() {
            open(&right)?.sync_all()?;
        } else if fs::read_link(left)? != fs::read_link(right)? {
            return Err(io::Error::other("Symbolic link target changed"));
        }
    }
    if snapshot(src)? != *before || snapshot(dst)? != copied {
        return Err(io::Error::other("Files changed during verification"));
    }
    Ok(copied)
}

fn remove_verified(src: &Path, dst: &Path, before: &Tree, copied: &Tree) -> io::Result<()> {
    // Never recursively delete a directory. A new child blocks its removal.
    for (name, expected) in before.iter().rev() {
        let from = at(src, name);
        if Stamp::read(&from)? != *expected || Stamp::read(&at(dst, name))? != copied[name] {
            return Err(io::Error::other("A file changed before source cleanup"));
        }
        if expected.dir() {
            fs::remove_dir(from)?;
        } else {
            fs::remove_file(from)?;
        }
    }
    Ok(())
}

pub fn move_item(src: &Path, dst: &Path) -> io::Result<()> {
    match rename(src, dst) {
        Err(e) if e.raw_os_error() == Some(libc::EXDEV) => (),
        result => return result,
    }
    let parent = dst
        .parent()
        .ok_or_else(|| io::Error::other("Missing destination folder"))?;
    if dst.symlink_metadata().is_ok() {
        return Err(io::ErrorKind::AlreadyExists.into());
    }
    if src.symlink_metadata()?.is_dir() && parent.canonicalize()?.starts_with(src.canonicalize()?) {
        return Err(io::Error::other("Cannot move a folder into itself"));
    }
    let original = snapshot(src)?;
    let staging = parent.join(format!(
        ".magicbook-move-{}",
        gtk::glib::uuid_string_random()
    ));
    fs::DirBuilder::new().mode(0o700).create(&staging)?;
    let temp = staging.join("payload");
    let prepare = || {
        // Coreutils preserves timestamps, hard links and symlinks without following
        // them. Use a private empty destination and pass names as literal arguments.
        let copy = Command::new("/usr/bin/cp")
            .args([
                "--archive",
                "--preserve=xattr",
                "--no-target-directory",
                "--",
            ])
            .arg(src)
            .arg(&temp)
            .output()?;
        if !copy.status.success() {
            return Err(io::Error::other(
                String::from_utf8_lossy(&copy.stderr).into_owned(),
            ));
        }
        let copied = verify(src, &temp, &original)?;
        rename(&temp, dst)?;
        Ok(copied)
    };
    let copied = match prepare() {
        Ok(tree) => tree,
        Err(e) => {
            // Only this uncommitted private copy is disposable.
            if fs::remove_dir_all(&staging).is_err() {
                return Err(io::Error::other(format!(
                    "{e}. Check temporary copy at {}",
                    staging.display()
                )));
            }
            return Err(e);
        }
    };
    let _ = fs::remove_dir(&staging);
    let cleanup = || {
        open(parent)?.sync_all()?;
        if snapshot(src)? != original || snapshot(dst)? != copied {
            return Err(io::Error::other("Files changed after publication"));
        }
        remove_verified(src, dst, &original, &copied)
    };
    cleanup().map_err(|e| {
        io::Error::other(format!(
            "Copy saved at {}. Source cleanup incomplete. Check both locations. {e}",
            dst.display()
        ))
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::operations::Job;

    struct Fixture(PathBuf);
    impl Fixture {
        fn new(base: &Path) -> Self {
            let path = base.join(format!(
                "magicbook-test-{}",
                gtk::glib::uuid_string_random()
            ));
            fs::DirBuilder::new().mode(0o700).create(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            fs::remove_dir_all(&self.0).unwrap();
        }
    }

    #[test]
    fn undo_conflicts_keep_both_and_can_retry() {
        let root = Fixture::new(&std::env::temp_dir());
        let a = root.0.join("a");
        let b = root.0.join("b");
        let create = Job::Create(a.clone(), false).run();
        fs::write(&a, b"user edits").unwrap();
        assert!(Job::Undo(create.undo).run().error.is_some());
        assert_eq!(fs::read(&a).unwrap(), b"user edits");
        let rename = Job::Rename(a.clone(), b.clone()).run();
        fs::write(&a, b"collision").unwrap();
        let refused = Job::Undo(rename.undo).run();
        assert!(refused.error.is_some());
        assert_eq!(fs::read(&a).unwrap(), b"collision");
        assert_eq!(fs::read(&b).unwrap(), b"user edits");
        fs::remove_file(&a).unwrap();
        assert!(Job::Undo(refused.undo).run().error.is_none());
        assert_eq!(fs::read(a).unwrap(), b"user edits");
    }

    #[test]
    fn partial_batch_and_changed_tree() {
        let root = Fixture::new(&std::env::temp_dir());
        let src = root.0.join("source");
        let dest = root.0.join("dest");
        fs::create_dir(&src).unwrap();
        fs::create_dir(&dest).unwrap();
        fs::write(dest.join("reserved"), b"keep").unwrap();
        fs::write(root.0.join("reserved"), b"other").unwrap();
        let result = Job::Transfer(vec![src, root.0.join("reserved")], dest.clone(), false).run();
        assert!(result.error.is_some());
        assert_eq!(result.undo.steps.len(), 1);
        fs::write(dest.join("source/child"), b"new").unwrap();
        assert!(Job::Undo(result.undo).run().error.is_some());
        assert_eq!(fs::read(dest.join("source/child")).unwrap(), b"new");
        assert_eq!(fs::read(dest.join("reserved")).unwrap(), b"keep");
    }

    #[test]
    fn changed_source_or_destination_blocks_cleanup() {
        let root = Fixture::new(&std::env::temp_dir());
        let src = root.0.join("source");
        let dst = root.0.join("copy");
        fs::write(&src, b"hello").unwrap();
        fs::write(&dst, b"HELLO").unwrap();
        let before = snapshot(&src).unwrap();
        assert!(verify(&src, &dst, &before).is_err());
        fs::write(&dst, b"hello").unwrap();
        let saved = verify(&src, &dst, &before).unwrap();
        fs::write(&src, b"new content").unwrap();
        assert!(remove_verified(&src, &dst, &before, &saved).is_err());
        assert_eq!(fs::read(src).unwrap(), b"new content");
        assert_eq!(fs::read(dst).unwrap(), b"hello");
    }

    #[test]
    #[ignore = "requires a writable /dev/shm and a separate TMPDIR filesystem"]
    fn cross_device_round_trip() {
        use std::os::unix::fs::symlink;
        let root = Fixture::new(&std::env::temp_dir());
        let other = Fixture::new(Path::new("/dev/shm"));
        assert_ne!(
            root.0.metadata().unwrap().dev(),
            other.0.metadata().unwrap().dev()
        );
        let source = root.0.join("nested");
        let dest = other.0.join("nested");
        fs::create_dir(&source).unwrap();
        fs::write(source.join("a"), vec![42; 300_000]).unwrap();
        fs::hard_link(source.join("a"), source.join("b")).unwrap();
        symlink("../unrelated", source.join("link")).unwrap();
        fs::write(&dest, b"keep").unwrap();
        assert!(move_item(&source, &dest).is_err());
        assert_eq!(fs::read(&dest).unwrap(), b"keep");
        fs::remove_file(&dest).unwrap();
        let result = Job::Transfer(vec![source.clone()], other.0.clone(), true).run();
        assert_eq!(result.error, None);
        assert!(!source.exists());
        assert_eq!(fs::read(dest.join("a")).unwrap(), vec![42; 300_000]);
        assert_eq!(
            fs::read_link(dest.join("link")).unwrap(),
            Path::new("../unrelated")
        );
        assert_eq!(
            dest.join("a").metadata().unwrap().ino(),
            dest.join("b").metadata().unwrap().ino()
        );
        assert_eq!(Job::Undo(result.undo).run().error, None);
        assert!(!dest.exists());
        assert_eq!(fs::read(source.join("b")).unwrap(), vec![42; 300_000]);
        assert_eq!(fs::read_dir(&other.0).unwrap().count(), 0);
    }
}
