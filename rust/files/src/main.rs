//! File manager. GTK state lives on one main context.
mod actions;
mod controls;
mod model;
mod navigation;
mod operations;
mod preview;
mod tabs;
mod transfer;
mod ui;
mod undo;
mod watch;

use gtk::{gio, glib, prelude::*};
use model::{clean, row, Listing, Row};
use navigation::{History, Move};
use std::{
    cell::{Cell, RefCell},
    env,
    path::PathBuf,
    rc::Rc,
    time::{Duration, Instant},
};

struct Browser {
    ui: ui::Ui,
    list: Listing,
    history: RefCell<History>,
    generation: Cell<u64>,
    cancel: RefCell<gio::Cancellable>,
    monitor: RefCell<Option<gio::FileMonitor>>,
    refresh: RefCell<Option<glib::SourceId>>,
    loading: Cell<bool>,
    changes: RefCell<std::collections::BTreeSet<PathBuf>>,
    syncing: Cell<bool>,
    working: Cell<bool>,
    tabs: std::rc::Weak<tabs::Tabs>,
    title: gtk::Label,
    cut: Rc<RefCell<Option<gtk::gdk::ContentProvider>>>,
    menu: RefCell<Option<gtk::Popover>>,
    failed: Cell<bool>,
    pending_focus: RefCell<Option<PathBuf>>,
    started: Cell<Instant>,
    timed: Cell<bool>,
    preview_epoch: Cell<u64>,
    preview_busy: Cell<bool>,
    query: Rc<RefCell<String>>,
    hidden: Rc<Cell<bool>>,
    metrics: bool,
    software_default: bool,
}

impl Browser {
    fn start(app: &gtk::Application, start: &gio::File, software_default: bool) {
        let window = gtk::ApplicationWindow::builder()
            .application(app)
            .title("MagicBook Files")
            .default_width(1000)
            .default_height(640)
            .build();
        window.add_css_class("files");
        tabs::Tabs::attach(&window, start, software_default);
    }

    fn page(tabs: &Rc<tabs::Tabs>, software_default: bool) -> Rc<Self> {
        let query = Rc::new(RefCell::new(String::new()));
        let hidden = Rc::new(Cell::new(false));
        let (text, show) = (query.clone(), hidden.clone());
        let list = Listing::new(gtk::CustomFilter::new(move |obj| {
            let r = row(obj);
            (show.get() || !r.hidden) && r.key.contains(text.borrow().as_str())
        }));
        let ui = ui::build(&list);
        let this = Rc::new(Self {
            ui,
            list,
            query,
            hidden,
            history: Default::default(),
            generation: Cell::new(0),
            cancel: RefCell::new(gio::Cancellable::new()),
            monitor: Default::default(),
            refresh: Default::default(),
            loading: Cell::new(false),
            changes: Default::default(),
            syncing: Cell::new(false),
            working: Cell::new(false),
            tabs: Rc::downgrade(tabs),
            title: gtk::Label::builder()
                .max_width_chars(20)
                .ellipsize(gtk::pango::EllipsizeMode::Middle)
                .build(),
            cut: tabs.cut.clone(),
            menu: Default::default(),
            failed: Cell::new(false),
            pending_focus: Default::default(),
            started: Cell::new(Instant::now()),
            timed: Cell::new(false),
            preview_epoch: Cell::new(0),
            preview_busy: Cell::new(false),
            software_default,
            metrics: env::var_os("MAGICBOOK_FILES_METRICS").is_some(),
        });
        let _ = this.list.owner.set(Rc::downgrade(&this));
        this
    }

    fn stop(&self) {
        self.generation.set(self.generation.get() + 1);
        self.cancel.borrow().cancel();
        if let Some(m) = self.monitor.borrow_mut().take() {
            m.cancel();
        }
        if let Some(id) = self.refresh.borrow_mut().take() {
            id.remove();
        }
        self.changes.borrow_mut().clear();
        self.syncing.set(false);
        self.dismiss_menu();
        self.preview_epoch.set(self.preview_epoch.get() + 1);
    }

    fn go(self: &Rc<Self>, action: Move) {
        let refresh = matches!(action, Move::Refresh);
        let previous = self.history.borrow().here.clone();
        if !self.history.borrow_mut().go(action) {
            return;
        }
        let path = self.history.borrow().here.clone();
        self.stop();
        let generation = self.generation.get();
        let token = gio::Cancellable::new();
        self.cancel.replace(token.clone());
        self.started.set(Instant::now());
        self.timed.set(false);
        self.failed.set(false);
        self.loading.set(true);
        let focus = if refresh {
            self.list.selected_item().map(|v| row(&v).name.clone())
        } else {
            self.ui.find.set_active(false);
            self.ui.path_stack.set_visible_child_name("crumbs");
            self.ui.inspect.set_active(false);
            path.relative_path(&previous)
                .and_then(|p| p.components().next().map(|c| PathBuf::from(c.as_os_str())))
        };
        self.pending_focus.replace(focus);
        self.list.store.remove_all();
        self.update_path(&path);
        self.update();
        self.enumerate(generation, true);
    }

    fn enumerate(self: &Rc<Self>, generation: u64, allow_mount: bool) {
        let token = self.cancel.borrow().clone();
        let file = self.history.borrow().here.clone();
        let weak = Rc::downgrade(self);
        file.enumerate_children_async(
            model::ATTRS,
            gio::FileQueryInfoFlags::NOFOLLOW_SYMLINKS,
            glib::Priority::DEFAULT,
            Some(&token),
            move |result| {
                let Some(ui) = weak.upgrade().filter(|u| u.generation.get() == generation) else {
                    return;
                };
                match result {
                    Err(e)
                        if allow_mount
                            && e.matches(gio::IOErrorEnum::NotMounted)
                            && !ui.history.borrow().here.is_native() =>
                    {
                        let mount = gtk::MountOperation::new(Some(&ui.window()));
                        let weak = Rc::downgrade(&ui);
                        ui.history.borrow().here.mount_enclosing_volume(
                            gio::MountMountFlags::NONE,
                            Some(&mount),
                            Some(&*ui.cancel.borrow()),
                            move |result| {
                                let Some(ui) =
                                    weak.upgrade().filter(|u| u.generation.get() == generation)
                                else {
                                    return;
                                };
                                match result {
                                    Err(e) if !e.matches(gio::IOErrorEnum::AlreadyMounted) => {
                                        ui.error(e)
                                    }
                                    _ => ui.enumerate(generation, false),
                                }
                            },
                        );
                    }
                    Err(e) => ui.error(e),
                    Ok(enumerator) => {
                        if ui.history.borrow().here.is_native() {
                            ui.watch(generation);
                        }
                        ui.batch(enumerator, generation, Vec::new());
                    }
                }
            },
        );
    }

    // Publish a first page immediately. Buffer the remaining asynchronous
    // batches so GTK does not repeatedly merge and relayout the entire list.
    fn batch(
        self: &Rc<Self>,
        enumerator: gio::FileEnumerator,
        generation: u64,
        mut pending: Vec<glib::BoxedAnyObject>,
    ) {
        let weak = Rc::downgrade(self);
        let next = enumerator.clone();
        let first = self.list.store.n_items() == 0;
        enumerator.next_files_async(
            if first { 128 } else { 512 },
            glib::Priority::DEFAULT_IDLE,
            Some(&*self.cancel.borrow()),
            move |result| {
                let Some(ui) = weak.upgrade().filter(|u| u.generation.get() == generation) else {
                    return;
                };
                match result {
                    Err(e) => ui.error(e),
                    Ok(entries) if entries.is_empty() => {
                        if !pending.is_empty() {
                            ui.list.store.splice(ui.list.store.n_items(), 0, &pending);
                        }
                        ui.loading.set(false);
                        ui.update();
                        if !ui.changes.borrow().is_empty() {
                            ui.schedule_refresh();
                        }
                    }
                    Ok(entries) => {
                        pending.extend(
                            entries
                                .into_iter()
                                .map(|f| glib::BoxedAnyObject::new(Row::new(f))),
                        );
                        if first {
                            ui.list.store.splice(0, 0, &pending);
                            pending.clear();
                            ui.update();
                            if ui.metrics {
                                eprintln!(
                                    "first-batch generation={generation} ms={}",
                                    ui.started.get().elapsed().as_millis()
                                );
                            }
                        } else {
                            ui.ui.footer.set_label(&format!(
                                "Reading folder…   {} entries",
                                ui.list.store.n_items() as usize + pending.len()
                            ));
                        }
                        ui.batch(next, generation, pending);
                    }
                }
            },
        );
    }

    fn error(&self, e: glib::Error) {
        self.failed.set(true);
        self.loading.set(false);
        self.list.store.remove_all();
        let reason = match e.kind::<gio::IOErrorEnum>() {
            Some(gio::IOErrorEnum::PermissionDenied) => "Permission denied",
            Some(gio::IOErrorEnum::NotFound) => "Folder not found",
            Some(gio::IOErrorEnum::NotDirectory) => "This location is not a folder",
            Some(gio::IOErrorEnum::Cancelled | gio::IOErrorEnum::FailedHandled) => {
                "Connection cancelled"
            }
            Some(gio::IOErrorEnum::NotSupported) => "Protocol unavailable. Check GVfs backends.",
            _ if !self.history.borrow().here.is_native() => {
                "Could not connect. Check server address, network and sign-in."
            }
            _ => "Could not read this folder",
        };
        if self.metrics {
            eprintln!("error generation={} {reason}", self.generation.get());
        }
        self.ui.empty.set_label(reason);
        self.update();
    }

    fn update(&self) {
        let n = self.list.sorted.n_items();
        let total = self.list.store.n_items();
        let busy = self.loading.get() || self.list.sorted.pending() > 0;
        let failed = self.failed.get();
        let remote = !self.history.borrow().here.is_native();
        self.ui.spinner.set_visible(busy);
        self.ui.spinner.set_spinning(busy);
        self.ui.retry.set_visible(failed);
        self.ui
            .new_folder
            .set_sensitive(!remote && !failed && !self.working.get());
        if n == 0 || failed {
            self.ui.stack.set_visible_child_name("empty");
            if !failed {
                self.ui.empty.set_label(if busy {
                    "Reading folder…"
                } else if !self.query.borrow().is_empty() {
                    "No matching files"
                } else if total > 0 {
                    "Only hidden files  ·  Ctrl+H to show"
                } else {
                    "This folder is empty"
                });
            }
        } else {
            self.ui
                .stack
                .set_visible_child_name(if self.ui.grid.is_active() {
                    "grid"
                } else {
                    "list"
                });
        }
        let mut info = if failed {
            "Location unavailable".into()
        } else if n == total {
            format!("{n} {}", if n == 1 { "item" } else { "items" })
        } else {
            format!("{n} of {total} items")
        };
        if remote {
            info.push_str("   ·   Remote · browse only");
        }
        let selected = self.list.selection.selection().size();
        if selected > 0 {
            info.push_str(&format!("   ·   {selected} selected"));
        }
        if self.working.get() {
            info.push_str("   ·   Working…");
        }
        if busy {
            info.push_str("   ·   Loading…");
        } else if !failed && self.monitor.borrow().is_none() {
            info.push_str("   ·   F5 to refresh");
        }
        self.ui.footer.set_label(&info);
        if !busy && !failed && !self.timed.replace(true) {
            if let Some(name) = self.pending_focus.take() {
                if let Some(i) = (0..n).find(|&i| {
                    self.list
                        .sorted
                        .item(i)
                        .is_some_and(|obj| row(&obj).name == name)
                }) {
                    self.list.selection.select_item(i, true);
                }
            } else if n > 0 {
                self.list.selection.select_item(0, true);
            }
            if self.ui.root.is_mapped()
                && self.ui.path_stack.visible_child_name().as_deref() == Some("crumbs")
                && n > 0
            {
                self.list.focus();
            }
            if self.metrics {
                eprintln!(
                    "ready generation={} visible={n} total={total} ms={}",
                    self.generation.get(),
                    self.started.get().elapsed().as_millis()
                );
            }
        }
    }
}

fn main() -> glib::ExitCode {
    // This list UI needs no GL effects. Respect an explicit renderer choice.
    let software_default =
        env::var_os("GSK_RENDERER").is_none() && env::var_os("GDK_DISABLE").is_none();
    if software_default {
        env::set_var("GDK_DISABLE", "gl,vulkan");
        env::set_var("GSK_RENDERER", "cairo");
    }
    let args: Vec<_> = env::args_os().skip(1).collect();
    if args.len() == 1 && (args[0] == "--help" || args[0] == "-h") {
        println!("magicbook-files [FOLDER_OR_URI]\nLocal files and remote browsing. Ctrl+Z undo, Ctrl+L server URI, F1 shortcuts, Ctrl+Shift+N new folder, Ctrl+L location, Ctrl+F filter, Ctrl+H hidden, Ctrl+1 grid, Ctrl+2 list, Space preview, F5 refresh, Ctrl+Q close.");
        return glib::ExitCode::SUCCESS;
    }
    let start = match &args[..] {
        [] => gio::File::for_path(glib::home_dir()),
        [arg] if !arg.as_encoded_bytes().starts_with(b"-") => {
            if let Some(input) = arg.to_str().filter(|s| s.contains("://")) {
                let Some(file) =
                    navigation::location(input, &glib::home_dir(), &gio::File::for_path("/"))
                else {
                    eprintln!(
                        "Unsupported location. Use a folder or server URI without a password."
                    );
                    return glib::ExitCode::from(2);
                };
                file
            } else {
                gio::File::for_path(arg)
            }
        }
        _ => {
            eprintln!("Usage: magicbook-files [FOLDER_OR_URI]");
            return glib::ExitCode::from(2);
        }
    };
    let app = gtk::Application::builder()
        .application_id("local.magicbook.Files")
        .flags(gio::ApplicationFlags::NON_UNIQUE)
        .build();
    app.connect_activate(move |app| {
        ui::style();
        Browser::start(app, &start, software_default)
    });
    app.run_with_args(&["magicbook-files"])
}
