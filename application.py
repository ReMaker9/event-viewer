# SPDX-License-Identifier: MIT
"""Native GTK 4 event viewer for Linux Mint."""
from datetime import datetime
import glob
import json
import os
import shutil
from pathlib import Path
from threading import Thread

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import logs
import mcp_server
from widgets import (EventTable, Histogram, NAMES, badge, box, button, css, icon,
                     label)

BASE = Path(__file__).resolve().parent
TITLE = "Ereignisanzeige (Flatpak)" if logs.FLATPAK else "Ereignisanzeige"
RANGES = ("Letzte Stunde", "Letzte 24 Stunden", "Letzte 7 Tage", "Letzte 30 Tage", "Gesamter Zeitraum")
SECONDS = (3600, 86400, 604800, 2592000, 0)
LEVEL_MENU = ("Alle Stufen", "Fehler", "Warnungen", "Informationen")
SYMBOLS = ("cpu-symbolic", "network-server-symbolic", "security-high-symbolic",
           "dialog-password-symbolic", "network-wired-symbolic", "package-x-generic-symbolic")
APP_ICONS = ("firefox", "google-chrome", "thunderbird", "libreoffice-startcenter", "vlc", "timeshift")
COLUMNS = ("Stufe", "Datum und Uhrzeit", "Quelle", "Meldung")


def follow_command(event):
    """Keep arguments separate, including file names containing shell characters."""
    if event.kind == "journal":
        cmd = ["/usr/bin/journalctl", "--follow", "--no-pager", "--identifier=" + event.source]
    elif not event.path or not Path(event.path).is_file():
        raise ValueError("Protokolldatei nicht mehr vorhanden. Bitte mit F5 aktualisieren.")
    elif event.kind == "journal-file":
        cmd = ["/usr/bin/journalctl", "--follow", "--no-pager", "--file=" + glob.escape(event.path)]
    elif event.kind == "text":
        cmd = ["/usr/bin/tail", "-f", "--", event.path]
    else:
        raise ValueError("Komprimierte Protokolle lassen sich nicht live verfolgen.")
    return cmd


def terminal_command(event):
    cmd = follow_command(event)
    candidates = []
    if "cinnamon" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
        schema = "org.cinnamon.desktop.default-applications.terminal"
        if Gio.SettingsSchemaSource.get_default().lookup(schema, True):
            settings = Gio.Settings.new(schema)
            name = settings.get_string("exec")
            flag = settings.get_string("exec-arg")
            if name in ("gnome-terminal", "velocitty"):
                flag = "--"
            if flag in ("--", "-e", "-x"):
                candidates.append((name, flag))
    candidates.extend((("xdg-terminal-exec", "--"), ("x-terminal-emulator", "-e"),
                       ("gnome-terminal", "--"), ("konsole", "-e"), ("xterm", "-e")))
    for name, flag in candidates:
        terminal = shutil.which(name)
        if terminal:
            return [terminal, flag, *cmd]
    raise FileNotFoundError("Kein Terminal gefunden.")


def number(value):
    return f"{value:,}".replace(",", ".")


def picker(items, symbol, setter):
    menu = Gtk.MenuButton(valign=Gtk.Align.CENTER)
    head = box(spacing=10)
    head.append(icon(symbol))
    menu.caption = label(items[0], expand=True)
    head.append(menu.caption)
    head.append(icon("pan-down-symbolic", 13))
    menu.set_child(head)
    pop = Gtk.Popover()
    options = box(True)
    for i, name in enumerate(items):
        def choose(index=i):
            pop.popdown()
            setter(index)
        b = button(name, choose, style="option")
        b.get_child().set_halign(Gtk.Align.START)
        options.append(b)
    pop.set_child(options)
    menu.set_popover(pop)
    return menu


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, path=None, reader=None):
        super().__init__(application=app, title=TITLE, default_width=1320, default_height=864)
        self.reader = reader or logs.Reader()
        self.events = []
        self.group = logs.ALL
        self.path = path
        self.period = 4 if path else 1
        self.level = -1
        self.order = 1
        self.reverse = True
        self.raw = False
        self.busy = self.pending = self.updating = self.closed = False
        self.request = 0
        self.current = None
        self.nav = {}
        self.set_icon_name(logs.FLATPAK_ID if logs.FLATPAK else "event-viewer")
        self.set_titlebar(self.titlebar())
        root = box(True)
        body = box()
        body.set_vexpand(True)
        root.append(body)
        self.set_child(root)
        body.append(self.sidebar())
        right = box(True, expand=True)
        body.append(right)
        right.append(self.toolbar())
        self.table = EventTable(self.selected, self.sort, self.open_context)
        self.create_context_menu()
        self.pane = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.pane.set_start_child(self.table)
        self.pane.set_resize_start_child(True)
        self.pane.set_shrink_start_child(False)
        self.pane.set_end_child(self.details())
        self.pane.set_resize_end_child(False)
        self.pane.set_shrink_end_child(True)
        right.append(self.pane)
        root.append(self.footer())
        self.connect("close-request", self.close_window)
        self.timer = GLib.timeout_add_seconds(4, self.tick)
        self.reload(True)
        self.render()

    def titlebar(self):
        bar = Gtk.HeaderBar()
        bar.set_title_widget(box())
        logo = Gtk.Image.new_from_file(str(BASE/"packaging/event-viewer.svg"))
        logo.set_pixel_size(26)
        bar.pack_start(logo)
        bar.pack_start(label(TITLE, "brand"))
        self.mcp_menu = Gtk.MenuButton(valign=Gtk.Align.CENTER, tooltip_text="MCP-Einstellungen")
        pop = Gtk.Popover()
        content = box(True, spacing=12, style="mcp-panel")
        content.set_size_request(360, -1)
        content.append(label("MCP-Schnittstelle", "headline"))
        hint = label("Ein lokaler MCP-Client kann System- und App-Protokolle lesen. "
                     "Abfrageergebnisse können persönliche Daten enthalten und an ein KI-Modell gelangen.", "muted")
        hint.set_wrap(True)
        hint.set_max_width_chars(43)
        content.append(hint)
        self.mcp_enabled = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.mcp_raw = Gtk.Switch(valign=Gtk.Align.CENTER)
        for text, switch in (("Lesezugriff erlauben", self.mcp_enabled),
                             ("Rohdaten zusätzlich freigeben", self.mcp_raw)):
            row = box(spacing=16)
            row.append(label(text, expand=True))
            switch.set_tooltip_text(text)
            switch.connect("notify::active", self.mcp_changed)
            row.append(switch)
            content.append(row)
        content.append(Gtk.Separator())
        content.append(label("Startbefehl für den Client · stdio", "small"))
        client = f"flatpak run {logs.FLATPAK_ID}" if logs.FLATPAK else "/usr/bin/event-viewer"
        command = label(client + " --mcp", "mcp-command")
        command.set_selectable(True)
        content.append(command)
        note = label("Der Client startet den Server bei Bedarf. Der Schalter gilt für alle "
                     "Clients dieses Benutzerkontos, auch bei geschlossenem Fenster.", "small")
        note.set_wrap(True)
        note.set_max_width_chars(46)
        content.append(note)
        pop.set_child(content)
        pop.connect("show", lambda *_: self.sync_mcp())
        self.mcp_menu.set_popover(pop)
        self.sync_mcp()
        bar.pack_end(self.mcp_menu)
        return bar

    def sync_mcp(self):
        self.syncing_mcp = True
        mode = mcp_server.access()
        self.mcp_enabled.set_active(bool(mode))
        self.mcp_raw.set_active(mode == 2)
        self.mcp_raw.set_sensitive(bool(mode))
        self.mcp_menu.set_label(("MCP aus", "MCP an", "MCP + Rohdaten")[mode])
        (self.mcp_menu.add_css_class if mode else self.mcp_menu.remove_css_class)("mcp-on")
        self.syncing_mcp = False

    def mcp_changed(self, *_):
        if self.syncing_mcp:
            return
        mode = 1 + int(self.mcp_raw.get_active()) if self.mcp_enabled.get_active() else 0
        try:
            mcp_server.set_access(mode)
            if mcp_server.access() != mode:
                raise OSError("Die Änderung konnte nicht überprüft werden.")
        except OSError as exc:
            self.error(f"MCP-Einstellung konnte nicht gespeichert werden. {exc}")
        for window in self.get_application().get_windows():
            if isinstance(window, Window):
                window.sync_mcp()

    def sidebar(self):
        side = box(True, style="sidebar")
        side.set_size_request(266, -1)
        pc = box(spacing=13, style="computer")
        pc.append(icon("linuxmint-logo" if Gtk.IconTheme.get_for_display(self.get_display()).has_icon("linuxmint-logo")
                       else "computer", 36))
        desc = box(True, spacing=2)
        host = label(logs.HOST, "brand", ellipsis=True)
        host.set_max_width_chars(19)
        host.set_tooltip_text(logs.HOST)
        desc.append(host)
        os_name = "Flatpak" if logs.FLATPAK else GLib.get_os_info("NAME") or "Linux"
        desc.append(label(os_name + " · Lokal", "small", ellipsis=True))
        pc.append(desc)
        side.append(pc)
        side.append(self.nav_button(logs.ALL, "view-list-symbolic", True))
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        groups = box(True, style="groups")
        for title, symbol, entries, icons in (
            (logs.SYS, "computer-symbolic", logs.SYSTEM, SYMBOLS),
            (logs.APP, "view-grid-symbolic", logs.APPS, APP_ICONS),
        ):
            row = box(style="group")
            arrow = button("", lambda: None, "pan-down-symbolic", "arrow", title + " ein- oder ausklappen")
            row.append(arrow)
            row.append(self.nav_button(title, symbol, True))
            groups.append(row)
            branch = box(True, style="branch")
            for name, sym in zip(entries, icons):
                branch.append(self.nav_button(name, sym))
            groups.append(branch)
            def toggle(btn, children=branch):
                visible = not children.get_visible()
                children.set_visible(visible)
                btn.get_child().get_first_child().set_from_icon_name(
                    "pan-down-symbolic" if visible else "pan-end-symbolic")
            arrow.connect("clicked", toggle)
        scroller.set_child(groups)
        side.append(scroller)
        bottom = box(True, style="openbox")
        bottom.append(button("Protokolldatei öffnen …", self.open_dialog, "folder-open-symbolic",
                             tooltip="Text, gzip oder Journal öffnen (Strg+O)"))
        side.append(bottom)
        return side

    def nav_button(self, name, symbol, head=False):
        btn = css(Gtk.Button(hexpand=True), "nav")
        child = box(spacing=11)
        theme = Gtk.IconTheme.get_for_display(self.get_display())
        if symbol != "cpu-symbolic" and not theme.has_icon(symbol):
            symbol = "application-x-executable" if name in logs.APPS else "preferences-system-symbolic"
        child.append(icon(symbol, 21 if name in logs.APPS else 18))
        child.append(label(name, "strong" if head else None))
        btn.set_child(child)
        btn.connect("clicked", lambda *_: self.navigate(name))
        self.nav[name] = btn
        return btn

    def toolbar(self):
        top = box(True, style="event-tools")
        line = box(spacing=10)
        self.title = label("", "title", True, True)
        line.append(self.title)
        line.append(label("Live"))
        self.live = Gtk.Switch(active=True, valign=Gtk.Align.CENTER, tooltip_text="Alle vier Sekunden aktualisieren")
        self.live.connect("notify::active", self.live_changed)
        line.append(self.live)
        line.append(button("", lambda: self.reload(True), "view-refresh-symbolic", "refresh", "Aktualisieren (F5)"))
        line.append(button("Exportieren", self.export_dialog, "document-save-symbolic",
                           tooltip="Gefilterte Einträge als CSV exportieren (Strg+S)"))
        top.append(line)
        tools = box(spacing=12, style="tools")
        self.search = Gtk.SearchEntry(hexpand=True, placeholder_text="Ereignisse durchsuchen …")
        self.search.connect("search-changed", lambda *_: self.render())
        tools.append(self.search)
        self.range_menu = picker(RANGES, "x-office-calendar-symbolic", self.set_time)
        self.range_menu.set_size_request(201, -1)
        tools.append(self.range_menu)
        self.level_menu = picker(LEVEL_MENU, "view-filter-symbolic", self.set_level)
        self.level_menu.set_size_request(176, -1)
        tools.append(self.level_menu)
        top.append(tools)
        line = box(spacing=16, style="summary")
        self.count = label("", "strong", True)
        line.append(self.count)
        self.legend = []
        for j in range(3):
            btn = button("", lambda index=j: self.set_level(0 if self.level == index else index + 1),
                         style="legend", tooltip=LEVEL_MENU[j+1] + " filtern")
            btn.get_child().append(css(label("●"), NAMES[j]))
            value = label()
            self.legend.append(value)
            btn.get_child().append(value)
            line.append(btn)
        top.append(line)
        self.chart = Histogram()
        top.append(self.chart)
        return top

    def create_context_menu(self):
        menu = Gtk.Popover(has_arrow=False)
        menu.set_parent(self.table)
        content = box(True, spacing=2, style="event-menu")
        action = "Live-Ausgabe" if logs.FLATPAK else "CLI Tail -f"
        self.tail_btn = button(action, self.open_terminal, "utilities-terminal-symbolic", "option")
        self.folder_btn = button("Im Dateimanager öffnen", self.open_folder, "folder-open-symbolic", "option")
        self.path_btn = button("Pfad kopieren", self.copy_path, "edit-copy-symbolic", "option")
        for btn in (self.tail_btn, self.folder_btn, self.path_btn):
            btn.get_child().set_halign(Gtk.Align.START)
            content.append(btn)
        menu.set_child(content)
        self.context_menu = menu

    def open_context(self, index, x, y):
        if index >= len(self.table.rows):
            return
        self.table.selection.set_selected(index)
        event = self.table.rows[index]
        self.context_event = event
        self.tail_btn.set_sensitive(event.kind != "gzip" and bool(event.path or event.kind == "journal"))
        if event.kind == "gzip":
            hint = "Komprimierte Archive können nicht live verfolgt werden."
        elif event.kind == "journal":
            hint = "Neue Einträge dieser Quelle im lokalen Journal verfolgen."
        else:
            hint = "Neue Einträge der gewählten Datei verfolgen."
        self.tail_btn.set_tooltip_text(hint)
        self.folder_btn.set_sensitive(bool(event.path))
        self.path_btn.set_sensitive(bool(event.path))
        self.folder_btn.set_tooltip_text(event.path or "Dateipfad nicht verfügbar")
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        self.context_menu.set_pointing_to(rect)
        self.context_menu.popup()

    def copy_path(self):
        self.context_menu.popdown()
        self.get_clipboard().set(self.context_event.path)

    def open_terminal(self):
        self.context_menu.popdown()
        try:
            if logs.FLATPAK:
                from flatpak_live import LiveWindow
                LiveWindow(self, self.context_event, follow_command(self.context_event)).present()
                return
            args = terminal_command(self.context_event)
            process = Gio.Subprocess.new(args, Gio.SubprocessFlags.NONE)
            process.wait_check_async(None, self.terminal_done)
        except (OSError, ValueError, GLib.Error) as exc:
            self.error(f"Live-Ausgabe konnte nicht geöffnet werden. {exc}")

    def terminal_done(self, process, result):
        try:
            process.wait_check_finish(result)
        except GLib.Error as exc:
            if not self.closed:
                self.error(f"Terminal oder Protokollbefehl fehlgeschlagen. {exc.message}")

    def open_folder(self):
        self.context_menu.popdown()
        file = Gio.File.new_for_path(self.context_event.path)

        def open_parent():
            try:
                Gio.AppInfo.launch_default_for_uri(file.get_parent().get_uri(), None)
            except GLib.Error as exc:
                self.error(f"Ordner konnte nicht geöffnet werden. {exc.message}")

        def done(launcher, result):
            try:
                launcher.open_containing_folder_finish(result)
            except GLib.Error:
                open_parent()

        if hasattr(Gtk, "FileLauncher") and file.query_exists(None):
            Gtk.FileLauncher.new(file).open_containing_folder(self, None, done)
        else:
            open_parent()

    def details(self):
        area = box(True, style="details")
        bar = box(spacing=22, style="tabs")
        self.tabs = []
        for raw, title, symbol in ((False, "Allgemein", "text-x-generic-symbolic"),
                                   (True, "Rohdaten", "text-x-script-symbolic")):
            btn = button(title, lambda mode=raw: self.show_raw(mode), symbol, "tab")
            bar.append(btn)
            self.tabs.append(btn)
        bar.append(box(expand=True))
        self.copy_btn = button("Kopieren", self.copy_text, "edit-copy-symbolic", "copy", "Details kopieren (Strg+Umschalt+C)")
        bar.append(self.copy_btn)
        area.append(bar)
        self.detail_scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=142,
                                                hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        self.detail_scroll.set_propagate_natural_height(True)
        self.detail_scroll.set_max_content_height(142)
        self.general = box(True, spacing=9, style="general")
        first = box(spacing=12)
        self.mark = badge(20)
        first.append(self.mark)
        self.headline = label("", "headline", True, True)
        self.headline.set_selectable(True)
        first.append(self.headline)
        self.general.append(first)
        self.message = label("", "message", True)
        self.message.set_selectable(True)
        self.message.set_wrap(True)
        self.message.set_max_width_chars(1)
        self.message.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.general.append(self.message)
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=12, row_spacing=6)
        css(grid, "meta")
        self.meta = []
        for col, key in enumerate(("Protokoll", "Quelle", "Prozess-ID", "Computer", "Zeitpunkt")):
            grid.attach(label(key, "small"), col, 0, 1, 1)
            value = label(ellipsis=True)
            value.set_selectable(True)
            grid.attach(value, col, 1, 1, 1)
            self.meta.append(value)
        self.general.append(grid)
        self.raw_text = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                    left_margin=24, right_margin=24, top_margin=12, bottom_margin=12)
        area.append(self.detail_scroll)
        path_row = box(spacing=10, style="path-row")
        path_row.append(label("Protokolldatei", "small"))
        self.log_path = label("", "log-path", expand=True, ellipsis=True)
        self.log_path.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.log_path.set_selectable(True)
        path_row.append(self.log_path)
        self.copy_path_btn = button("", self.copy_selected_path, "edit-copy-symbolic",
                                    "copy", "Dateipfad kopieren")
        path_row.append(self.copy_path_btn)
        area.append(path_row)
        self.show_raw(False)
        return area

    def footer(self):
        bar = box(spacing=10, style="footer")
        bar.append(label("●", "connected"))
        self.connection = label("", ellipsis=True)
        self.connection.set_size_request(229, -1)
        self.connection.set_max_width_chars(29)
        bar.append(self.connection)
        bar.append(icon("security-high-symbolic", 15))
        bar.append(label("Nur lesen"))
        self.note = label("", "warning-level", True, True)
        bar.append(self.note)
        self.status = label()
        bar.append(self.status)
        return bar

    def navigate(self, group, file=None):
        changed = bool(file or self.path)
        self.group = group
        self.path = file
        self.search.set_text("")
        self.level = -1
        if changed:
            self.period = 4 if file else 1
            self.events = []
            self.reload(True)
        self.render()

    def set_time(self, index):
        self.period = index
        self.events = []
        self.reload(True)
        self.render()

    def set_level(self, index):
        self.level = index - 1
        self.render()

    def sort(self, col):
        self.reverse = not self.reverse if col == self.order else col == 1
        self.order = col
        self.render()

    def render(self, keep=False):
        for name, btn in self.nav.items():
            (btn.add_css_class if not self.path and name == self.group else btn.remove_css_class)("active")
        self.title.set_text(self.path.name if self.path else self.group)
        self.title.set_tooltip_text(str(self.path) if self.path else self.group)
        self.connection.set_text("Lokale Datei" if self.path else "Lokal · " + logs.HOST)
        self.level_menu.caption.set_text(LEVEL_MENU[self.level+1])
        self.range_menu.caption.set_text(RANGES[self.period])
        for idx, header in enumerate(self.table.labels):
            header.set_text(COLUMNS[idx] + (("   ↓" if self.reverse else "   ↑") if idx == self.order else ""))
        rows = list(logs.filtered(self.events, self.group, self.level, self.search.get_text()))
        if self.order != 1 or not self.reverse:
            sort_keys = (lambda e: e.level, lambda e: e.timestamp, lambda e: e.source.casefold(), lambda e: e.message.casefold())
            rows.sort(key=sort_keys[self.order], reverse=self.reverse)
        self.count.set_text(number(len(rows)) + (" Ereignis" if len(rows) == 1 else " Ereignisse"))
        self.chart.update(rows, SECONDS[self.period])
        for j, field in enumerate(self.legend):
            total = sum(b[j] for b in self.chart.bins)
            field.set_text(number(total) + " " + (logs.LEVELS[j] if total == 1 else LEVEL_MENU[j+1]))
        msg = "Keine passenden Ereignisse. Zeitraum und Filter prüfen."
        if self.group in logs.APPS and not self.search.get_text() and self.level == -1:
            msg = f"Keine lesbaren Meldungen für {self.group} in diesem Zeitraum.\nEine eigene Logdatei lässt sich links unten öffnen."
        if not self.events and self.note.get_text():
            msg = "Keine lesbaren Einträge. Hinweise in der Statusleiste beachten."
        if self.busy and not self.events:
            msg = "Protokolle werden gelesen …"
        identity = self.current.identity if self.current and keep else None
        self.updating = True
        try:
            self.table.display(rows, msg, identity)
        finally:
            self.updating = False
        self.selected()

    def selected(self):
        if self.updating:
            return
        index = self.table.selection.get_selected()
        previous = self.current
        self.current = self.table.rows[index] if index < len(self.table.rows) else None
        if previous is None or self.current != previous:
            self.show_details()

    def show_raw(self, raw):
        self.raw = raw
        for j, btn in enumerate(self.tabs):
            (btn.add_css_class if j == raw else btn.remove_css_class)("active")
        self.detail_scroll.set_child(self.raw_text if raw else self.general)
        self.show_details()

    def raw_content(self):
        raw = self.current.raw
        if raw.startswith("{"):
            try:
                return json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
            except (ValueError, RecursionError):
                pass
        return raw

    def show_details(self):
        e = self.current
        path = e.path if e else ""
        self.log_path.set_text(path or ("Dateipfad nicht ermittelbar" if e else "–"))
        self.log_path.set_tooltip_text(path or None)
        self.copy_path_btn.set_sensitive(bool(path))
        self.copy_btn.set_sensitive(bool(e))
        self.copy_btn.get_child().get_last_child().set_text("Kopieren")
        self.detail_scroll.get_vadjustment().set_value(0)
        if self.raw:
            self.raw_text.get_buffer().set_text(self.raw_content() if e else "")
            return
        self.mark.set_visible(bool(e))
        self.mark.level = e.level if e else 2
        self.mark.queue_draw()
        title, message = "Kein Ereignis ausgewählt", ""
        if e:
            title, message = f"{logs.LEVELS[e.level]} · {e.source}", e.message
            first, separator, rest = e.message.partition("\n")
            if separator and 0 < len(first) < 90 and rest.strip():
                title, message = first, rest
        self.headline.set_text(title)
        self.headline.set_tooltip_text(title)
        self.message.set_text(message)
        for field, value in zip(self.meta, (e.group, e.source, e.pid or "–", e.host, e.date) if e else ("–",)*5):
            field.set_text(value)
            field.set_tooltip_text(value)

    def copy_selected_path(self):
        if self.current and self.current.path:
            self.get_clipboard().set(self.current.path)

    def copy_text(self):
        e = self.current
        if e:
            text = self.raw_content() if self.raw else (
                f"{e.date} · {logs.LEVELS[e.level]} · {e.source}\n{e.message}\n"
                f"{e.group} · {e.host} · PID {e.pid or '–'}")
            if e.path and not self.raw:
                text += f"\nProtokolldatei · {e.path}"
            self.get_clipboard().set(text)
            self.copy_btn.get_child().get_last_child().set_text("Kopiert")

    def live_changed(self, *_):
        if self.live.get_active():
            self.reload(False)
        else:
            self.status.set_text("Live-Anzeige pausiert")

    def tick(self):
        if self.live.get_active() and not self.busy:
            self.reload(False)
        return not self.closed

    def reload(self, refresh):
        self.request += 1
        if self.busy:
            self.pending = True
            return
        self.busy = True
        request, file, seconds = self.request, self.path, SECONDS[self.period]
        if refresh:
            self.status.set_text("Aktualisieren …")
        def read():
            try:
                events, notes = self.reader.load(seconds, file, refresh)
                GLib.idle_add(self.loaded, request, events, notes, refresh)
            except Exception as exc:
                GLib.idle_add(self.loaded, request, [], [str(exc)], True)
        Thread(target=read, daemon=True).start()

    def loaded(self, request, events, notes, refresh):
        self.busy = False
        if self.closed:
            return
        if self.pending:
            self.pending = False
            self.reload(True)
            return
        if request != self.request:
            return
        self.note.set_text(" · ".join(notes))
        self.note.set_tooltip_text("\n".join(notes))
        self.status.set_text(datetime.now().strftime("Zuletzt aktualisiert um %H:%M:%S")
                             if self.live.get_active() else "Live-Anzeige pausiert")
        if refresh or self.events != events or not events:
            self.events = events
            self.render(keep=True)

    def close_window(self, *_):
        self.closed = True
        GLib.source_remove(self.timer)
        return False

    def error(self, text):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, buttons=Gtk.ButtonsType.CLOSE,
                                message_type=Gtk.MessageType.ERROR, text=text)
        dlg.connect("response", lambda d, *_: d.destroy())
        dlg.present()

    def open_dialog(self):
        self.choose(False)

    def export_dialog(self):
        if not self.table.rows:
            self.error("Keine Ereignisse zum Exportieren.")
            return
        self.choose(True)

    def choose(self, save):
        picker = Gtk.FileChooserNative.new("Ereignisse exportieren" if save else "Protokolldatei öffnen", self,
                                           Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN,
                                           "Exportieren" if save else "Öffnen", "Abbrechen")
        self.chooser = picker
        rows = self.table.rows
        if save:
            picker.set_current_name(datetime.now().strftime("Ereignisse-%Y-%m-%d.csv"))
        def response(dialog, answer):
            file = dialog.get_file() if answer == Gtk.ResponseType.ACCEPT else None
            dialog.destroy()
            self.chooser = None
            if not file:
                return
            if not file.get_path():
                self.error("Bitte eine lokale Datei wählen.")
                return
            path = Path(file.get_path())
            if not save:
                self.navigate(logs.ALL, path)
                return
            if self.path and self.path.resolve() == path.resolve():
                self.error("Für den Export bitte eine andere Datei als die geöffnete Quelle wählen.")
                return
            app = self.get_application()
            app.hold()
            def write():
                try:
                    logs.export_csv(path, rows)
                    GLib.idle_add(self.status.set_text, f"{len(rows)} Ereignisse exportiert")
                except OSError as exc:
                    GLib.idle_add(self.error, str(exc))
                finally:
                    GLib.idle_add(app.release)
            Thread(target=write, daemon=True).start()
        picker.connect("response", response)
        picker.show()


class Application(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=logs.FLATPAK_ID if logs.FLATPAK else "io.github.remaker9.EventViewer",
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def do_startup(self):
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_path(str(BASE/"style.css"))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for key, name, method in (("<Control>o", "open", "open_dialog"), ("<Control>s", "save", "export_dialog"),
                                  ("F5", "refresh", "reload"), ("<Control>f", "search", "search"),
                                  ("<Control><Shift>c", "copy", "copy_text")):
            action = Gio.SimpleAction.new(name, None)
            def invoke(*_, call=method):
                window = self.get_active_window()
                if not isinstance(window, Window):
                    return
                if call == "search":
                    window.search.grab_focus()
                elif call == "reload":
                    window.reload(True)
                else:
                    getattr(window, call)()
            action.connect("activate", invoke)
            self.add_action(action)
            self.set_accels_for_action("app." + name, [key])

    def do_activate(self):
        window = self.get_active_window() or Window(self)
        window.present()

    def do_open(self, files, count, hint):
        for file in files:
            if file.get_path():
                Window(self, Path(file.get_path())).present()
