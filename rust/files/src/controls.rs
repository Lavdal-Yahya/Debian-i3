use super::*;
use actions::Action;
use gtk::gdk::{self, Key, ModifierType as Mod};
use preview::Preview;

fn clear(parent: &gtk::Box) {
    while let Some(c) = parent.first_child() {
        parent.remove(&c);
    }
}

impl Browser {
    pub fn on(self: &Rc<Self>, b: &gtk::Button, action: impl Fn(&Rc<Self>) + 'static) {
        let weak = Rc::downgrade(self);
        b.connect_clicked(move |_| {
            if let Some(ui) = weak.upgrade() {
                action(&ui)
            }
        });
    }

    pub fn connect(self: &Rc<Self>, window: &gtk::ApplicationWindow) {
        let u = &self.ui;
        self.on(&u.back, |ui| ui.go(Move::Back));
        self.on(&u.forward, |ui| ui.go(Move::Forward));
        self.on(&u.up, |ui| ui.go(Move::Up));
        self.on(&u.reload, |ui| ui.go(Move::Refresh));
        self.on(&u.retry, |ui| ui.go(Move::Refresh));
        self.on(&u.new_folder, |ui| ui.act(Action::NewFolder));
        self.on(&u.undo, |ui| ui.act(Action::Undo));
        self.on(&u.server, |ui| ui.connect_server());
        self.on(&u.help, |ui| ui.act(Action::Help));
        self.connect_pointer();
        self.on(&u.edit, |ui| ui.edit());
        for (path, b) in &u.places {
            let path = gio::File::for_path(path);
            self.on(b, move |ui| ui.go(Move::To(path.clone())));
        }
        let weak = Rc::downgrade(self);
        u.location.connect_activate(move |entry| {
            let Some(ui) = weak.upgrade() else { return };
            let path =
                navigation::location(&entry.text(), &glib::home_dir(), &ui.history.borrow().here);
            if let Some(p) = path {
                ui.go(Move::To(p));
            } else {
                ui.ui
                    .footer
                    .set_label("Use a folder or server URI without a password, query or fragment");
            }
        });
        let weak = Rc::downgrade(self);
        u.grid.connect_toggled(move |b| {
            if let Some(ui) = weak.upgrade() {
                b.set_icon_name(if b.is_active() {
                    "view-list-symbolic"
                } else {
                    "view-grid-symbolic"
                });
                ui.update();
                ui.list.focus();
                if ui.metrics {
                    eprintln!("grid={}", b.is_active());
                }
            }
        });
        let weak = Rc::downgrade(self);
        u.find.connect_toggled(move |b| {
            let Some(ui) = weak.upgrade() else { return };
            if b.is_active() {
                ui.ui.path_stack.set_visible_child_name("search");
                ui.ui.search.grab_focus();
            } else {
                ui.ui.search.set_text("");
                ui.ui.path_stack.set_visible_child_name("crumbs");
                ui.list.focus();
            }
        });
        let weak = Rc::downgrade(self);
        u.search.connect_changed(move |entry| {
            if let Some(ui) = weak.upgrade() {
                ui.query.replace(entry.text().to_lowercase());
                ui.refilter();
            }
        });
        let weak = Rc::downgrade(self);
        u.search.connect_activate(move |_| {
            if let Some(ui) = weak.upgrade() {
                ui.list.focus();
            }
        });
        let weak = Rc::downgrade(self);
        u.inspect.connect_toggled(move |_| {
            if let Some(ui) = weak.upgrade() {
                ui.preview();
            }
        });
        let weak = Rc::downgrade(self);
        // Only switch the sidebar at the breakpoint, so F9 still works.
        // Defer visibility changes until GTK has completed allocation.
        let compact = Cell::new(false);
        self.ui.resize.connect_resize(move |_, width, _| {
            let narrow = width < 780;
            if width > 0 && compact.replace(narrow) != narrow {
                let weak = weak.clone();
                glib::idle_add_local_once(move || {
                    if let Some(ui) = weak.upgrade() {
                        ui.ui.brand.set_visible(!narrow);
                        ui.ui.side_toggle.set_active(!narrow);
                    }
                });
            }
        });
        let weak = Rc::downgrade(self);
        self.ui.viewport.connect_page_size_notify(move |_| {
            let weak = weak.clone();
            glib::idle_add_local_once(move || {
                if let Some(ui) = weak.upgrade() {
                    let w = ui.ui.viewport.page_size();
                    if w > 0. {
                        ui.list.date.set_visible(w >= 490.);
                        ui.list.size.set_visible(w >= 305.);
                    }
                }
            });
        });
        let weak = Rc::downgrade(self);
        self.list
            .selection
            .connect_selection_changed(move |s, _, _| {
                if let Some(ui) = weak.upgrade() {
                    ui.preview();
                    ui.update();
                    if ui.metrics {
                        eprintln!("selected={}", s.selection().size());
                    }
                }
            });
        let weak = Rc::downgrade(self);
        self.list.sorted.connect_pending_notify(move |_| {
            if let Some(ui) = weak.upgrade() {
                ui.update();
            }
        });
        let weak = Rc::downgrade(self);
        self.list.view.connect_activate(move |_, pos| {
            if let Some(ui) = weak.upgrade() {
                ui.activate(pos);
            }
        });
        let weak = Rc::downgrade(self);
        self.list.grid.connect_activate(move |_, pos| {
            if let Some(ui) = weak.upgrade() {
                ui.activate(pos);
            }
        });
        let keys = gtk::EventControllerKey::new();
        keys.set_propagation_phase(gtk::PropagationPhase::Capture);
        let weak = Rc::downgrade(self);
        let window_ref = window.downgrade();
        keys.connect_key_pressed(move |_, k, _, mods| {
            let Some(ui) = weak.upgrade() else {
                return glib::Propagation::Proceed;
            };
            let u = &ui.ui;
            if !u.root.is_mapped() {
                return glib::Propagation::Proceed;
            }
            if ui.menu.borrow().as_ref().is_some_and(|p| p.is_visible()) {
                return glib::Propagation::Proceed;
            }
            let shift = mods.contains(Mod::SHIFT_MASK);
            let ctrl = mods.contains(Mod::CONTROL_MASK);
            let alt = mods.contains(Mod::ALT_MASK);
            let editing = window_ref
                .upgrade()
                .and_then(|w| gtk::prelude::GtkWindowExt::focus(&w))
                .is_some_and(|w| w.is::<gtk::Text>() || w.is::<gtk::Entry>());
            match k {
                Key::T if ctrl && shift => {
                    if let Some(tabs) = ui.tabs.upgrade() {
                        tabs.reopen();
                    }
                }
                Key::t if ctrl => ui.act(Action::Tab),
                Key::w if ctrl => {
                    if let Some(tabs) = ui.tabs.upgrade() {
                        tabs.close(&ui);
                    }
                }
                Key::Tab | Key::ISO_Left_Tab | Key::Page_Up | Key::Page_Down if ctrl => {
                    if let Some(tabs) = ui.tabs.upgrade() {
                        tabs.cycle(shift || k == Key::Page_Up);
                    }
                }
                Key::z if ctrl && !editing => ui.act(Action::Undo),
                Key::k if ctrl => ui.connect_server(),
                Key::F1 => ui.act(Action::Help),
                Key::N | Key::n if ctrl && shift => ui.act(Action::NewFolder),
                Key::n if ctrl => ui.act(Action::Window),
                Key::F2 if !editing => ui.act(Action::Rename),
                Key::Delete | Key::KP_Delete if !editing && !shift => ui.act(Action::Trash),
                Key::a if ctrl && !editing => ui.act(Action::SelectAll),
                Key::A if ctrl && shift && !editing => ui.act(Action::Invert),
                Key::d if ctrl && !editing => ui.act(Action::Duplicate),
                Key::s if ctrl && !editing => ui.act(Action::Pattern),
                Key::c if ctrl && alt && !editing => ui.act(Action::CopyPath),
                Key::F4 if !alt => ui.act(Action::Terminal),
                Key::F11 => ui.act(Action::Preview),
                Key::c if ctrl && !editing => ui.act(Action::Copy),
                Key::x if ctrl && !editing => ui.act(Action::Cut),
                Key::v if ctrl && !editing => ui.act(Action::Paste),
                Key::Return | Key::KP_Enter if alt && !editing => ui.act(Action::Properties),
                Key::Menu | Key::F10 if !editing && (k == Key::Menu || shift) => {
                    let pos = ui.list.first();
                    ui.context((pos < ui.list.sorted.n_items()).then_some(pos), 90., 50.);
                }
                Key::Return | Key::KP_Enter
                    if !editing
                        && !ctrl
                        && !alt
                        && window_ref
                            .upgrade()
                            .and_then(|w| gtk::prelude::GtkWindowExt::focus(&w))
                            .is_some_and(|w| w.is_ancestor(&ui.ui.stack)) =>
                {
                    ui.act(Action::Open)
                }
                Key::Down if editing && u.find.is_active() => ui.list.focus(),
                Key::q if ctrl => {
                    if let Some(w) = window_ref.upgrade() {
                        w.close()
                    }
                }
                Key::_1 if ctrl => u.grid.set_active(true),
                Key::_2 | Key::_3 if ctrl => u.grid.set_active(false),
                Key::_1 if alt => ui.sort(&ui.list.name),
                Key::_2 if alt => ui.sort(&ui.list.size),
                Key::_3 if alt => ui.sort(&ui.list.date),
                Key::l if ctrl => ui.edit(),
                Key::h if ctrl => {
                    ui.hidden.set(!ui.hidden.get());
                    ui.refilter();
                }
                Key::f | Key::i | Key::slash if (ctrl || k == Key::slash && !editing) => {
                    u.find.set_active(true);
                    u.search.grab_focus();
                }
                Key::o if ctrl && !editing => ui.act(Action::Open),
                Key::r if ctrl => ui.go(Move::Refresh),
                Key::F5 => ui.go(Move::Refresh),
                Key::F9 => u.side_toggle.set_active(!u.side_toggle.is_active()),
                Key::Left if alt => ui.go(Move::Back),
                Key::Right if alt => ui.go(Move::Forward),
                Key::Up if alt => ui.go(Move::Up),
                Key::Home if alt => ui.go(Move::To(gio::File::for_path(glib::home_dir()))),
                Key::BackSpace if !editing => ui.go(Move::Up),
                Key::space if !editing && !ctrl => u.inspect.set_active(!u.inspect.is_active()),
                Key::Escape => {
                    if u.find.is_active() {
                        u.find.set_active(false);
                    } else if u.path_stack.visible_child_name().as_deref() == Some("location") {
                        u.path_stack.set_visible_child_name("crumbs");
                        ui.list.focus();
                    } else if u.inspect.is_active() {
                        u.inspect.set_active(false);
                    } else {
                        ui.list.selection.unselect_all();
                    }
                }
                _ => return glib::Propagation::Proceed,
            }
            glib::Propagation::Stop
        });
        let weak = Rc::downgrade(self);
        self.ui.root.connect_unrealize(move |_| {
            if let Some(ui) = weak.upgrade() {
                ui.dismiss_menu();
            }
        });
        // The window controller also sees keys when a notebook tab has focus.
        self.ui.root.connect_destroy({
            let w = window.downgrade();
            let controller = keys.clone();
            move |_| {
                if let Some(w) = w.upgrade() {
                    w.remove_controller(&controller);
                }
            }
        });
        window.add_controller(keys);
    }

    fn sort(&self, column: &gtk::ColumnViewColumn) {
        let Some(sorter) = self
            .list
            .view
            .sorter()
            .and_downcast::<gtk::ColumnViewSorter>()
        else {
            return;
        };
        let reverse = sorter.primary_sort_column().as_ref() == Some(column)
            && sorter.primary_sort_order() == gtk::SortType::Ascending;
        self.list.view.sort_by_column(
            Some(column),
            if reverse {
                gtk::SortType::Descending
            } else {
                gtk::SortType::Ascending
            },
        );
        if self.metrics {
            eprintln!(
                "sort {} {}",
                column.title().unwrap_or_default(),
                if reverse { "desc" } else { "asc" }
            );
        }
    }

    fn connect_server(&self) {
        self.edit();
        self.ui.location.set_text("");
        self.ui
            .location
            .set_placeholder_text(Some("sftp://user@host/path"));
        self.ui
            .footer
            .set_label("SFTP  ·  SMB  ·  WebDAV (dav/davs)  ·  FTP(S)     Sign in when prompted");
    }

    fn edit(&self) {
        self.ui.find.set_active(false);
        let value = navigation::display(&self.history.borrow().here);
        self.ui
            .location
            .set_placeholder_text(Some("Folder or server URI"));
        self.ui.location.set_text(&value);
        self.ui.path_stack.set_visible_child_name("location");
        self.ui.location.grab_focus();
        self.ui.location.select_region(0, -1);
    }

    fn refilter(&self) {
        self.list.filter.changed(gtk::FilterChange::Different);
        if self.list.sorted.n_items() > 0 && self.list.selection.selection().is_empty() {
            self.list.selection.select_item(0, true);
        }
        self.update();
        if self.metrics {
            eprintln!("filter visible={}", self.list.sorted.n_items());
        }
    }

    pub fn activate(self: &Rc<Self>, pos: u32) {
        let Some(obj) = self.list.sorted.item(pos) else {
            return;
        };
        let r = row(&obj);
        if r.directory() {
            let path = self.history.borrow().here.child(&r.name);
            self.go(Move::To(path));
        } else if r.kind == gio::FileType::Regular {
            let file = self.history.borrow().here.child(&r.name);
            let context = self.ui.stack.display().app_launch_context();
            if self.software_default {
                context.unsetenv("GSK_RENDERER");
                context.unsetenv("GDK_DISABLE");
            }
            let weak = Rc::downgrade(self);
            gio::AppInfo::launch_default_for_uri_async(
                &file.uri(),
                Some(&context),
                gio::Cancellable::NONE,
                move |result| {
                    if let (Err(_), Some(ui)) = (result, weak.upgrade()) {
                        ui.ui
                            .footer
                            .set_label("Could not open file  ·  Space to preview");
                    }
                },
            );
        } else {
            self.list.selection.select_item(pos, true);
            self.ui.inspect.set_active(true);
        }
    }

    pub fn update_path(self: &Rc<Self>, path: &gio::File) {
        let home = gio::File::for_path(glib::home_dir());
        let label_for = |p: &gio::File| {
            if p.equal(&home) {
                return "Home".to_owned();
            }
            if p.parent().is_none() && !p.is_native() {
                return glib::Uri::parse(&p.uri(), glib::UriFlags::NONE)
                    .ok()
                    .and_then(|u| u.host())
                    .map(|host| clean(&host))
                    .unwrap_or_else(|| "Server".into());
            }
            p.basename()
                .map(|n| clean(&n.to_string_lossy()))
                .unwrap_or_else(|| "/".into())
        };
        self.title.set_label(&label_for(path));
        self.title
            .set_tooltip_text(Some(&clean(&navigation::display(path))));
        let h = self.history.borrow();
        let u = &self.ui;
        u.back.set_sensitive(!h.past.is_empty());
        u.forward.set_sensitive(!h.future.is_empty());
        u.up.set_sensitive(path.parent().is_some());
        for (p, b) in &u.places {
            if gio::File::for_path(p).equal(path) {
                b.add_css_class("current")
            } else {
                b.remove_css_class("current")
            }
        }
        clear(&u.crumbs);
        let mut parts = vec![];
        for p in std::iter::successors(Some(path.clone()), |p| p.parent()).take(3) {
            let end = p.equal(&home);
            parts.push(p);
            if end {
                break;
            }
        }
        for (i, p) in parts.into_iter().rev().enumerate() {
            if i > 0 {
                let arrow = gtk::Image::from_icon_name("go-next-symbolic");
                arrow.set_pixel_size(12);
                arrow.add_css_class("secondary");
                u.crumbs.append(&arrow);
            }
            let name = label_for(&p);
            let b = gtk::Button::new();
            let label = gtk::Label::builder()
                .label(&name)
                .max_width_chars(18)
                .ellipsize(gtk::pango::EllipsizeMode::Middle)
                .build();
            b.set_child(Some(&label));
            b.set_tooltip_text(Some(&clean(&navigation::display(&p))));
            b.add_css_class("crumb");
            if p.equal(path) {
                b.add_css_class("last");
                self.on(&b, |ui| ui.edit());
            } else {
                self.on(&b, move |ui| ui.go(Move::To(p.clone())));
            }
            u.crumbs.append(&b);
        }
    }

    fn preview(self: &Rc<Self>) {
        let epoch = self.preview_epoch.get() + 1;
        self.preview_epoch.set(epoch);
        let pane = &self.ui.preview;
        clear(pane);
        if !self.ui.inspect.is_active() {
            return;
        }
        let Some(obj) = self.list.selected_item() else {
            pane.append(&label("Select an item", "secondary"));
            return;
        };
        let r = row(&obj);
        let icon = gtk::Image::from_icon_name(r.icon());
        icon.set_pixel_size(36);
        icon.add_css_class("folder");
        pane.append(&icon);
        pane.append(&label(&r.label, "preview-title"));
        let kind = match r.kind {
            gio::FileType::Directory => "Folder".to_owned(),
            gio::FileType::SymbolicLink => "Symbolic link".into(),
            gio::FileType::Regular => r.size_text(),
            _ => "Special file".into(),
        };
        pane.append(&label(&format!("{kind}\n{}", r.date()), "secondary"));
        if r.kind != gio::FileType::Regular || self.preview_busy.get() {
            return;
        }
        let Some(base) = navigation::local(&self.history.borrow().here) else {
            pane.append(&label(
                "Remote file · Open to view in its default application",
                "secondary",
            ));
            return;
        };
        let path = base.join(&r.name);
        let weak = Rc::downgrade(self);
        self.preview_busy.set(true);
        glib::spawn_future_local(async move {
            let result = gio::spawn_blocking(move || preview::read(&path)).await;
            let Some(ui) = weak.upgrade() else { return };
            ui.preview_busy.set(false);
            if ui.preview_epoch.get() != epoch {
                ui.preview();
                return;
            }
            let pane = &ui.ui.preview;
            let kind = match result.unwrap_or(Preview::Note("Preview unavailable")) {
                Preview::Note(note) => {
                    pane.append(&label(note, "secondary"));
                    "note"
                }
                Preview::Text(text) => {
                    let l = label(&text, "text-preview");
                    l.set_selectable(true);
                    l.set_xalign(0.);
                    pane.append(&l);
                    "text"
                }
                Preview::Image(w, h, pixels) => {
                    let texture = gdk::MemoryTexture::new(
                        w as i32,
                        h as i32,
                        gdk::MemoryFormat::R8g8b8a8,
                        &glib::Bytes::from_owned(pixels),
                        w as usize * 4,
                    );
                    let image = gtk::Picture::for_paintable(&texture);
                    image.set_can_shrink(true);
                    image.set_height_request(190);
                    pane.append(&image);
                    "image"
                }
            };
            if ui.metrics {
                eprintln!("preview {kind}");
            }
        });
    }
}

fn label(text: &str, class: &str) -> gtk::Label {
    let l = gtk::Label::builder()
        .label(text)
        .wrap(true)
        .wrap_mode(gtk::pango::WrapMode::WordChar)
        .max_width_chars(28)
        .build();
    l.add_css_class(class);
    l
}
