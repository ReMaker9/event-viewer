# SPDX-License-Identifier: MIT
"""Run in an isolated graphical session with EVENT_VIEWER_TEST_GUI=1."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.environ.get("EVENT_VIEWER_TEST_GUI") == "1", "opt-in GTK integration test")
class WindowTests(unittest.TestCase):
    def test_viewer(self):
        from application import Application, Window, GLib, logs, terminal_command
        app = Application()
        app.register(None)
        with tempfile.TemporaryDirectory() as tmp:
            import mcp_server
            profile = patch.dict(os.environ, XDG_CONFIG_HOME=tmp)
            profile.start()
            self.addCleanup(profile.stop)
            file = Path(tmp)/"test (1); file.log"
            file.write_text("2025-01-01 10:11:12 host vlc[2]: error: sound\n"
                            "2025-01-01 10:10:01 host firefox[3]: warning: example\n")
            window = Window(app, file)
            self.addCleanup(window.close)
            window.present()

            def spin():
                deadline = time.monotonic() + 5
                ready = time.monotonic() + .25
                while time.monotonic() < ready or window.busy:
                    GLib.MainContext.default().iteration(False)
                    time.sleep(.002)
                    self.assertLess(time.monotonic(), deadline)
            spin()
            self.assertFalse(window.mcp_enabled.get_active())
            self.assertFalse(window.mcp_raw.get_sensitive())
            window.mcp_enabled.set_active(True)
            self.assertEqual(mcp_server.access(), 1)
            window.mcp_raw.set_active(True)
            self.assertEqual(mcp_server.access(), 2)
            window.mcp_enabled.set_active(False)
            self.assertFalse(window.mcp_raw.get_active())
            self.assertEqual(mcp_server.access(), 0)
            self.assertEqual(len(window.table.rows), 2)
            self.assertEqual(window.current.source, "vlc")
            self.assertEqual(window.log_path.get_text(), str(file))
            self.assertIn("Passwortabfrage", window.nav)
            window.open_context(1, 150, 65)
            self.assertEqual(window.current.source, "firefox")
            self.assertTrue(window.folder_btn.get_sensitive())
            self.assertTrue(window.tail_btn.get_sensitive())
            with patch("application.shutil.which", return_value="/usr/bin/test-terminal"):
                args = terminal_command(window.context_event)
                self.assertEqual(args[-4:], ["/usr/bin/tail", "-f", "--", str(file)])
                journal = logs.Event(1, 0, "kernel", "", "Kernel", "{}", kind="journal")
                self.assertEqual(terminal_command(journal)[-4:],
                                 ["/usr/bin/journalctl", "--follow", "--no-pager", "--identifier=kernel"])
            if logs.FLATPAK:
                from gi.repository import Gtk
                from flatpak_live import LiveWindow
                import shlex
                window.open_terminal()
                spin()
                live = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, LiveWindow))
                self.assertIn("vlc[2]", live.last)
                self.assertEqual(shlex.split(live.command), ["/usr/bin/tail", "-f", "--", str(file)])
                live.copy_command()
                live.pause.set_active(True)
                previous = file.read_text()
                file.write_text(previous + "new line\n")
                live.tick()
                spin()
                self.assertNotIn("new line", live.last)
                live.pause.set_active(False)
                spin()
                self.assertTrue(live.last.endswith("new line"))
                live.close()
                spin()
                self.assertFalse(live.timer)
                file.write_text(previous)
            window.context_menu.popdown()
            window.sort(1)
            self.assertEqual(window.current.source, "firefox")
            window.table.selection.set_selected(1)
            window.tabs[1].emit("clicked")
            self.assertTrue(window.raw)
            self.assertIn("vlc[2]", window.raw_content())
            window.copy_text()
            window.set_level(2)
            self.assertEqual(window.current.level, 1)
            window.search.set_text("sound")
            spin()
            self.assertIsNone(window.current)
            window.set_level(0)
            self.assertEqual(len(window.table.rows), 1)
            window.search.set_text("")
            window.set_time(0)
            spin()
            self.assertFalse(window.table.rows)
            window.set_time(4)
            spin()
            window.live.set_active(False)
            file.write_text("error: changed\n")
            window.tick()
            self.assertEqual(len(window.table.rows), 2)
            window.live.set_active(True)
            spin()
            self.assertEqual(window.current.message, "error: changed")
            self.assertEqual(sum(sum(b) for b in window.chart.bins), 1)
            window.reader.load = lambda *args: ([], [])
            window.nav[logs.APPS[0]].emit("clicked")
            spin()
            self.assertEqual(window.group, "Firefox")
            self.assertIsNone(window.path)
            self.assertTrue(window.table.empty.get_visible())
