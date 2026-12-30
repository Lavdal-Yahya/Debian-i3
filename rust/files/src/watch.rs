//! A monitor event never navigates, clears the store or takes keyboard focus.
use super::*;
use std::collections::BTreeMap;

impl Browser {
    pub fn watch(self: &Rc<Self>, generation: u64) {
        let root = self.history.borrow().here.clone();
        let weak = Rc::downgrade(self);
        if let Ok(m) = root.monitor_directory(
            gio::FileMonitorFlags::WATCH_MOVES,
            Some(&*self.cancel.borrow()),
        ) {
            m.connect_changed(move |_, file, other, _| {
                let Some(ui) = weak.upgrade().filter(|u| u.generation.get() == generation) else {
                    return;
                };
                for f in std::iter::once(file).chain(other) {
                    if f.parent().is_some_and(|p| p.equal(&root)) {
                        if let Some(path) = f.path() {
                            ui.changes.borrow_mut().insert(path);
                        }
                    } else if f.equal(&root) && !file.query_exists(gio::Cancellable::NONE) {
                        ui.ui
                            .footer
                            .set_label("Folder moved or removed  ·  F5 to retry");
                    }
                }
                ui.schedule_refresh();
            });
            self.monitor.replace(Some(m));
        }
    }

    // Coalesce bursts without indefinitely deferring updates in a busy folder.
    pub fn schedule_refresh(self: &Rc<Self>) {
        if self.loading.get()
            || self.syncing.get()
            || self.refresh.borrow().is_some()
            || self.changes.borrow().is_empty()
        {
            return;
        }
        let weak = Rc::downgrade(self);
        self.refresh.replace(Some(glib::timeout_add_local_once(
            Duration::from_millis(160),
            move || {
                if let Some(ui) = weak.upgrade() {
                    ui.refresh.take();
                    ui.sync_changes();
                }
            },
        )));
    }

    fn sync_changes(self: &Rc<Self>) {
        self.syncing.set(true);
        let paths = self.changes.take();
        let generation = self.generation.get();
        let weak = Rc::downgrade(self);
        glib::spawn_future_local(async move {
            let updates = gio::spawn_blocking(move || {
                let mut updates = BTreeMap::new();
                for path in paths {
                    let Some(name) = path.file_name() else {
                        continue;
                    };
                    let value = match gio::File::for_path(&path).query_info(
                        model::ATTRS,
                        gio::FileQueryInfoFlags::NOFOLLOW_SYMLINKS,
                        gio::Cancellable::NONE,
                    ) {
                        Ok(info) => Some(Row::new(info)),
                        Err(e) if e.matches(gio::IOErrorEnum::NotFound) => None,
                        Err(_) => continue,
                    };
                    updates.insert(PathBuf::from(name), value);
                }
                updates
            })
            .await;
            let Some(ui) = weak.upgrade().filter(|u| u.generation.get() == generation) else {
                return;
            };
            ui.syncing.set(false);
            if let Ok(mut updates) = updates {
                let list = &ui.list;
                let mut restore = Vec::new();
                let mut changed = false;
                for i in (0..list.store.n_items()).rev() {
                    if updates.is_empty() {
                        break;
                    }
                    let old = list.store.item(i).unwrap();
                    let Some(new) = updates.remove(&row(&old).name) else {
                        continue;
                    };
                    match new {
                        None => list.store.remove(i),
                        Some(r) if r == *row(&old) => continue,
                        Some(r) => {
                            let replacement = glib::BoxedAnyObject::new(r);
                            if ui.selected_objects().any(|obj| obj == old) {
                                restore.push(replacement.clone());
                            }
                            list.store.splice(i, 1, &[replacement]);
                        }
                    }
                    changed = true;
                }
                let add: Vec<_> = updates
                    .into_values()
                    .flatten()
                    .map(glib::BoxedAnyObject::new)
                    .collect();
                if !add.is_empty() {
                    list.store.splice(list.store.n_items(), 0, &add);
                    changed = true;
                }
                for item in restore {
                    if let Some(i) = (0..list.sorted.n_items())
                        .find(|&i| list.sorted.item(i).as_ref() == Some(item.upcast_ref()))
                    {
                        list.selection.select_item(i, false);
                    }
                }
                if changed {
                    ui.update();
                    if ui.metrics {
                        eprintln!(
                            "patch generation={generation} visible={}",
                            list.sorted.n_items()
                        );
                    }
                }
            }
            ui.schedule_refresh();
        });
    }
}
