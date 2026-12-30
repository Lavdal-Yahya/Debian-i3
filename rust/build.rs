//! Compile the reviewed deployment baseline from the same manifest as install.sh.
//! Cargo only needs the repository at build time. Never inspect the builder's HOME.
use std::{
    env, fs,
    path::{Component, Path, PathBuf},
};

fn main() {
    let manifest = "../lib/desktop-files";
    println!("cargo:rerun-if-changed={manifest}");
    let lines = fs::read_to_string(manifest).unwrap();
    let mut output = String::from("&[\n");
    for entry in lines.lines().chain([
        "configs/xorg/90-magicbook-touchpad.conf",
        "configs/zram/zramswap",
    ]) {
        assert!(entry.starts_with("scripts/") || entry.starts_with("configs/"));
        assert!(Path::new(entry)
            .components()
            .all(|c| matches!(c, Component::Normal(_))));
        let path = format!("../{entry}");
        assert!(fs::symlink_metadata(&path).unwrap().is_file());
        println!("cargo:rerun-if-changed={path}");
        output.push_str(&format!(
            "({entry:?},include_str!(concat!(env!(\"CARGO_MANIFEST_DIR\"),\"/\",{path:?}))),\n"
        ));
    }
    output.push_str("]\n");
    fs::write(
        PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("baseline.rs"),
        output,
    )
    .unwrap();
}
