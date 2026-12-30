use gtk::{gio, glib, prelude::*};
use std::path::{Path, PathBuf};

pub struct History {
    pub here: gio::File,
    pub past: Vec<gio::File>,
    pub future: Vec<gio::File>,
    started: bool,
}

impl Default for History {
    fn default() -> Self {
        Self {
            here: gio::File::for_path("/"),
            past: vec![],
            future: vec![],
            started: false,
        }
    }
}

pub enum Move {
    To(gio::File),
    Back,
    Forward,
    Up,
    Refresh,
}

impl History {
    pub fn go(&mut self, m: Move) -> bool {
        let path = match m {
            Move::Back => {
                let Some(prev) = self.past.pop() else {
                    return false;
                };
                self.future.push(std::mem::replace(&mut self.here, prev));
                return true;
            }
            Move::Forward => {
                let Some(next) = self.future.pop() else {
                    return false;
                };
                self.past.push(std::mem::replace(&mut self.here, next));
                return true;
            }
            Move::To(p) => p,
            Move::Up => match self.here.parent() {
                Some(p) => p,
                None => return false,
            },
            Move::Refresh => return true,
        };
        if !path.equal(&self.here) {
            if self.started {
                self.past.push(self.here.clone());
            }
            self.future.clear();
            self.here = path;
        }
        self.started = true;
        true
    }
}

// GVfs may expose a FUSE path even for a remote URI. Never use that as
// permission to invoke local mutation or preview code.
pub fn local(file: &gio::File) -> Option<PathBuf> {
    if file.is_native() && file.has_uri_scheme("file") {
        file.path()
    } else {
        None
    }
}

pub fn display(file: &gio::File) -> String {
    if let Some(path) = local(file) {
        if let Some(text) = path.to_str().filter(|s| !s.chars().any(char::is_control)) {
            return text.to_owned();
        }
    }
    file.uri().into()
}

pub fn location(input: &str, home: &Path, base: &gio::File) -> Option<gio::File> {
    if input.is_empty() || input.chars().any(char::is_control) {
        return None;
    }
    if input.starts_with("file:///") {
        return local(&gio::File::for_uri(input)).map(gio::File::for_path);
    }
    if input.contains("://") {
        let uri = glib::Uri::parse(input, glib::UriFlags::HAS_PASSWORD).ok()?;
        if !matches!(
            uri.scheme().as_str(),
            "sftp" | "smb" | "dav" | "davs" | "ftp" | "ftps" | "ftpis"
        ) || uri.host().is_none_or(|host| host.is_empty())
            || uri.password().is_some()
            || uri.user().is_some_and(|s| s.contains([':', '@']))
            || uri.fragment().is_some()
            || uri.query().is_some()
        {
            return None;
        }
        return Some(gio::File::for_uri(input));
    }
    if input == "~" {
        return Some(gio::File::for_path(home));
    }
    if let Some(rest) = input.strip_prefix("~/") {
        return Some(gio::File::for_path(home.join(rest)));
    }
    if input.starts_with('/') {
        return Some(gio::File::for_path(input));
    }
    Some(base.resolve_relative_path(input))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn branch_and_up() {
        let mut h = History::default();
        h.go(Move::To(gio::File::for_path("/a")));
        h.go(Move::To(gio::File::for_path("/b")));
        assert!(h.go(Move::Back));
        assert!(h.go(Move::Forward));
        h.go(Move::Back);
        h.go(Move::Up);
        assert_eq!(local(&h.here).unwrap(), Path::new("/"));
        assert!(!h.go(Move::Up));
        assert!(!h.go(Move::Forward));
    }
    #[test]
    fn local_and_remote_locations() {
        let root = gio::File::for_path("/");
        let parse = |s: &str| location(s, Path::new("/home/test"), &root);
        assert_eq!(
            local(&parse("~/a b").unwrap()).unwrap(),
            Path::new("/home/test/a b")
        );
        assert_eq!(
            local(&parse("file:///a%20b").unwrap()).unwrap(),
            Path::new("/a b")
        );
        for scheme in ["dav", "davs", "sftp", "smb", "ftp", "ftps"] {
            let f = parse(&format!("{scheme}://example.invalid/folder")).unwrap();
            assert!(local(&f).is_none());
        }
        for invalid in [
            "sftp://a:b@example.invalid/",
            "sftp://a%3Ab@example.invalid/",
            "smb:///share",
            "https://example.invalid/",
            "file://example.invalid/a",
            "dav://example.invalid/?key=value",
            "admin:///",
        ] {
            assert!(parse(invalid).is_none(), "{invalid}");
        }
    }
}
