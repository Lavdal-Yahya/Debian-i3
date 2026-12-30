use gtk::{gio, glib, prelude::*};
use std::{cell::Ref, cmp::Ordering, path::PathBuf};

pub const ATTRS:&str="standard::name,standard::display-name,standard::type,standard::size,standard::is-hidden,standard::is-symlink,time::modified";

#[derive(Debug, PartialEq)]
pub struct Row {
    pub name: PathBuf,
    pub label: String,
    pub key: String,
    pub kind: gio::FileType,
    pub hidden: bool,
    pub size: i64,
    pub modified: u64,
}

pub fn clean(s: &str) -> String {
    s.chars()
        .map(|c| {
            if c.is_control() || matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}') {
                '�'
            } else {
                c
            }
        })
        .collect()
}

impl Row {
    pub fn new(info: gio::FileInfo) -> Self {
        let name = info.name();
        let label = clean(&info.display_name());
        let key = label.to_lowercase();
        let hidden = (info.has_attribute("standard::is-hidden") && info.is_hidden())
            || name.as_os_str().as_encoded_bytes().starts_with(b".");
        let kind = if info.has_attribute("standard::is-symlink") && info.is_symlink() {
            gio::FileType::SymbolicLink
        } else {
            info.file_type()
        };
        Self {
            name,
            label,
            key,
            kind,
            hidden,
            size: if info.has_attribute("standard::size") {
                info.size()
            } else {
                -1
            },
            modified: info.attribute_uint64("time::modified"),
        }
    }
    pub fn directory(&self) -> bool {
        self.kind == gio::FileType::Directory
    }
    pub fn icon(&self) -> &'static str {
        match self.kind {
            gio::FileType::Directory => "folder-symbolic",
            gio::FileType::SymbolicLink => "emblem-symbolic-link-symbolic",
            gio::FileType::Regular => match self
                .name
                .extension()
                .and_then(|s| s.to_str())
                .unwrap_or_default()
                .to_ascii_lowercase()
                .as_str()
            {
                "jpg" | "jpeg" | "png" | "gif" | "svg" | "webp" => "image-x-generic-symbolic",
                "mp3" | "ogg" | "flac" | "wav" => "audio-x-generic-symbolic",
                "mp4" | "mkv" | "webm" => "video-x-generic-symbolic",
                "zip" | "gz" | "xz" | "tar" | "7z" => "package-x-generic-symbolic",
                "rs" | "toml" | "py" | "sh" | "css" | "html" | "js" | "json" => {
                    "text-x-generic-symbolic"
                }
                _ => "text-x-generic-symbolic",
            },
            _ => "dialog-information-symbolic",
        }
    }
    pub fn size_text(&self) -> String {
        if self.kind == gio::FileType::Regular && self.size >= 0 {
            glib::format_size(self.size.max(0) as u64).to_string()
        } else {
            "—".into()
        }
    }
    pub fn date(&self) -> String {
        if self.modified == 0 {
            return "—".into();
        }
        glib::DateTime::from_unix_local(self.modified as i64)
            .ok()
            .and_then(|d| d.format("%d %b %Y  %H:%M").ok())
            .map(|s| s.to_string())
            .unwrap_or_else(|| "—".into())
    }
}

pub fn row(obj: &glib::Object) -> Ref<'_, Row> {
    obj.downcast_ref::<glib::BoxedAnyObject>()
        .unwrap()
        .borrow::<Row>()
}

#[derive(Clone, Copy)]
enum Field {
    Name,
    Size,
    Modified,
}

impl Field {
    fn compare(self, a: &Row, b: &Row) -> Ordering {
        let cmp = match self {
            Self::Name => b.directory().cmp(&a.directory()),
            Self::Size => a.size.cmp(&b.size),
            Self::Modified => a.modified.cmp(&b.modified),
        };
        cmp.then_with(|| a.key.cmp(&b.key))
            .then_with(|| a.name.cmp(&b.name))
    }
}

fn factory(field: Field, grid: bool, owner: Owner) -> gtk::SignalListItemFactory {
    let factory = gtk::SignalListItemFactory::new();
    factory.connect_setup(move |_, obj| {
        let item = obj.downcast_ref::<gtk::ListItem>().unwrap();
        let label = gtk::Label::builder()
            .ellipsize(gtk::pango::EllipsizeMode::End)
            .xalign(0.)
            .hexpand(true)
            .build();
        let content = gtk::Box::new(
            if grid {
                gtk::Orientation::Vertical
            } else {
                gtk::Orientation::Horizontal
            },
            if grid { 7 } else { 11 },
        );
        if grid {
            content.set_width_request(108);
            content.set_height_request(88);
            content.set_valign(gtk::Align::Center);
            label.set_xalign(0.5);
            label.set_max_width_chars(15);
            label.set_width_chars(10);
        } else {
            content.set_height_request(32);
        }
        // GTK recycles list items when scrolling and sorting.
        item.connect_position_notify(|item| {
            if let Some(child) = item.child() {
                child.set_widget_name(&format!("entry-{}", item.position()));
            }
        });
        if matches!(field, Field::Name) {
            let icon = gtk::Image::new();
            icon.set_pixel_size(if grid { 48 } else { 19 });
            if !grid {
                label.set_halign(gtk::Align::Start);
            }
            for widget in [icon.upcast_ref::<gtk::Widget>(), label.upcast_ref()] {
                let drag_icon = icon.downgrade();
                let weak = item.downgrade();
                let owner = owner.clone();
                let source = gtk::DragSource::new();
                source.set_actions(gtk::gdk::DragAction::COPY);
                source.connect_drag_begin(move |source, _| {
                    if let Some(icon) = drag_icon.upgrade() {
                        source.set_icon(Some(&gtk::WidgetPaintable::new(Some(&icon))), 8, 8);
                    }
                });
                source.connect_prepare(move |_, _, _| {
                    owner
                        .get()?
                        .upgrade()?
                        .drag_data(weak.upgrade()?.position())
                });
                widget.add_controller(source);
            }
            content.append(&icon);
        } else {
            label.add_css_class("secondary");
        }
        content.append(&label);
        item.set_child(Some(&content));
    });
    factory.connect_bind(move |_, obj| {
        let item = obj.downcast_ref::<gtk::ListItem>().unwrap();
        let Some(object) = item.item() else { return };
        let r = row(&object);
        let content = item.child().unwrap();
        content.set_widget_name(&format!("entry-{}", item.position()));
        let label = content.last_child().and_downcast::<gtk::Label>().unwrap();
        match field {
            Field::Name => {
                let icon = content.first_child().and_downcast::<gtk::Image>().unwrap();
                icon.set_icon_name(Some(r.icon()));
                icon.set_css_classes(&[if r.directory() { "folder" } else { "secondary" }]);
                label.set_label(&r.label);
                label.set_tooltip_text(
                    (grid || r.label.chars().count() > 35).then_some(r.label.as_str()),
                );
                content.set_opacity(if r.hidden { 0.7 } else { 1. });
            }
            Field::Size => label.set_label(&r.size_text()),
            Field::Modified => label.set_label(&r.date()),
        }
    });
    factory
}

type Owner = std::rc::Rc<std::cell::OnceCell<std::rc::Weak<super::Browser>>>;

fn column(field: Field, title: &str, owner: Owner) -> gtk::ColumnViewColumn {
    let factory = factory(field, false, owner);
    let col = gtk::ColumnViewColumn::new(Some(title), Some(factory));
    col.set_sorter(Some(&gtk::CustomSorter::new(move |a, b| {
        field.compare(&row(a), &row(b)).into()
    })));
    col.set_resizable(true);
    col
}

pub struct Listing {
    pub store: gio::ListStore,
    pub filter: gtk::CustomFilter,
    pub sorted: gtk::SortListModel,
    pub selection: gtk::MultiSelection,
    pub grid: gtk::GridView,
    pub owner: Owner,
    pub view: gtk::ColumnView,
    pub name: gtk::ColumnViewColumn,
    pub size: gtk::ColumnViewColumn,
    pub date: gtk::ColumnViewColumn,
}

impl Listing {
    pub fn new(filter: gtk::CustomFilter) -> Self {
        let store = gio::ListStore::new::<glib::BoxedAnyObject>();
        let filtered = gtk::FilterListModel::new(Some(store.clone()), Some(filter.clone()));
        let sorted = gtk::SortListModel::new(Some(filtered), None::<gtk::Sorter>);
        sorted.set_incremental(true);
        let selection = gtk::MultiSelection::new(Some(sorted.clone()));
        let view = gtk::ColumnView::new(Some(selection.clone()));
        view.set_reorderable(false);
        view.set_enable_rubberband(true);
        let owner = Owner::default();
        let grid = gtk::GridView::new(
            Some(selection.clone()),
            Some(factory(Field::Name, true, owner.clone())),
        );
        grid.set_min_columns(1);
        grid.set_max_columns(30);
        grid.set_enable_rubberband(true);
        view.set_hexpand(true);
        view.set_vexpand(true);
        let name = column(Field::Name, "Name", owner.clone());
        let size = column(Field::Size, "Size", owner.clone());
        let date = column(Field::Modified, "Modified", owner.clone());
        name.set_expand(true);
        size.set_fixed_width(104);
        date.set_fixed_width(184);
        for c in [&name, &size, &date] {
            view.append_column(c);
        }
        sorted.set_sorter(view.sorter().as_ref());
        view.sort_by_column(Some(&name), gtk::SortType::Ascending);
        Self {
            store,
            filter,
            sorted,
            selection,
            view,
            grid,
            owner,
            name,
            size,
            date,
        }
    }
    pub fn first(&self) -> u32 {
        self.selection.selection().minimum()
    }
    pub fn selected_item(&self) -> Option<glib::Object> {
        self.sorted.item(self.first())
    }
    pub fn focus(&self) {
        let pos = self.first();
        if self.grid.is_mapped() {
            self.grid.grab_focus();
            if pos < self.sorted.n_items() {
                self.grid.scroll_to(pos, gtk::ListScrollFlags::FOCUS, None);
            }
        } else {
            self.view.grab_focus();
            if pos < self.sorted.n_items() {
                self.view
                    .scroll_to(pos, None, gtk::ListScrollFlags::FOCUS, None);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn names_are_data() {
        assert_eq!(clean("hello\n\u{202e}abc"), "hello��abc");
        let fi = gio::FileInfo::new();
        fi.set_display_name("label");
        fi.set_name(".actual");
        fi.set_is_hidden(false);
        fi.set_is_symlink(false);
        fi.set_size(0);
        fi.set_file_type(gio::FileType::Regular);
        let r = Row::new(fi);
        assert!(r.hidden);
        assert_eq!(r.name, PathBuf::from(".actual"));
        assert_eq!(r.label, "label");
    }
}
