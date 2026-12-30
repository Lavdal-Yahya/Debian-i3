//! Keep each tab's monitor, history, selection, and scroll position independent.
use super::*;

pub struct Tabs {
    book: gtk::Notebook,
    window: glib::WeakRef<gtk::ApplicationWindow>,
    pages: RefCell<Vec<Rc<Browser>>>,
    closed: RefCell<Vec<gio::File>>,
    pub undo: RefCell<Vec<undo::Undo>>,
    pub cut: Rc<RefCell<Option<gtk::gdk::ContentProvider>>>,
    software_default: bool,
}

impl Tabs {
    pub fn attach(window: &gtk::ApplicationWindow, path: &gio::File, software_default: bool) {
        let book = gtk::Notebook::builder()
            .show_border(false)
            .scrollable(true)
            .build();
        window.set_child(Some(&book));
        let tabs = Rc::new(Self {
            book,
            window: window.downgrade(),
            pages: Default::default(),
            closed: Default::default(),
            undo: Default::default(),
            cut: Default::default(),
            software_default,
        });
        tabs.open(path, false);
        window.present();
        window.connect_close_request(move |_| {
            for page in tabs.pages.borrow().iter() {
                if page.working.get() {
                    tabs.book
                        .set_current_page(tabs.book.page_num(&page.ui.root));
                    page.ui
                        .footer
                        .set_label("Wait for this operation to finish before closing");
                    return glib::Propagation::Stop;
                }
            }
            for page in tabs.pages.borrow().iter() {
                page.stop();
            }
            glib::Propagation::Proceed
        });
    }

    pub fn open(self: &Rc<Self>, path: &gio::File, grid: bool) {
        let Some(window) = self.window.upgrade() else {
            return;
        };
        let page = Browser::page(self, self.software_default);
        let label = gtk::Box::new(gtk::Orientation::Horizontal, 4);
        let close = gtk::Button::from_icon_name("window-close-symbolic");
        close.set_tooltip_text(Some("Close tab  ·  Ctrl+W"));
        label.append(&page.title);
        label.append(&close);
        page.on(&close, |page| {
            if let Some(tabs) = page.tabs.upgrade() {
                tabs.close(page);
            }
        });
        let index = self.book.append_page(&page.ui.root, Some(&label));
        self.book.set_show_tabs(index > 0);
        self.book.set_current_page(Some(index));
        page.connect(&window);
        page.ui.grid.set_active(grid);
        page.go(Move::To(path.to_owned()));
        if page.metrics {
            eprintln!("tabs={}", index + 1);
        }
        self.pages.borrow_mut().push(page);
        self.update_undo();
    }

    pub fn close(&self, page: &Rc<Browser>) {
        if page.working.get() {
            page.ui
                .footer
                .set_label("Wait for the operation to finish before closing");
            return;
        }
        if self.book.n_pages() == 1 {
            if let Some(window) = self.window.upgrade() {
                window.close();
            }
            return;
        }
        let Some(i) = self.book.page_num(&page.ui.root) else {
            return;
        };
        page.stop();
        self.closed
            .borrow_mut()
            .push(page.history.borrow().here.clone());
        self.book.remove_page(Some(i));
        self.pages.borrow_mut().remove(i as usize);
        self.book.set_show_tabs(self.book.n_pages() > 1);
        if page.metrics {
            eprintln!("tabs={}", self.book.n_pages());
        }
    }

    pub fn reopen(self: &Rc<Self>) {
        let path = self.closed.borrow_mut().pop();
        if let Some(path) = path {
            self.open(&path, false);
        }
    }

    pub fn busy(&self) -> bool {
        self.pages.borrow().iter().any(|page| page.working.get())
    }
    pub fn update_undo(&self) {
        let stack = self.undo.borrow();
        for page in self.pages.borrow().iter() {
            page.ui
                .undo
                .set_sensitive(!stack.is_empty() && !self.busy());
            page.ui.undo.set_tooltip_text(Some(
                &stack
                    .last()
                    .map(|u| format!("Undo {}  ·  Ctrl+Z", u.label))
                    .unwrap_or_else(|| "Nothing to undo".into()),
            ));
        }
    }

    pub fn cycle(&self, back: bool) {
        let n = self.book.n_pages();
        let i = self.book.current_page().unwrap_or(0);
        self.book
            .set_current_page(Some((i + if back { n - 1 } else { 1 }) % n));
    }
}
