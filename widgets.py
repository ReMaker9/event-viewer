# SPDX-License-Identifier: MIT
"""Shared GTK widgets, chart and event table."""
from datetime import datetime
import math
import time

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import GLib, Gtk, Pango

from logs import LEVELS

COLORS = ("#ff817f", "#f5c367", "#79b9ff")
NAMES = ("error-level", "warning-level", "info-level")


def css(widget, *classes):
    for name in classes:
        widget.add_css_class(name)
    return widget


def box(vertical=False, spacing=0, style=None, expand=False):
    obj = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                  spacing=spacing, hexpand=expand)
    return css(obj, style) if style else obj


def label(text="", style=None, expand=False, ellipsis=False):
    obj = Gtk.Label(label=text, xalign=0, hexpand=expand)
    if ellipsis:
        obj.set_ellipsize(Pango.EllipsizeMode.END)
    return css(obj, style) if style else obj


def icon(name, size=18):
    if name in ("cpu-symbolic", "view-filter-symbolic", "text-x-script-symbolic"):
        def paint(area, cr, width, height):
            cr.translate((width - size) / 2, (height - size) / 2)
            cr.scale(size / 24, size / 24)
            cr.set_source_rgb(*rgb("#ced4dc"))
            cr.set_line_width(1.9)
            cr.set_line_join(1)
            cr.set_line_cap(1)
            if name == "cpu-symbolic":
                for pos in (5, 9):
                    cr.rectangle(pos, pos, 24 - 2*pos, 24 - 2*pos)
                for a in (9, 15):
                    for b in (2, 19):
                        cr.move_to(a, b)
                        cr.line_to(a, b + 3)
                        cr.move_to(b, a)
                        cr.line_to(b + 3, a)
            elif name == "view-filter-symbolic":
                cr.move_to(2, 4)
                for x, y in ((22, 4), (14, 13), (14, 20), (10, 22), (10, 13)):
                    cr.line_to(x, y)
                cr.close_path()
            else:
                for x, dx in ((7, -6), (17, 6)):
                    cr.move_to(x, 6)
                    cr.line_to(x + dx, 12)
                    cr.line_to(x, 18)
                cr.move_to(14, 3)
                cr.line_to(10, 21)
            cr.stroke()
        obj = Gtk.DrawingArea(content_width=size, content_height=size, valign=Gtk.Align.CENTER)
        obj.set_draw_func(paint)
        return obj
    obj = Gtk.Image.new_from_icon_name(name)
    obj.set_pixel_size(size)
    return obj


def button(name, callback, symbol=None, style=None, tooltip=None):
    obj = Gtk.Button(valign=Gtk.Align.CENTER)
    content = box(spacing=9)
    content.set_halign(Gtk.Align.CENTER)
    if symbol:
        content.append(icon(symbol))
    if name:
        content.append(label(name))
    obj.set_child(content)
    obj.connect("clicked", lambda *_: callback())
    if tooltip:
        obj.set_tooltip_text(tooltip)
    return css(obj, style) if style else obj


def rgb(code):
    return tuple(int(code[i:i+2], 16) / 255 for i in (1, 3, 5))


def draw_level(area, cr, width, height):
    level = area.level
    cr.translate(width / 2, height / 2)
    cr.scale(width / 16, width / 16)
    cr.set_source_rgb(*rgb(COLORS[level]))
    if level == 1:
        cr.move_to(0, -8)
        cr.line_to(8, 7)
        cr.line_to(-8, 7)
        cr.close_path()
    else:
        cr.arc(0, 0, 8, 0, math.tau)
    cr.fill()
    cr.set_source_rgb(*rgb("#202327"))
    cr.set_line_width(1.7)
    cr.set_line_cap(1)
    if level == 0:
        cr.move_to(-2.5, -2.5)
        cr.line_to(2.5, 2.5)
        cr.move_to(-2.5, 2.5)
        cr.line_to(2.5, -2.5)
    else:
        cr.move_to(0, -1.6 if level == 1 else -.4)
        cr.line_to(0, 1.4 if level == 1 else 3.6)
        cr.stroke()
        cr.arc(0, 4 if level == 1 else -3.2, 1, 0, math.tau)
        cr.fill()
    cr.stroke()


def badge(size=16):
    area = Gtk.DrawingArea(content_width=size, content_height=size, valign=Gtk.Align.CENTER)
    area.level = 2
    area.set_draw_func(draw_level)
    return area


class Histogram(Gtk.DrawingArea):
    def __init__(self):
        super().__init__(content_height=62, hexpand=True)
        self.bins = []
        self.set_draw_func(self.draw)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self.tooltip)

    def update(self, rows, seconds):
        self.end = time.time()
        self.start = self.end - seconds if seconds else min((e.timestamp for e in rows), default=self.end - 86400)
        if not seconds and rows:
            self.end = max(e.timestamp for e in rows)
        self.span = max(1, self.end - self.start)
        self.bins = [[0, 0, 0] for _ in range(144)]
        for row in rows:
            pos = int((row.timestamp - self.start) * len(self.bins) / self.span)
            self.bins[min(143, max(0, pos))][row.level] += 1
        self.queue_draw()

    def tooltip(self, area, x, y, keyboard, tooltip):
        if not self.bins:
            return False
        index = max(0, min(143, int(x * 144 / max(1, self.get_width()))))
        stamp = datetime.fromtimestamp(self.start + index * self.span / 144)
        a, b, c = self.bins[index]
        tooltip.set_text(f"Ab {stamp:%d.%m.%Y %H:%M:%S}\n{a} Fehler · {b} Warnungen · {c} Informationen")
        return True

    def draw(self, area, cr, width, height):
        if not self.bins:
            return
        base = height - 23
        cr.set_source_rgb(*rgb("#3b4047"))
        cr.rectangle(0, base, width, 1)
        cr.fill()
        cr.set_font_size(11.5)
        for j in range(9):
            x = j * width / 8
            cr.set_source_rgb(*rgb("#33383e"))
            cr.rectangle(round(x), 4, 1, base - 4)
            cr.fill()
            stamp = datetime.fromtimestamp(self.start + self.span * j / 8)
            fmt = "%H:%M" if self.span <= 86400 else "%d.%m." if self.span >= 604800 else "%d. %Hh"
            caption = stamp.strftime(fmt)
            w = cr.text_extents(caption)[2]
            cr.set_source_rgb(*rgb("#a1abb8"))
            cr.move_to(max(0, min(width - w - 1, x - w / 2)), height - 4)
            cr.show_text(caption)
        peak = max(1, max(map(sum, self.bins)))
        for j, counts in enumerate(self.bins):
            y = base
            for level in (2, 1, 0):
                if counts[level]:
                    h = min(y, max(3, round((base - 6) * counts[level] / peak)))
                    y -= h
                    cr.set_source_rgb(*rgb("#679cd1" if level == 2 else COLORS[level]))
                    cr.rectangle(round(j * width / 144), y, max(1, round(width / 144) - 2), h)
                    cr.fill()


class EventTable(Gtk.Box):
    def __init__(self, changed, sort, context):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.context = context
        self.rows = []
        self.headers = box(style="columns")
        self.labels = []
        self.widths = (160, 232, 206)
        for j, name in enumerate(("Stufe", "Datum und Uhrzeit", "Quelle", "Meldung")):
            btn = Gtk.Button()
            title = label(name, "colname")
            btn.set_child(title)
            btn.connect("clicked", lambda _, index=j: sort(index))
            btn.set_hexpand(j == 3)
            self.labels.append(title)
            self.headers.append(btn)
        self.append(self.headers)
        self.update_widths(self.headers)
        self.model = Gtk.StringList()
        self.selection = Gtk.SingleSelection(model=self.model)
        self.selection.connect("notify::selected", lambda *_: changed())
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self.setup_row)
        factory.connect("bind", self.bind_row)
        self.list = Gtk.ListView(model=self.selection, factory=factory)
        self.scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=78,
                                         hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.set_child(self.list)
        self.empty = label("", "muted")
        self.empty.set_wrap(True)
        self.empty.set_justify(Gtk.Justification.CENTER)
        self.empty.set_halign(Gtk.Align.CENTER)
        self.empty.set_valign(Gtk.Align.CENTER)
        self.empty.set_vexpand(True)
        self.append(self.scroll)
        self.append(self.empty)
        self.scroll.get_hadjustment().connect("notify::page-size", lambda *_: GLib.idle_add(self.resize))

    def resize(self):
        widths = (160, 232, 206) if self.get_width() > 970 else (138, 187, 142)
        if widths != self.widths:
            self.widths = widths
            self.update_widths(self.headers)
            pos = self.selection.get_selected()
            self.model.splice(0, self.model.get_n_items(), list(map(str, range(len(self.rows)))))
            if pos < len(self.rows):
                self.selection.set_selected(pos)

    def update_widths(self, row):
        child = row.get_first_child()
        for width in self.widths:
            child.set_size_request(width, -1)
            child = child.get_next_sibling()

    def setup_row(self, factory, item):
        row = box(style="event")
        mark = box(spacing=10)
        row.dot = badge()
        row.level = label()
        mark.append(row.dot)
        mark.append(row.level)
        row.append(mark)
        row.date = label("", "muted")
        row.source = label(ellipsis=True)
        row.message = label(expand=True, ellipsis=True)
        for widget in (row.date, row.source, row.message):
            row.append(widget)
        right_click = Gtk.GestureClick(button=3)
        right_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        right_click.connect("pressed", self.row_context, item)
        row.add_controller(right_click)
        item.set_child(row)

    def row_context(self, gesture, count, x, y, item):
        point = item.get_child().translate_coordinates(self, x, y)
        if point is not None:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.context(item.get_position(), *point[-2:])

    def bind_row(self, factory, item):
        row = item.get_child()
        event = self.rows[int(item.get_item().get_string())]
        self.update_widths(row)
        row.dot.level = event.level
        row.dot.queue_draw()
        row.level.set_css_classes([NAMES[event.level]])
        row.level.set_text(LEVELS[event.level])
        row.date.set_text(event.date)
        row.source.set_text(" ".join(event.source.split()))
        row.message.set_text(" ".join(event.message[:1024].split("\n", 1)[0].split()))
        row.set_tooltip_text(event.message[:2048])

    def display(self, rows, empty, selected=None):
        self.rows = rows
        self.empty.set_text(empty)
        self.empty.set_visible(not rows)
        self.scroll.set_visible(bool(rows))
        n = self.model.get_n_items()
        self.model.splice(0, n, list(map(str, range(len(rows)))))
        if rows:
            index = next((i for i, row in enumerate(rows) if row.identity == selected), 0)
            self.selection.set_selected(index)
        if not selected:
            self.scroll.get_vadjustment().set_value(0)
