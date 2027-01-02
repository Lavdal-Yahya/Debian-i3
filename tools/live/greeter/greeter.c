// Risha login. LightDM handles authentication, session launch and power policy.
#include <gtk/gtk.h>
#include <lightdm.h>
#include <string.h>
#include <sys/resource.h>

#define FEATHER "/usr/share/risha/feather.png"
static LightDMGreeter *dm;
static GtkWidget *window, *card, *account, *manual, *response_entry, *submit, *status,
                 *session_label, *clock_label, *sessions, *actions;
static char *selected, *session, *state;
static gboolean switching, waiting, starting;
static double scale;
static GQueue prompts = G_QUEUE_INIT;

static int px(int n) { return (int)(n * scale + 0.5); }

static void place(GtkWidget *w, int x, int y, int width, int height, const char *name) {
    gtk_widget_set_name(w, name);
    gtk_widget_set_size_request(w, px(width), px(height));
    gtk_fixed_put(GTK_FIXED(card), w, px(x), px(y));
}

static void message(const char *text) {
    gtk_label_set_text(GTK_LABEL(status), text);
}

static gboolean tick(gpointer unused) {
    g_autoptr(GDateTime) now = g_date_time_new_now_local();
    g_autofree char *time = g_date_time_format(now, "%H:%M");
    gtk_label_set_text(GTK_LABEL(clock_label), time);
    g_timeout_add_seconds(60 - g_date_time_get_second(now), tick, NULL);
    return G_SOURCE_REMOVE;
}

static void inputs(gboolean enabled) {
    waiting = enabled;
    gtk_widget_set_sensitive(response_entry, enabled);
    gtk_widget_set_sensitive(submit, enabled);
    if (enabled) gtk_widget_grab_focus(response_entry);
}

static void begin(void) {
    inputs(FALSE);
    gtk_entry_set_text(GTK_ENTRY(response_entry), "");
    g_queue_clear_full(&prompts, g_free);
    if (lightdm_greeter_get_in_authentication(dm)) {
        switching = TRUE;
        if (!lightdm_greeter_cancel_authentication(dm, NULL))
            message("Unable to switch account");
    } else if (!selected) {
        gtk_widget_grab_focus(manual);
    } else if (!lightdm_greeter_authenticate(dm, selected, NULL)) {
        message("Login unavailable. Press Escape to retry.");
    }
}

static void choose(const char *name) {
    if (starting || switching) return;
    g_free(selected);
    selected = g_strdup(name);
    gtk_widget_set_visible(account, name != NULL);
    gtk_widget_set_visible(manual, name == NULL);
    gtk_entry_set_text(GTK_ENTRY(manual), "");
    if (name) {
        gtk_button_set_label(GTK_BUTTON(account), name);
        GtkLabel *label = GTK_LABEL(gtk_bin_get_child(GTK_BIN(account)));
        gtk_label_set_ellipsize(label,PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(label,10);
    }
    message("");
    begin();
}

static void user_clicked(GtkWidget *item, gpointer data) { choose(data); }

static void manual_enter(GtkEntry *entry, gpointer data) {
    const char *name = gtk_entry_get_text(entry);
    if (*name) choose(name);
}

static void next_prompt(void) {
    g_autofree char *text = g_queue_pop_head(&prompts);
    if (!text) return;
    gtk_entry_set_placeholder_text(GTK_ENTRY(response_entry), text);
    if (g_ascii_strcasecmp(text, "Password:") && g_ascii_strcasecmp(text, "Password"))
        message(text);
    inputs(TRUE);
}

static void prompt(LightDMGreeter *g, const char *text, LightDMPromptType type, gpointer data) {
    if (switching) return;
    // Keep all PAM answers masked, including follow-up and one-time codes.
    g_queue_push_tail(&prompts, g_strstrip(g_strdup(text)));
    if (!waiting) next_prompt();
}

static void info(LightDMGreeter *g, const char *text, LightDMMessageType type, gpointer data) {
    if (!switching) message(text);
}

static void answer(GtkWidget *widget, gpointer data) {
    if (!waiting || switching || starting) return;
    inputs(FALSE);
    message("");
    gboolean ok = lightdm_greeter_respond(dm, gtk_entry_get_text(GTK_ENTRY(response_entry)), NULL);
    gtk_entry_set_text(GTK_ENTRY(response_entry), "");
    if (!ok) message("Login unavailable. Press Escape to retry.");
    else next_prompt();
}

static void complete(LightDMGreeter *g, gpointer data) {
    if (switching) {
        switching = FALSE;
        begin();
        return;
    }
    if (!lightdm_greeter_get_is_authenticated(g)) {
        message("Login failed. Try again.");
        begin();
        return;
    }
    starting = TRUE;
    inputs(FALSE);
    // A successful session request can terminate the greeter immediately.
    const char *user = lightdm_greeter_get_authentication_user(g);
    if (user && !lightdm_greeter_get_hide_users_hint(g))
        g_file_set_contents(state, user, -1, NULL);
    if (!lightdm_greeter_start_session_sync(g, session, NULL)) {
        starting = FALSE;
        message("Session failed. Choose another session.");
        begin();
    }
}

static void set_session(GtkWidget *item, gpointer data) {
    g_free(session);
    session = g_strdup(data);
    gtk_label_set_text(GTK_LABEL(session_label), session);
    if (waiting) gtk_widget_grab_focus(response_entry);
}

static void power(GtkWidget *item, gpointer data) {
    const char *label = data;
    GtkWidget *dialog = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL,
        GTK_MESSAGE_QUESTION, GTK_BUTTONS_CANCEL, "%s?", label);
    gtk_dialog_add_button(GTK_DIALOG(dialog), label, GTK_RESPONSE_OK);
    gtk_dialog_set_default_response(GTK_DIALOG(dialog), GTK_RESPONSE_CANCEL);
    int result = gtk_dialog_run(GTK_DIALOG(dialog));
    gtk_widget_destroy(dialog);
    if (result != GTK_RESPONSE_OK) return;
    gboolean ok = !strcmp(label,"Restart") ? lightdm_restart(NULL) :
                  !strcmp(label,"Suspend") ? lightdm_suspend(NULL) : lightdm_shutdown(NULL);
    if (!ok) message("Power action unavailable");
}

static void layout(GtkWidget *item, gpointer data) {
    lightdm_set_layout(data);
    if (waiting) gtk_widget_grab_focus(response_entry);
}

static GtkWidget *add(GtkWidget *menu, const char *label, GCallback cb, gpointer data) {
    GtkWidget *item = gtk_menu_item_new_with_label(label);
    if (cb) g_signal_connect(item, "activate", cb, data);
    gtk_menu_shell_append(GTK_MENU_SHELL(menu), item);
    gtk_widget_show(item);
    return item;
}

static gboolean symbol(GtkWidget *w, cairo_t *cr, gpointer data) {
    double x = gtk_widget_get_allocated_width(w)/2., y = gtk_widget_get_allocated_height(w)/2.;
    cairo_translate(cr, x, y);
    cairo_scale(cr, scale, scale);
    cairo_set_source_rgb(cr, .713, .627, .478);
    if (!strcmp(data,"avatar")) {
        cairo_set_source_rgb(cr, .098, .09, .078);
        cairo_arc(cr,0,0,82,0,2*G_PI);
        cairo_fill_preserve(cr);
        cairo_clip(cr);
        cairo_set_source_rgb(cr, .16, .145, .122);
        cairo_arc(cr,0,-17,28,0,2*G_PI);
        cairo_fill(cr);
        cairo_arc(cr,0,70,46,G_PI,2*G_PI);
        cairo_fill(cr);
    } else if (!strcmp(data,"arrow")) {
        cairo_move_to(cr,-10,-14); cairo_line_to(cr,12,0);
        cairo_line_to(cr,-10,14); cairo_line_to(cr,-4,0);
        cairo_close_path(cr); cairo_fill(cr);
    } else {
        cairo_set_line_width(cr,5);
        cairo_move_to(cr,-12,-6); cairo_line_to(cr,0,6); cairo_line_to(cr,12,-6);
        cairo_stroke(cr);
    }
    return FALSE;
}

static GtkWidget *icon(char *type) {
    GtkWidget *w = gtk_drawing_area_new();
    g_signal_connect(w, "draw", G_CALLBACK(symbol), type);
    return w;
}

static GtkWidget *dropdown(int y, const char *title, GtkWidget *menu) {
    GtkWidget *button = gtk_menu_button_new(), *box = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,0);
    GtkWidget *label = gtk_label_new(title), *arrow = icon("down");
    gtk_label_set_xalign(GTK_LABEL(label),0);
    gtk_label_set_ellipsize(GTK_LABEL(label),PANGO_ELLIPSIZE_END);
    gtk_widget_set_size_request(arrow,px(49),px(48));
    gtk_box_pack_start(GTK_BOX(box),label,TRUE,TRUE,px(15));
    gtk_box_pack_end(GTK_BOX(box),arrow,FALSE,FALSE,0);
    gtk_container_add(GTK_CONTAINER(button),box);
    gtk_menu_button_set_popup(GTK_MENU_BUTTON(button),menu);
    place(button,41,y,245,48,"choice");
    return label;
}

static gboolean key(GtkWidget *w, GdkEventKey *e, gpointer data) {
    if (e->keyval == GDK_KEY_Escape && !starting && !switching) {
        if (!selected && gtk_menu_button_get_popup(GTK_MENU_BUTTON(account))) {
            gtk_widget_show(account);
            gtk_widget_hide(manual);
            gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(account),TRUE);
        } else begin();
        return TRUE;
    }
    if (e->keyval == GDK_KEY_F4)
        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(actions),TRUE);
    else if (e->keyval == GDK_KEY_F2)
        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(sessions),TRUE);
    else return FALSE;
    return TRUE;
}

static void style(void) {
    g_autoptr(GtkCssProvider) css = gtk_css_provider_new();
    g_autofree char *rules = g_strdup_printf(
        "* { font-family: Inter, sans-serif; font-size: %dpx; color: #b5a07a; "
        "text-shadow: none; box-shadow: none; border-radius: 0; }"
        "#screen { background: black; } #card { background: #221f1b; }"
        "#sidebar, menu { background: #191714; }"
        "button, entry { background: #29251f; border: 0; min-height: 0; min-width: 0; padding: 0; }"
        "button:hover, button:checked, menuitem:hover { background: #463d30; }"
        "entry:focus, button:focus { box-shadow: inset 0 -1px #b5a07a; }"
        "entry selection { background: #463d30; } entry { caret-color: #eddbb8; }"
        "entry placeholder { color: #b5a07a; } menuitem { padding: 5px 12px; }"
        "#notice { font-size: %dpx; color: #eddbb8; }"
        "#send { background: #29251f; } #send:hover { background: #463d30; }",
        MAX(13,px(26)), MAX(12,px(21)));
    gtk_css_provider_load_from_data(css,rules,-1,NULL);
    gtk_style_context_add_provider_for_screen(gdk_screen_get_default(), GTK_STYLE_PROVIDER(css),
                                               GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
}

static void fill_layouts(GtkWidget *menu, gpointer unused) {
    if (g_object_get_data(G_OBJECT(menu),"loaded")) return;
    for (GList *p=lightdm_get_layouts(); p; p=p->next)
        add(menu,lightdm_layout_get_description(p->data),G_CALLBACK(layout),p->data);
    g_object_set_data(G_OBJECT(menu),"loaded",GINT_TO_POINTER(1));
}

static void sidebar(void) {
    place(gtk_event_box_new(),0,0,330,706,"sidebar");
    g_autofree char *exe = g_file_read_link("/proc/self/exe",NULL);
    g_autofree char *dir = g_path_get_dirname(exe);
    g_autofree char *local = g_build_filename(dir,"feather.png",NULL);
    g_autoptr(GdkPixbuf) logo = gdk_pixbuf_new_from_file_at_scale(
        g_file_test(local,G_FILE_TEST_IS_REGULAR) ? local : FEATHER,px(208),px(208),TRUE,NULL);
    if (!logo) g_error("Missing feather artwork");
    place(gtk_image_new_from_pixbuf(logo),77,46,208,208,"logo");
    GtkWidget *menu = gtk_menu_new();
    session_label = dropdown(353,"i3",menu);
    sessions = gtk_widget_get_parent(gtk_widget_get_parent(session_label));
    const char *preferred = lightdm_greeter_get_default_session_hint(dm);
    for (GList *p=lightdm_get_sessions(); p; p=p->next) {
        const char *key = lightdm_session_get_key(p->data);
        add(menu,key,G_CALLBACK(set_session),(gpointer)key);
        if (!session || !g_strcmp0(key,preferred ? preferred : "i3"))
            set_session(NULL,(gpointer)key);
    }
    menu = gtk_menu_new();
    GtkWidget *label = dropdown(425,"Shutdown",menu);
    actions = gtk_widget_get_parent(gtk_widget_get_parent(label));
    const char *names[] = {"Shutdown","Restart","Suspend"};
    for (unsigned i=0;i<G_N_ELEMENTS(names);i++)
        add(menu,names[i],G_CALLBACK(power),(gpointer)names[i]);
    GtkWidget *layouts = gtk_menu_new();
    gtk_menu_item_set_submenu(GTK_MENU_ITEM(add(menu,"Keyboard",NULL,NULL)),layouts);
    g_signal_connect(layouts,"show",G_CALLBACK(fill_layouts),NULL);
    g_autofree char *zone = g_file_read_link("/etc/localtime",NULL);
    g_autofree char *city = g_path_get_basename(zone ? zone : "Local");
    g_strdelimit(city,"_",' ');
    label = gtk_label_new(city);
    gtk_label_set_ellipsize(GTK_LABEL(label),PANGO_ELLIPSIZE_END);
    gtk_label_set_xalign(GTK_LABEL(label),0);
    place(label,20,647,193,46,"city");
    clock_label = gtk_label_new("");
    place(clock_label,215,647,97,46,"clock");
    tick(NULL);
}

static void login_form(void) {
    place(icon("avatar"),649,103,164,164,"avatar");
    account = gtk_menu_button_new();
    place(account,596,294,245,48,"account");
    manual = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(manual),"Username");
    gtk_entry_set_alignment(GTK_ENTRY(manual),.5);
    gtk_entry_set_width_chars(GTK_ENTRY(manual),5);
    place(manual,596,294,245,48,"manual");
    g_signal_connect(manual,"activate",G_CALLBACK(manual_enter),NULL);
    response_entry = gtk_entry_new();
    gtk_entry_set_visibility(GTK_ENTRY(response_entry),FALSE);
    gtk_entry_set_input_purpose(GTK_ENTRY(response_entry),GTK_INPUT_PURPOSE_PASSWORD);
    gtk_entry_set_alignment(GTK_ENTRY(response_entry),.5);
    gtk_entry_set_width_chars(GTK_ENTRY(response_entry),5);
    g_object_set(response_entry,"caps-lock-warning",FALSE,NULL);
    place(response_entry,596,361,245,48,"password");
    g_signal_connect(response_entry,"activate",G_CALLBACK(answer),NULL);
    submit = gtk_button_new();
    gtk_container_add(GTK_CONTAINER(submit),icon("arrow"));
    atk_object_set_name(gtk_widget_get_accessible(submit),"Log in");
    place(submit,861,361,36,48,"send");
    g_signal_connect(submit,"clicked",G_CALLBACK(answer),NULL);
    status = gtk_label_new("");
    gtk_label_set_line_wrap(GTK_LABEL(status),TRUE);
    gtk_label_set_line_wrap_mode(GTK_LABEL(status),PANGO_WRAP_WORD_CHAR);
    gtk_label_set_max_width_chars(GTK_LABEL(status),38);
    gtk_label_set_justify(GTK_LABEL(status),GTK_JUSTIFY_CENTER);
    place(status,440,426,560,95,"notice");
}

static void accounts(void) {
    if (lightdm_greeter_get_hide_users_hint(dm)) {
        choose(NULL);
        return;
    }
    GtkWidget *menu = gtk_menu_new();
    gtk_menu_button_set_popup(GTK_MENU_BUTTON(account),menu);
    g_autofree char *last = NULL;
    g_file_get_contents(state,&last,NULL,NULL);
    const char *hint = lightdm_greeter_get_select_user_hint(dm);
    const char *first = NULL;
    for (GList *p=lightdm_user_list_get_users(lightdm_user_list_get_instance()); p; p=p->next) {
        const char *name = lightdm_user_get_name(p->data);
        char *copy = g_strdup(name);
        GtkWidget *item = add(menu,name,G_CALLBACK(user_clicked),copy);
        g_object_set_data_full(G_OBJECT(item),"user",copy,g_free);
        if (!first || !g_strcmp0(name,hint ? hint : last)) first = name;
    }
    if (!first || lightdm_greeter_get_show_manual_login_hint(dm))
        add(menu,"Other…",G_CALLBACK(user_clicked),NULL);
    choose(first);
}

int main(int argc, char **argv) {
    struct rlimit zero = {0,0};
    setrlimit(RLIMIT_CORE,&zero);
    gtk_init(&argc,&argv);
    g_object_set(gtk_settings_get_default(),"gtk-enable-animations",FALSE,
                 "gtk-cursor-blink",FALSE,"gtk-entry-password-hint-timeout",0,NULL);
    dm = lightdm_greeter_new();
    if (!lightdm_greeter_connect_to_daemon_sync(dm,NULL)) return 1;
    state = g_build_filename(g_get_user_cache_dir(),"risha-last-user",NULL);
    GdkDisplay *display = gdk_display_get_default();
    // LightDM can leave an invisible root cursor on the greeter display.
    // Set the inherited cursor for popup menus as well as the main window.
    g_autoptr(GdkCursor) pointer = gdk_cursor_new_for_display(display, GDK_LEFT_PTR);
    gdk_window_set_cursor(gdk_get_default_root_window(), pointer);
    GdkMonitor *monitor = gdk_display_get_primary_monitor(display);
    GdkRectangle r;
    gdk_monitor_get_geometry(monitor ? monitor : gdk_display_get_monitor(display,0),&r);
    scale = MIN(1.5,MIN(r.width/1920.,r.height/1080.));
    scale = MAX(scale,MIN(.68,MIN(r.width/1110.,r.height/710.)));
    style();
    window = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_decorated(GTK_WINDOW(window),FALSE);
    gtk_widget_set_name(window,"screen");
    gtk_window_move(GTK_WINDOW(window),r.x,r.y);
    gtk_window_set_default_size(GTK_WINDOW(window),r.width,r.height);
    gtk_window_fullscreen(GTK_WINDOW(window));
    g_signal_connect(window,"delete-event",G_CALLBACK(gtk_true),NULL);
    g_signal_connect(window,"key-press-event",G_CALLBACK(key),NULL);
    GtkWidget *center = gtk_box_new(GTK_ORIENTATION_VERTICAL,0);
    gtk_container_add(GTK_CONTAINER(window),center);
    card = gtk_fixed_new();
    GtkWidget *panel = gtk_event_box_new();
    gtk_container_add(GTK_CONTAINER(panel),card);
    gtk_widget_set_name(panel,"card");
    gtk_widget_set_size_request(card,px(1108),px(706));
    gtk_widget_set_halign(panel,GTK_ALIGN_CENTER);
    gtk_widget_set_valign(panel,GTK_ALIGN_CENTER);
    gtk_box_pack_start(GTK_BOX(center),panel,TRUE,FALSE,0);
    sidebar();
    login_form();
    g_signal_connect(dm,"show-prompt",G_CALLBACK(prompt),NULL);
    g_signal_connect(dm,"show-message",G_CALLBACK(info),NULL);
    g_signal_connect(dm,"authentication-complete",G_CALLBACK(complete),NULL);
    gtk_widget_realize(window);
    gdk_window_set_cursor(gtk_widget_get_window(window), pointer);
    gtk_widget_show_all(window);
    accounts();
    gtk_window_present(GTK_WINDOW(window));
    gtk_main();
    return 0;
}
