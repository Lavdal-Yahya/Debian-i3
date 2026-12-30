use super::*;
use gtk::gdk::{self, FileList};
use operations::Job;

#[derive(Clone, Copy)]
pub enum Action {
    Undo,
    NewFolder,
    NewFile,
    Rename,
    Copy,
    Cut,
    Paste,
    Trash,
    Open,
    Preview,
    SelectAll,
    Refresh,
    Layout,
    Help,
    Window,
    Properties,
    CopyPath,
    Tab,
    FolderTab,
    Terminal,
    Duplicate,
    Pattern,
    Invert,
    PasteInto,
}

impl Action {
    fn needs_local(self) -> bool {
        use Action::*;
        matches!(
            self,
            NewFolder
                | NewFile
                | Rename
                | Copy
                | Cut
                | Paste
                | PasteInto
                | Trash
                | Duplicate
                | Terminal
        )
    }
}

impl Browser {
    pub fn window(&self) -> gtk::Window {
        self.ui.stack.root().and_downcast::<gtk::Window>().unwrap()
    }

    fn message(&self, title: &str, detail: &str) {
        gtk::AlertDialog::builder()
            .message(title)
            .detail(detail)
            .build()
            .show(Some(&self.window()));
    }

    pub fn selected_objects(&self) -> impl Iterator<Item = glib::Object> + '_ {
        let bits = self.list.selection.selection();
        (0..bits.size() as u32).filter_map(move |n| self.list.sorted.item(bits.nth(n)))
    }

    fn selected_files(&self) -> Vec<gio::File> {
        let base = self.history.borrow().here.clone();
        self.selected_objects()
            .map(|obj| base.child(&row(&obj).name))
            .collect()
    }

    fn paths(&self) -> Vec<PathBuf> {
        self.selected_files()
            .iter()
            .filter_map(navigation::local)
            .collect()
    }

    fn submit(self: &Rc<Self>, job: Job) {
        let Some(tabs) = self.tabs.upgrade() else {
            return;
        };
        if tabs.busy() {
            self.message(
                "Another operation is running",
                "Wait for it to finish and try again.",
            );
            return;
        }
        let undoing = matches!(job, Job::Undo(_));
        self.working.set(true);
        tabs.update_undo();
        self.update();
        let ui = self.clone();
        glib::spawn_future_local(async move {
            let result = gio::spawn_blocking(move || job.run()).await;
            ui.working.set(false);
            ui.update();
            match result {
                Ok(out) => {
                    if !out.undo.steps.is_empty() {
                        let mut stack = tabs.undo.borrow_mut();
                        if stack.len() >= 32 {
                            stack.remove(0);
                        }
                        stack.push(out.undo);
                    }
                    if let Some(here) = navigation::local(&ui.history.borrow().here) {
                        ui.changes.borrow_mut().extend(
                            out.touched
                                .into_iter()
                                .filter(|p| p.parent() == Some(&here)),
                        );
                        ui.schedule_refresh();
                    }
                    if let Some(e) = out.error {
                        if undoing {
                            let question = gtk::AlertDialog::builder()
                                .message("Undo stopped")
                                .detail(format!("{e}\n\nKeep the remaining steps for another try, or forget this undo to reach older actions."))
                                .buttons(["Keep for retry","Forget this undo"])
                                .cancel_button(0).default_button(0).build();
                            let weak = Rc::downgrade(&tabs);
                            question.choose(
                                Some(&ui.window()),
                                gio::Cancellable::NONE,
                                move |reply| {
                                    if let (Some(tabs), Ok(1)) = (weak.upgrade(), reply) {
                                        tabs.undo.borrow_mut().pop();
                                        tabs.update_undo();
                                    }
                                },
                            );
                        } else {
                            ui.message("Operation stopped", &e);
                        }
                    } else if ui.metrics {
                        eprintln!("operation complete");
                    }
                }
                Err(_) => ui.message(
                    "Operation interrupted",
                    "Check both locations before retrying.",
                ),
            }
            tabs.update_undo();
        });
    }

    fn prompt(self: &Rc<Self>, action: Action, source: Option<PathBuf>) {
        let title = match action {
            Action::Rename => "Rename",
            Action::NewFolder => "New folder",
            _ => "New file",
        };
        let pattern = matches!(action, Action::Pattern);
        let dialog = gtk::Window::builder()
            .transient_for(&self.window())
            .modal(true)
            .title(if pattern { "Select by pattern" } else { title })
            .default_width(380)
            .destroy_with_parent(true)
            .build();
        let content = gtk::Box::new(gtk::Orientation::Vertical, 15);
        for setter in [
            gtk::Box::set_margin_top,
            gtk::Box::set_margin_bottom,
            gtk::Box::set_margin_start,
            gtk::Box::set_margin_end,
        ] {
            setter(&content, 18);
        }
        let entry = gtk::Entry::builder()
            .placeholder_text(if pattern { "*.txt" } else { "Name" })
            .activates_default(true)
            .build();
        let buttons = gtk::Box::new(gtk::Orientation::Horizontal, 8);
        buttons.set_halign(gtk::Align::End);
        let cancel = gtk::Button::with_label("Cancel");
        let ok = gtk::Button::with_label(if pattern {
            "Select"
        } else if source.is_some() {
            "Rename"
        } else {
            "Create"
        });
        ok.add_css_class("suggested-action");
        buttons.append(&cancel);
        buttons.append(&ok);
        content.append(&entry);
        content.append(&buttons);
        dialog.set_child(Some(&content));
        dialog.set_default_widget(Some(&ok));
        let weak = dialog.downgrade();
        cancel.connect_clicked(move |_| {
            if let Some(d) = weak.upgrade() {
                d.close();
            }
        });
        close_on_escape(&dialog);
        ok.set_sensitive(false);
        let button = ok.downgrade();
        entry.connect_changed(move |e| {
            if let Some(b) = button.upgrade() {
                b.set_sensitive(operations::valid_name(&e.text()));
            }
        });
        if let Some(src) = &source {
            let Some(name) = src.file_name().and_then(|n| n.to_str()) else {
                self.message(
                    "Cannot edit this name",
                    "Renaming requires a UTF-8 filename.",
                );
                return;
            };
            entry.set_text(name);
        }
        let base = self.history.borrow().here.clone();
        let weak = Rc::downgrade(self);
        let input = entry.clone();
        let popup = dialog.downgrade();
        ok.connect_clicked(move |_| {
            if let Some(d) = popup.upgrade() {
                d.close();
            }
            let name = input.text();
            if !operations::valid_name(&name) {
                return;
            }
            let Some(ui) = weak.upgrade() else { return };
            if pattern {
                let matches = gtk::Bitset::new_empty();
                let n = ui.list.sorted.n_items();
                for i in 0..n {
                    if let Some(obj) = ui.list.sorted.item(i) {
                        if pattern_matches(&name, &row(&obj).label) {
                            matches.add(i);
                        }
                    }
                }
                ui.list
                    .selection
                    .set_selection(&matches, &gtk::Bitset::new_range(0, n));
                return;
            }
            let Some(base) = navigation::local(&base) else {
                return;
            };
            let dest = base.join(name.as_str());
            if let Some(src) = &source {
                if src != &dest {
                    ui.submit(Job::Rename(src.clone(), dest));
                }
            } else {
                ui.submit(Job::Create(dest, matches!(action, Action::NewFolder)));
            }
        });
        dialog.present();
        entry.grab_focus();
        entry.select_region(0, -1);
    }

    fn provider(&self) -> Option<gdk::ContentProvider> {
        let files: Vec<_> = self.paths().into_iter().map(gio::File::for_path).collect();
        (!files.is_empty())
            .then(|| gdk::ContentProvider::for_value(&FileList::from_array(&files).to_value()))
    }

    pub fn drag_data(&self, pos: u32) -> Option<gdk::ContentProvider> {
        if pos >= self.list.sorted.n_items() {
            return None;
        }
        if !self.list.selection.is_selected(pos) {
            self.list.selection.select_item(pos, true);
        }
        if self.metrics {
            eprintln!("drag count={}", self.list.selection.selection().size());
        }
        self.provider()
    }

    fn local_paths(value: &glib::Value) -> Option<Vec<PathBuf>> {
        let files = value.get::<FileList>().ok()?.files();
        if files.is_empty() {
            return None;
        }
        files.iter().map(navigation::local).collect()
    }

    fn paste(self: &Rc<Self>, dest: PathBuf) {
        let clip = self.ui.stack.clipboard();
        let provider = clip.content();
        let moving = provider.is_some() && *self.cut.borrow() == provider;
        let weak = Rc::downgrade(self);
        glib::spawn_future_local(async move {
            let value = clip
                .read_value_future(FileList::static_type(), glib::Priority::DEFAULT)
                .await;
            let Some(ui) = weak.upgrade() else { return };
            if ui.ui.stack.root().is_none() || clip.content() != provider {
                return;
            }
            if let Some(paths) = value.ok().as_ref().and_then(Self::local_paths) {
                if moving {
                    ui.cut.take();
                    let _ = clip.set_content(None::<&gdk::ContentProvider>);
                }
                ui.submit(Job::Transfer(paths, dest, moving));
            } else {
                ui.message("No local files to paste", "Copy a file or folder first.");
            }
        });
    }

    pub fn act(self: &Rc<Self>, action: Action) {
        use Action::*;
        let base = self.history.borrow().here.clone();
        let local = navigation::local(&base);
        if local.is_none() && action.needs_local() {
            self.ui
                .footer
                .set_label("Remote browsing only · choose a local folder to make changes");
            return;
        }
        match action {
            Undo => {
                let Some(tabs) = self.tabs.upgrade() else {
                    return;
                };
                if tabs.busy() {
                    return;
                }
                let undo = tabs.undo.borrow_mut().pop();
                if let Some(undo) = undo {
                    self.submit(Job::Undo(undo));
                } else {
                    self.ui.footer.set_label("Nothing to undo in this window");
                }
            }
            NewFolder | NewFile => self.prompt(action, None),
            Rename if self.list.selection.selection().size() == 1 => {
                self.prompt(action, self.paths().pop())
            }
            Copy | Cut => {
                if let Some(p) = self.provider() {
                    if self.ui.stack.clipboard().set_content(Some(&p)).is_ok() {
                        self.cut.replace(matches!(action, Cut).then_some(p));
                        self.ui.footer.set_label(if matches!(action, Cut) {
                            "Cut  ·  Ctrl+V to move here in this window"
                        } else {
                            "Copied  ·  Ctrl+V to paste"
                        });
                    }
                }
            }
            Paste => {
                if let Some(dir) = local {
                    self.paste(dir)
                }
            }
            Trash => {
                let paths = self.paths();
                if paths.is_empty() {
                    return;
                }
                let question = gtk::AlertDialog::builder()
                    .message(format!("Move {} item(s) to Trash?", paths.len()))
                    .detail(
                        paths
                            .iter()
                            .take(6)
                            .map(|p| clean(&p.display().to_string()))
                            .collect::<Vec<_>>()
                            .join("\n"),
                    )
                    .buttons(["Cancel", "Move to Trash"])
                    .cancel_button(0)
                    .default_button(0)
                    .build();
                let weak = Rc::downgrade(self);
                question.choose(
                    Some(&self.window()),
                    gio::Cancellable::NONE,
                    move |response| {
                        if let (Some(ui), Ok(1)) = (weak.upgrade(), response) {
                            ui.submit(Job::Trash(paths));
                        }
                    },
                );
            }
            Open => self.activate(self.list.first()),
            Preview => self.ui.inspect.set_active(!self.ui.inspect.is_active()),
            SelectAll => {
                self.list.selection.select_all();
            }
            Refresh => self.go(Move::Refresh),
            Layout => self.ui.grid.set_active(!self.ui.grid.is_active()),
            Help => self.shortcuts(),
            Tab | FolderTab => {
                if let Some(tabs) = self.tabs.upgrade() {
                    let path = if matches!(action, FolderTab) {
                        self.selected_files().pop().unwrap_or(base)
                    } else {
                        base
                    };
                    tabs.open(&path, self.ui.grid.is_active());
                }
            }
            PasteInto => {
                if let Some(folder) = self.paths().pop() {
                    self.paste(folder);
                }
            }
            Invert => {
                let all = gtk::Bitset::new_range(0, self.list.sorted.n_items());
                let complement = all.copy();
                complement.subtract(&self.list.selection.selection());
                self.list.selection.set_selection(&complement, &all);
            }
            Pattern => self.prompt(action, None),
            Duplicate => self.submit(Job::Duplicate(self.paths())),
            Terminal => {
                let Some(base) = local else { return };
                let mut command = std::process::Command::new("/usr/bin/x-terminal-emulator");
                if self.software_default {
                    command.env_remove("GSK_RENDERER").env_remove("GDK_DISABLE");
                }
                match command.current_dir(base).spawn() {
                    Ok(mut child) => {
                        std::thread::spawn(move || {
                            let _ = child.wait();
                        });
                    }
                    Err(e) => self.message("Could not open terminal", &e.to_string()),
                }
            }
            Window => self.new_window(base),
            Properties => self.ui.inspect.set_active(true),
            CopyPath => {
                let paths = self.selected_files();
                if paths.is_empty() {
                    return;
                }
                let text = paths
                    .iter()
                    .map(navigation::display)
                    .collect::<Vec<_>>()
                    .join("\n");
                self.ui.stack.clipboard().set_text(&text);
            }
            _ => {}
        }
    }

    fn shortcuts(&self) {
        let dialog = gtk::Window::builder()
            .title("Keyboard shortcuts")
            .modal(true)
            .transient_for(&self.window())
            .destroy_with_parent(true)
            .default_width(490)
            .default_height(535)
            .build();
        dialog.add_css_class("files");
        let body = gtk::Box::new(gtk::Orientation::Vertical, 8);
        body.set_margin_top(6);
        body.set_margin_bottom(20);
        body.set_margin_start(22);
        body.set_margin_end(22);
        for line in include_str!("shortcuts.txt").lines() {
            if let Some((key, desc)) = line.split_once('|') {
                body.append(&shortcut_row(desc, key));
            } else {
                let title = gtk::Label::builder()
                    .label(line)
                    .xalign(0.)
                    .margin_top(12)
                    .build();
                title.add_css_class("preview-title");
                title.add_css_class("folder");
                body.append(&title);
                body.append(&gtk::Separator::new(gtk::Orientation::Horizontal));
            }
        }
        dialog.set_child(Some(&gtk::ScrolledWindow::builder().child(&body).build()));
        close_on_escape(&dialog);
        dialog.present();
    }

    fn new_window(&self, path: gio::File) {
        if let Some(app) = self.window().application() {
            Browser::start(&app, &path, self.software_default);
        }
    }

    pub fn dismiss_menu(&self) {
        if let Some(menu) = self.menu.take() {
            menu.popdown();
            if menu.parent().is_some() {
                menu.unparent();
            }
        }
    }

    pub fn context(self: &Rc<Self>, pos: Option<u32>, x: f64, y: f64) {
        use Action::*;
        self.dismiss_menu();
        let selection = &self.list.selection;
        if let Some(i) = pos {
            if !selection.is_selected(i) {
                selection.select_item(i, true);
            }
        } else {
            selection.unselect_all();
        }
        let count = selection.selection().size();
        let menu = gtk::Popover::new();
        menu.set_has_arrow(false);
        menu.set_parent(&self.ui.stack);
        menu.set_pointing_to(Some(&gdk::Rectangle::new(x as i32, y as i32, 1, 1)));
        let panel = gtk::Box::new(gtk::Orientation::Vertical, 0);
        let mut items = Vec::new();
        if count > 0 {
            if count == 1 {
                items.push(("Open", Open));
                if self
                    .list
                    .selected_item()
                    .is_some_and(|obj| row(&obj).directory())
                {
                    items.push(("Open in new tab", FolderTab));
                    items.push(("Paste into folder", PasteInto));
                } else {
                    items.push(("Preview     Space", Preview));
                }
                items.push(("Rename…     F2", Rename));
            }
            items.extend([
                ("Cut     Ctrl+X", Cut),
                ("Copy     Ctrl+C", Copy),
                ("Copy location     Ctrl+Alt+C", CopyPath),
                ("Duplicate     Ctrl+D", Duplicate),
            ]);
            if count == 1 {
                items.push(("Properties     Alt+Enter", Properties));
            }
            items.push(("Move to Trash…     Del", Trash));
        } else {
            items.extend([
                ("New folder…     Ctrl+Shift+N", NewFolder),
                ("New file…", NewFile),
                ("Paste     Ctrl+V", Paste),
                ("Select all     Ctrl+A", SelectAll),
                ("Select by pattern…     Ctrl+S", Pattern),
                ("Open terminal here     F4", Terminal),
                ("New tab     Ctrl+T", Tab),
                (
                    if self.ui.grid.is_active() {
                        "List view"
                    } else {
                        "Grid view"
                    },
                    Layout,
                ),
                ("Refresh     F5", Refresh),
                ("Keyboard shortcuts     F1", Help),
            ]);
        }
        if self
            .tabs
            .upgrade()
            .is_some_and(|t| !t.undo.borrow().is_empty())
        {
            items.push(("Undo     Ctrl+Z", Undo));
        }
        let remote = !self.history.borrow().here.is_native();
        for (name, action) in items {
            if remote && action.needs_local() {
                continue;
            }
            let b = gtk::Button::new();
            if matches!(action, Cut | Trash | Paste | Terminal | Layout) {
                panel.append(&gtk::Separator::new(gtk::Orientation::Horizontal));
            }
            let (label, keys) = name.split_once("     ").unwrap_or((name, ""));
            b.set_child(Some(&shortcut_row(label, keys)));
            self.on(&b, move |ui| {
                ui.dismiss_menu();
                ui.act(action);
            });
            panel.append(&b);
        }
        menu.set_child(Some(&panel));
        self.menu.replace(Some(menu.clone()));
        menu.popup();
        if self.metrics {
            eprintln!("menu count={count}");
        }
    }

    fn hit(&self, x: f64, y: f64) -> Option<(u32, gtk::Widget)> {
        let mut w = self.ui.stack.pick(x, y, gtk::PickFlags::DEFAULT)?;
        while w != self.ui.stack {
            if let Some(pos) = w.widget_name().strip_prefix("entry-") {
                return Some((pos.parse().ok()?, w));
            }
            w = w.parent()?;
        }
        None
    }

    fn drop_files(self: &Rc<Self>, value: &glib::Value, dest: PathBuf) -> bool {
        let Some(paths) = Self::local_paths(value) else {
            return false;
        };
        let prompt = gtk::AlertDialog::builder()
            .message(format!("Transfer {} item(s)?", paths.len()))
            .detail(clean(&dest.display().to_string()))
            .buttons(["Cancel", "Copy here", "Move here"])
            .cancel_button(0)
            .default_button(1)
            .build();
        let weak = Rc::downgrade(self);
        prompt.choose(
            Some(&self.window()),
            gio::Cancellable::NONE,
            move |result| {
                if let (Some(ui), Ok(choice @ (1 | 2))) = (weak.upgrade(), result) {
                    ui.submit(Job::Transfer(paths, dest, choice == 2));
                }
            },
        );
        if self.metrics {
            eprintln!("drop accepted");
        }
        true
    }

    pub fn connect_pointer(self: &Rc<Self>) {
        let click = gtk::GestureClick::new();
        click.set_button(3);
        click.set_propagation_phase(gtk::PropagationPhase::Capture);
        let weak = Rc::downgrade(self);
        click.connect_pressed(move |g, _, x, y| {
            if let Some(ui) = weak.upgrade() {
                g.set_state(gtk::EventSequenceState::Claimed);
                ui.context(ui.hit(x, y).map(|(pos, _)| pos), x, y);
            }
        });
        self.ui.stack.add_controller(click);
        let target = gtk::DropTarget::new(FileList::static_type(), gdk::DragAction::COPY);
        let hover = Rc::new(RefCell::new(None::<gtk::Widget>));
        let highlighted = hover.clone();
        let weak = Rc::downgrade(self);
        target.connect_motion(move |_, x, y| {
            if weak
                .upgrade()
                .is_none_or(|ui| !ui.history.borrow().here.is_native())
            {
                return gdk::DragAction::empty();
            }
            let next = weak.upgrade().and_then(|ui| {
                let (pos, widget) = ui.hit(x, y)?;
                let obj = ui.list.sorted.item(pos)?;
                let folder = row(&obj).directory();
                folder.then_some(widget)
            });
            if *highlighted.borrow() != next {
                if let Some(old) = highlighted.take() {
                    old.remove_css_class("drop-folder");
                }
                if let Some(w) = &next {
                    w.add_css_class("drop-folder");
                }
                highlighted.replace(next);
            }
            gdk::DragAction::COPY
        });
        target.connect_leave(move |_| {
            if let Some(old) = hover.take() {
                old.remove_css_class("drop-folder");
            }
        });
        let weak = Rc::downgrade(self);
        target.connect_drop(move |_, value, x, y| {
            let Some(ui) = weak.upgrade() else {
                return false;
            };
            let Some(mut dest) = navigation::local(&ui.history.borrow().here) else {
                return false;
            };
            if let Some((i, _)) = ui.hit(x, y) {
                if let Some(obj) = ui.list.sorted.item(i) {
                    let r = row(&obj);
                    if r.directory() {
                        dest.push(&r.name);
                    }
                }
            }
            ui.drop_files(value, dest)
        });
        self.ui.stack.add_controller(target);
        for (path, button) in &self.ui.places {
            let target = gtk::DropTarget::new(FileList::static_type(), gdk::DragAction::COPY);
            let weak = Rc::downgrade(self);
            let path = path.clone();
            target.connect_drop(move |_, value, _, _| {
                weak.upgrade()
                    .is_some_and(|ui| ui.drop_files(value, path.clone()))
            });
            button.add_controller(target);
        }
    }
}

fn pattern_matches(pattern: &str, name: &str) -> bool {
    let (Ok(pattern), Ok(name)) = (
        std::ffi::CString::new(pattern),
        std::ffi::CString::new(name),
    ) else {
        return false;
    };
    // SAFETY: both pointers reference live, NUL-terminated byte strings.
    unsafe { libc::fnmatch(pattern.as_ptr(), name.as_ptr(), 0) == 0 }
}

fn close_on_escape(dialog: &gtk::Window) {
    let keys = gtk::EventControllerKey::new();
    let weak = dialog.downgrade();
    keys.connect_key_pressed(move |_, k, _, _| {
        if k == gdk::Key::Escape {
            if let Some(d) = weak.upgrade() {
                d.close();
            }
            return glib::Propagation::Stop;
        }
        glib::Propagation::Proceed
    });
    dialog.add_controller(keys);
}

fn shortcut_row(name: &str, keys: &str) -> gtk::Box {
    let line = gtk::Box::new(gtk::Orientation::Horizontal, 26);
    let label = gtk::Label::builder()
        .label(name)
        .xalign(0.)
        .hexpand(true)
        .build();
    line.append(&label);
    if !keys.is_empty() {
        let right = gtk::Label::new(Some(keys));
        right.add_css_class("secondary");
        line.append(&right);
    }
    line
}
