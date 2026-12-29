# SPDX-License-Identifier: MIT
import io
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import logs
import mcp_server as mcp


def request(method, params=None, ident=1):
    return {"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}}


INIT = request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                              "clientInfo": {"name": "integration-test", "version": "1"}})
READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}


class MCPTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for guard in (patch.dict(os.environ, XDG_CONFIG_HOME=folder.name),
                      patch("mcp_server.os.geteuid", return_value=1000)):
            guard.start()
            self.addCleanup(guard.stop)
        self.server = mcp.Server()
        reply = self.server.handle(INIT)
        self.assertIn("tools", reply["result"]["capabilities"])
        self.assertIsNone(self.server.handle(READY))
        now = time.time()
        rows = [logs.Event(now - 60, 0, "NetworkManager", "WLAN fehlt", "Netzwerk", "private", "12", "mint", path="/var/log/example.log"),
                logs.Event(now - 120, 1, "firefox", "Warnung", "Firefox", "raw2"),
                logs.Event(now - 180, 2, "vlc", "Info", "VLC", "raw3"),
                logs.Event(now - 90000, 0, "kernel", "alt", "Kernel", "raw4")]
        load = patch("logs.Reader.load", return_value=(rows, []))
        self.load = load.start()
        self.addCleanup(load.stop)

    def call(self, name, fails=False, **args):
        reply = self.server.handle(request("tools/call", {"name": name, "arguments": args}))
        result = reply["result"]
        self.assertEqual(result["isError"], fails, reply)
        text = result["content"][0]["text"]
        return text if fails else json.loads(text)

    def test_stdio_disabled_without_display(self):
        messages = [INIT, READY, request("ping"), request("tools/list"),
                    request("tools/call", {"name": "list_sources"})]
        env = os.environ.copy()
        env.pop("DISPLAY", None)
        exe = Path(__file__).resolve().with_name("event-viewer")
        result = subprocess.run([exe, "--mcp"], env=env, input="".join(json.dumps(m)+"\n" for m in messages),
                                capture_output=True, text=True, timeout=5, check=True)
        self.assertFalse(result.stderr)
        init, ping, listing, denied = map(json.loads, result.stdout.splitlines())
        self.assertEqual(init["result"]["serverInfo"]["version"], mcp.VERSION)
        self.assertEqual(ping["result"], {})
        self.assertEqual(len(listing["result"]["tools"]), 6)
        self.assertTrue(denied["result"]["isError"])
        self.assertIn("ausgeschaltet", str(denied))
        self.assertFalse(mcp.settings_path().exists())

    def test_protocol_errors(self):
        self.assertIn("error", mcp.Server().handle(request("tools/list")))
        self.assertIn("error", self.server.handle(request("tools/call", {"name": "write"})))
        self.assertIn("error", self.server.handle(request("shutdown")))
        src = io.BytesIO(b"garbage\n" + b"x" * 70000 + b"\n" + json.dumps(INIT).encode()+b"\n")
        dst = io.BytesIO()
        mcp.serve(src, dst)
        parse, size, init = map(json.loads, dst.getvalue().splitlines())
        self.assertEqual(parse["error"]["code"], -32700)
        self.assertEqual(size["error"]["code"], -32600)
        self.assertIn("result", init)

    def test_disabled_and_invalid_arguments_never_read(self):
        self.call("list_sources", True)
        mcp.set_access(1)
        for args in ({"file": "/etc/passwd"}, {"path": "foo"}, {"hours": -1}, {"hours": 721},
                     {"limit": 51}, {"offset": True}, {"until": "2026-99-11"}, {"group": "other"}):
            self.call("get_events", True, **args)
        self.call("search_events", True, query=" ")
        self.call("search_events", True)
        self.call("get_errors", True, include_warnings="false")
        self.load.assert_not_called()

    def test_all_queries(self):
        mcp.set_access(1)
        self.assertEqual(mcp.settings_path().stat().st_mode & 0o777, 0o600)
        sources = self.call("list_sources")
        self.assertEqual(sources["source_count"], 3)
        self.assertEqual(sources["groups"]["Netzwerk"], 1)
        events = self.call("get_events", limit=1)
        self.assertEqual(events["next_offset"], 1)
        self.assertNotIn("private", str(events))
        self.assertEqual(self.call("get_events", offset=1)["events"][0]["source"], "firefox")
        self.assertEqual(self.call("get_events", group=logs.APP)["total"], 2)
        self.assertEqual(self.call("get_events", level="Warnung")["total"], 1)
        self.assertEqual(self.call("get_events", source="VLC")["total"], 1)
        self.assertEqual(self.call("get_errors")["total"], 2)
        self.assertEqual(self.call("get_errors", include_warnings=False)["total"], 1)
        self.assertEqual(self.call("search_events", query="wlan")["total"], 1)
        self.assertEqual(self.call("get_statistics", hours=48)["levels"]["Fehler"], 2)
        self.assertEqual(self.call("get_statistics", until=mcp.iso(time.time()-100))["total"], 2)

    def test_raw_permission_and_revocation(self):
        mcp.set_access(2)
        ident = self.call("get_events")["events"][0]["event_id"]
        details = self.call("get_event_details", event_id=ident)
        self.assertNotIn("raw", details)
        self.assertEqual(details["path"], "/var/log/example.log")
        self.assertEqual(self.call("get_event_details", event_id=ident, include_raw=True)["raw"], "private")
        mcp.set_access(1)
        self.call("get_event_details", True, event_id=ident, include_raw=True)
        mcp.set_access(0)
        self.call("get_event_details", True, event_id=ident)
        self.assertFalse(self.server.tools.recent)
        self.assertEqual(self.load.call_count, 1)


class ReaderIntegration(unittest.TestCase):
    def test_scoped_read_and_disallowed_link(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_CONFIG_HOME=folder), \
                patch("mcp_server.os.geteuid", return_value=1000):
            mcp.set_access(1)
            path = Path(folder) / "sample.log"
            path.write_text("2025-01-03 02:00:00 host vlc[1]: newer\n"
                            "2025-01-01 03:00:00 host vlc[1]: failed\n")
            link = Path(folder) / "link.log"
            link.symlink_to(path)
            stamp = datetime(2025, 1, 1, 4).timestamp()
            entry = logs.Event(stamp, 1, "firefox", "warn", "Firefox", "raw")
            with patch("logs.journal", return_value=([entry], None, [])) as journal, \
                    patch("logs.local_sources", return_value=[(path, None, None), (link, None, None)]):
                result = mcp.LogTools().call("get_events", {"until": "2025-01-01T04:30:00", "hours": 3})
                self.assertEqual(result["total"], 2)
                self.assertEqual(result["events"][1]["message"], "failed")
                self.assertTrue(result["warnings"])
                self.assertEqual(journal.call_args.args[3], datetime(2025, 1, 1, 4, 30).timestamp())
