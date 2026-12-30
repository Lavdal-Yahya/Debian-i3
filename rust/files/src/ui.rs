use gtk::{
    gdk, glib,
    prelude::*,
    Orientation::{Horizontal, Vertical},
};
use std::{
    fs,
    path::{Path, PathBuf},
};

pub fn style() {
    // Read only explicit, validated i3 color tokens. Never treat config text as CSS.
    let config = fs::read_to_string(glib::home_dir().join(".config/i3/config")).unwrap_or_default();
    let color = |name: &str, default: &str| {
        config
            .lines()
            .find_map(|line| {
                let mut parts = line.split_whitespace();
                if parts.next()? != name {
                    return None;
                }
                let value = parts.next()?;
                (value.len() == 7
                    && value.starts_with('#')
                    && value[1..].bytes().all(|b| b.is_ascii_hexdigit()))
                .then(|| value.to_owned())
            })
            .unwrap_or_else(|| default.into())
    };
    let css = include_str!("style.css")
        .replace("__BG__", &color("background", "#191714"))
        .replace("__INK__", &color("statusline", "#c8b58f"))
        .replace("__ACCENT__", &color("focused_workspace", "#b5a07a"));
    let provider = gtk::CssProvider::new();
    provider.load_from_string(&css);
    gtk::style_context_add_provider_for_display(
        &gdk::Display::default().unwrap(),
        &provider,
        gtk::STYLE_PROVIDER_PRIORITY_APPLICATION,
    );
}

fn button(icon: &str, help: &str) -> gtk::Button {
    let b = gtk::Button::from_icon_name(icon);
    b.set_tooltip_text(Some(help));
    b.update_property(&[gtk::accessible::Property::Label(help)]);
    b
}
fn toggle(icon: &str, help: &str) -> gtk::ToggleButton {
    let b = gtk::ToggleButton::builder()
        .icon_name(icon)
        .tooltip_text(help)
        .build();
    b.update_property(&[gtk::accessible::Property::Label(help)]);
    b
}
fn item(icon: &str, name: &str) -> gtk::Box {
    let row = gtk::Box::new(Horizontal, 11);
    let image = gtk::Image::from_icon_name(icon);
    image.set_pixel_size(18);
    row.append(&image);
    row.append(&gtk::Label::new(Some(name)));
    row
}
fn section(name: &str) -> gtk::Label {
    let l = gtk::Label::new(Some(name));
    l.set_xalign(0.);
    l.add_css_class("section");
    l
}
fn place(side: &gtk::Box, icon: &str, name: &str, path: &Path) -> gtk::Button {
    let b = gtk::Button::new();
    b.set_child(Some(&item(icon, name)));
    b.set_tooltip_text(Some(&crate::model::clean(&path.to_string_lossy())));
    side.append(&b);
    b
}

pub struct Ui {
    pub root: gtk::Box,
    pub resize: gtk::DrawingArea,
    pub brand: gtk::Box,
    pub viewport: gtk::Adjustment,
    pub back: gtk::Button,
    pub forward: gtk::Button,
    pub up: gtk::Button,
    pub reload: gtk::Button,
    pub crumbs: gtk::Box,
    pub location: gtk::Entry,
    pub edit: gtk::Button,
    pub search: gtk::SearchEntry,
    pub find: gtk::ToggleButton,
    pub grid: gtk::ToggleButton,
    pub inspect: gtk::ToggleButton,
    pub preview: gtk::Box,
    pub places: Vec<(PathBuf, gtk::Button)>,
    pub new_folder: gtk::Button,
    pub help: gtk::Button,
    pub undo: gtk::Button,
    pub server: gtk::Button,
    pub footer: gtk::Label,
    pub spinner: gtk::Spinner,
    pub stack: gtk::Stack,
    pub empty: gtk::Label,
    pub retry: gtk::Button,
    pub path_stack: gtk::Stack,
    pub side_toggle: gtk::ToggleButton,
}

pub fn build(list: &crate::model::Listing) -> Ui {
    use glib::UserDirectory::*;
    let root = gtk::Box::new(Vertical, 0);
    let toolbar = gtk::Box::new(Horizontal, 3);
    toolbar.add_css_class("toolbar");
    let brand = item("folder-open-symbolic", "Files");
    brand.add_css_class("brand");
    brand.set_width_request(116);
    let side_toggle = toggle("sidebar-show-symbolic", "Places sidebar  ·  F9");
    side_toggle.set_active(true);
    toolbar.append(&brand);
    toolbar.append(&side_toggle);
    toolbar.append(&gtk::Separator::new(Vertical));
    let back = button("go-previous-symbolic", "Back  ·  Alt+Left");
    let forward = button("go-next-symbolic", "Forward  ·  Alt+Right");
    let up = button("go-up-symbolic", "Parent folder  ·  Alt+Up");
    let reload = button("view-refresh-symbolic", "Refresh  ·  F5");
    let edit = button("document-edit-symbolic", "Enter location  ·  Ctrl+L");
    for b in [&back, &forward, &up] {
        toolbar.append(b);
    }
    let crumbs = gtk::Box::new(Horizontal, 1);
    let location = gtk::Entry::builder()
        .placeholder_text("Folder or server URI")
        .hexpand(true)
        .build();
    let search = gtk::SearchEntry::builder()
        .placeholder_text("Filter this folder")
        .hexpand(true)
        .build();
    let path_stack = gtk::Stack::new();
    path_stack.set_hexpand(true);
    path_stack.set_hhomogeneous(false);
    path_stack.add_named(&crumbs, Some("crumbs"));
    path_stack.add_named(&location, Some("location"));
    path_stack.add_named(&search, Some("search"));
    toolbar.append(&path_stack);
    toolbar.append(&edit);
    toolbar.append(&reload);
    let find = toggle("system-search-symbolic", "Filter by name  ·  Ctrl+F");
    let grid = toggle(
        "view-grid-symbolic",
        "Grid  ·  Ctrl+1    /    List  ·  Ctrl+2",
    );
    let new_folder = button("folder-new-symbolic", "New folder  ·  Ctrl+Shift+N");
    toolbar.append(&new_folder);
    let inspect = toggle("view-dual-symbolic", "Preview selected item  ·  Space");
    for b in [&find, &grid, &inspect] {
        toolbar.append(b);
    }
    root.append(&toolbar);
    let body = gtk::Box::new(Horizontal, 0);
    body.set_vexpand(true);
    root.append(&body);
    let sidebar = gtk::Box::new(Vertical, 3);
    sidebar.set_width_request(162);
    sidebar.add_css_class("sidebar");
    let home = glib::home_dir();
    sidebar.append(&section("Places"));
    let mut places = vec![(
        home.clone(),
        place(&sidebar, "user-home-symbolic", "Home", &home),
    )];
    for (dir, name, icon) in [
        (Desktop, "Desktop", "user-desktop-symbolic"),
        (Documents, "Documents", "folder-documents-symbolic"),
        (Downloads, "Downloads", "folder-download-symbolic"),
        (Pictures, "Pictures", "folder-pictures-symbolic"),
        (Music, "Music", "folder-music-symbolic"),
        (Videos, "Videos", "folder-videos-symbolic"),
    ] {
        let path = glib::user_special_dir(dir).unwrap_or_else(|| home.join(name));
        if path != home && path.is_dir() {
            let b = place(&sidebar, icon, name, &path);
            places.push((path, b));
        }
    }
    let system = section("System");
    system.set_margin_top(22);
    sidebar.append(&system);
    let fs = PathBuf::from("/");
    places.push((
        fs.clone(),
        place(&sidebar, "drive-harddisk-symbolic", "File System", &fs),
    ));
    let server = gtk::Button::new();
    server.set_child(Some(&item("network-server-symbolic", "Connect…")));
    server.set_tooltip_text(Some("Connect to a server  ·  Ctrl+K"));
    sidebar.append(&server);
    let spacer = gtk::Box::new(Vertical, 0);
    spacer.set_vexpand(true);
    sidebar.append(&spacer);
    let help = gtk::Button::new();
    help.set_child(Some(&item("input-keyboard-symbolic", "Shortcuts")));
    help.set_tooltip_text(Some("Keyboard shortcuts  ·  F1"));
    sidebar.append(&help);
    let side_scroll = gtk::ScrolledWindow::builder()
        .hscrollbar_policy(gtk::PolicyType::Never)
        .child(&sidebar)
        .build();
    body.append(&side_scroll);
    side_toggle
        .bind_property("active", &side_scroll, "visible")
        .sync_create()
        .build();
    let stack = gtk::Stack::new();
    stack.set_hexpand(true);
    stack.set_hhomogeneous(false);
    let scroll = gtk::ScrolledWindow::builder().child(&list.view).build();
    stack.add_named(&scroll, Some("list"));
    let tiles = gtk::ScrolledWindow::builder().child(&list.grid).build();
    stack.add_named(&tiles, Some("grid"));
    let blank = gtk::Box::new(Vertical, 14);
    blank.set_halign(gtk::Align::Center);
    blank.set_valign(gtk::Align::Center);
    let folder = gtk::Image::from_icon_name("folder-open-symbolic");
    folder.set_pixel_size(46);
    folder.add_css_class("folder");
    blank.append(&folder);
    let empty = gtk::Label::new(None);
    empty.set_wrap(true);
    empty.set_max_width_chars(34);
    empty.set_justify(gtk::Justification::Center);
    empty.add_css_class("empty");
    blank.append(&empty);
    let retry = gtk::Button::with_label("Try again");
    blank.append(&retry);
    stack.add_named(&blank, Some("empty"));
    body.append(&stack);
    let preview = gtk::Box::new(Vertical, 12);
    preview.add_css_class("preview");
    let pane = gtk::ScrolledWindow::builder()
        .hscrollbar_policy(gtk::PolicyType::Never)
        .width_request(260)
        .child(&preview)
        .build();
    pane.set_visible(false);
    inspect
        .bind_property("active", &pane, "visible")
        .sync_create()
        .build();
    body.append(&pane);
    let bottom = gtk::Box::new(Horizontal, 9);
    bottom.add_css_class("footer");
    let spinner = gtk::Spinner::new();
    let footer = gtk::Label::builder()
        .xalign(0.)
        .hexpand(true)
        .ellipsize(gtk::pango::EllipsizeMode::End)
        .build();
    bottom.append(&spinner);
    bottom.append(&footer);
    let undo = button("edit-undo-symbolic", "Undo  ·  Ctrl+Z");
    undo.add_css_class("undo");
    bottom.append(&undo);

    let resize = gtk::DrawingArea::new();
    resize.set_content_height(1);
    root.append(&resize);
    root.append(&bottom);
    Ui {
        root,
        resize,
        brand,
        viewport: scroll.hadjustment(),
        back,
        forward,
        up,
        reload,
        edit,
        location,
        crumbs,
        search,
        find,
        grid,
        inspect,
        preview,
        places,
        new_folder,
        help,
        server,
        undo,
        footer,
        spinner,
        stack,
        empty,
        retry,
        path_stack,
        side_toggle,
    }
}
