# SPDX-License-Identifier: MIT
"""Follow one source independently of the main window's filter and timer."""
from itertools import islice
from pathlib import Path
import shlex
from threading import Thread

from gi.repository import GLib, Gtk

import logs
from widgets import box, button, label


class LiveWindow(Gtk.Window):
    def __init__(self, parent, event, args):
        super().__init__(transient_for=parent, destroy_with_parent=True,
                         title="Live-Ausgabe", default_width=900, default_height=500)
        self.file = None if event.kind == "journal" else Path(event.path)
        self.source = None if self.file else event.source
        self.reader = logs.Reader()
        self.command = shlex.join(args)
        self.busy = False
        self.last = None
        panel = box(True, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(panel, "set_margin_" + side)(16)
        self.set_child(panel)
        header = box(spacing=12)
        header.append(label(self.source or str(self.file), "headline", expand=True, ellipsis=True))
        self.pause = Gtk.ToggleButton(label="Pause")
        self.pause.connect("toggled", self.toggle)
        header.append(self.pause)
        panel.append(header)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        self.view = Gtk.TextView(editable=False, monospace=True, cursor_visible=False,
                                 wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=10, right_margin=10,
                                 top_margin=10, bottom_margin=10)
        scroll.set_child(self.view)
        panel.append(scroll)
        self.status = label("Lade Ereignisse …", "small", ellipsis=True)
        panel.append(self.status)
        footer = box(spacing=12)
        command = label(self.command, "mcp-command", expand=True, ellipsis=True)
        command.set_selectable(True)
        command.set_tooltip_text(self.command)
        footer.append(command)
        footer.append(button("Befehl kopieren", self.copy_command, "edit-copy-symbolic"))
        panel.append(footer)
        self.timer = GLib.timeout_add_seconds(2, self.tick)
        self.connect("unrealize", self.stop)
        self.tick()

    def stop(self, *_):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None

    def toggle(self, *_):
        paused = self.pause.get_active()
        self.pause.set_label("Fortsetzen" if paused else "Pause")
        if paused:
            self.status.set_text("Live-Ausgabe pausiert")
        else:
            self.tick()

    def copy_command(self):
        self.get_clipboard().set(self.command)
        self.status.set_text("Terminalbefehl kopiert")

    def tick(self):
        if self.timer and not self.busy and not self.pause.get_active():
            self.busy = True
            Thread(target=self.read, daemon=True).start()
        return GLib.SOURCE_CONTINUE

    def read(self):
        try:
            if self.file and self.file.suffix not in (".journal", ".journal~"):
                # Keep append order even with missing or out-of-order timestamps.
                rows, _ = logs.read_text(self.file)
                lines = [r.raw for r in rows[:200]]
                notes = []
            else:
                rows, notes = self.reader.load(86400 if self.source else 0, self.file)
                matches = (r for r in rows if not self.source or r.source == self.source)
                lines = [f"{r.date}  {r.source}  {r.message}" for r in islice(matches, 200)]
            text = "\n".join(reversed(lines))
            status = " · ".join(notes) or f"Live · {len(lines)} von maximal 200 Einträgen"
        except Exception as exc:
            text, status = None, str(exc)
        GLib.idle_add(self.display_result, text, status)

    def display_result(self, text, status):
        self.busy = False
        if not self.timer or self.pause.get_active():
            return
        self.status.set_text(status)
        if text is not None and text != self.last:
            self.last = text
            buf = self.view.get_buffer()
            buf.set_text(text)
            buf.place_cursor(buf.get_end_iter())
            self.view.scroll_mark_onscreen(buf.get_insert())
