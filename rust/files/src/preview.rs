//! Bounded, opt-in previews. Run reads and decoding off the GTK thread.
use std::{
    fs::OpenOptions,
    io::{Cursor, Read},
    os::unix::fs::OpenOptionsExt,
    path::Path,
};

const IMAGE_LIMIT: u64 = 8 * 1024 * 1024;
const TEXT_LIMIT: usize = 16 * 1024;

pub enum Preview {
    Text(String),
    Image(u32, u32, Vec<u8>),
    Note(&'static str),
}

pub fn read(path: &Path) -> Preview {
    match load(path) {
        Ok(p) => p,
        Err(reason) => Preview::Note(reason),
    }
}
fn load(path: &Path) -> Result<Preview, &'static str> {
    let error = "This file is no longer available or cannot be read.";
    let mut file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .map_err(|_| error)?;
    let meta = file.metadata().map_err(|_| error)?;
    if !meta.is_file() {
        return Err("Only regular files can be previewed.");
    }
    let mut data = Vec::new();
    file.by_ref()
        .take(TEXT_LIMIT as u64 + 1)
        .read_to_end(&mut data)
        .map_err(|_| error)?;
    if data.is_empty() {
        return Err("Empty file");
    }
    if data.starts_with(b"\x89PNG\r\n\x1a\n") || data.starts_with(b"\xff\xd8\xff") {
        let large = "Image exceeds the preview limits.";
        let invalid = "Image is damaged or unsupported.";
        if meta.len() > IMAGE_LIMIT {
            return Err(large);
        }
        file.take(IMAGE_LIMIT + 1 - data.len() as u64)
            .read_to_end(&mut data)
            .map_err(|_| error)?;
        if data.len() as u64 > IMAGE_LIMIT {
            return Err(large);
        }
        let reader = || {
            image::ImageReader::new(Cursor::new(&data))
                .with_guessed_format()
                .map_err(|_| invalid)
        };
        let (w, h) = reader()?.into_dimensions().map_err(|_| invalid)?;
        if u64::from(w) * u64::from(h) > 8_000_000 || w > 8192 || h > 8192 {
            return Err(large);
        }
        let mut reader = reader()?;
        let mut limits = image::Limits::default();
        limits.max_image_width = Some(8192);
        limits.max_image_height = Some(8192);
        limits.max_alloc = Some(64 * 1024 * 1024);
        reader.limits(limits);
        let img = reader
            .decode()
            .map_err(|_| invalid)?
            .thumbnail(480, 480)
            .into_rgba8();
        return Ok(Preview::Image(img.width(), img.height(), img.into_raw()));
    }
    let cut = data.len() > TEXT_LIMIT;
    data.truncate(TEXT_LIMIT);
    let text = match std::str::from_utf8(&data) {
        Ok(text) => text,
        Err(e) if cut && e.error_len().is_none() => {
            std::str::from_utf8(&data[..e.valid_up_to()]).unwrap()
        }
        _ => return Err("No text or image preview for this file."),
    };
    if text
        .chars()
        .any(|c| c.is_control() && !matches!(c, '\t' | '\n' | '\r'))
    {
        return Err("Binary file");
    }
    let mut s = text.to_owned();
    if cut {
        s.push_str("\n… (first 16 KiB)");
    }
    Ok(Preview::Text(s))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, os::unix::fs::symlink};
    #[test]
    fn preview_limits() {
        let dir = std::env::temp_dir().join(format!("file-preview-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let f = dir.join("sample");
        fs::write(&f, "é".repeat(12000)).unwrap();
        assert!(matches!(read(&f),Preview::Text(t) if t.ends_with("KiB)")));
        let link = dir.join("link");
        symlink(&f, &link).unwrap();
        assert!(matches!(read(&link), Preview::Note(_)));
        fs::write(&f, b"\x89PNG\r\n\x1a\nbroken").unwrap();
        assert!(matches!(read(&f), Preview::Note(_)));
        let png = dir.join("sample.png");
        image::RgbaImage::new(48, 32).save(&png).unwrap();
        assert!(matches!(read(&png), Preview::Image(..)));
        fs::remove_dir_all(dir).unwrap();
    }
}
