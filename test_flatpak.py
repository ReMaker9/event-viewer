# SPDX-License-Identifier: MIT
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import flatpak_journal
import logs


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.a = Path("/logs/system.journal")
        self.b = Path("/logs/user.journal")
        self.entries = {self.a: [40, 10], self.b: [30, 20]}

        def stream(path, since, until, notes):
            for stamp in self.entries[path]:
                if stamp >= since and (until is None or stamp <= until):
                    yield stamp * 1000000, path, stamp

        def record(handle, stamp):
            return {"__REALTIME_TIMESTAMP": str(stamp), "__CURSOR": str(handle),
                    "SYSLOG_IDENTIFIER": "kernel", "PRIORITY": "3",
                    "MESSAGE": "x86/cpu: SGX disabled or unsupported by BIOS."}

        for mock in (patch.object(logs, "FLATPAK", True),
                     patch.object(flatpak_journal, "files", lambda: self.entries.keys()),
                     patch.object(flatpak_journal, "_stream", stream),
                     patch.object(flatpak_journal, "_record", record),
                     patch.object(flatpak_journal, "_test", lambda h, cursor: str(h).encode() == cursor)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_interleaved_files_and_time_bounds(self):
        rows, cursor, notes = logs.journal(20, until=30)
        self.assertEqual([r.path for r in rows], [str(self.b), str(self.b)])
        self.assertEqual([r.timestamp for r in rows], [30, 20])
        self.assertEqual(cursor, "30")
        self.assertEqual(rows[0].level, 2)
        self.assertEqual(notes, [])
        rows, cursor, notes = logs.journal(0, cursor=cursor)
        self.assertEqual([(r.timestamp, r.path) for r in rows], [(40, str(self.a))])
        self.assertEqual(cursor, "40")

    def test_rotation_and_incremental_updates(self):
        reader = logs.Reader()
        with patch("logs.local_sources", return_value=[]):
            self.assertEqual(len(reader.load(0)[0]), 4)
            self.entries[self.b].insert(0, 50)
            self.assertEqual([e.timestamp for e in reader.load(0)[0]], [50, 40, 30, 20, 10])
            del self.entries[self.b]
            self.assertEqual([e.timestamp for e in reader.load(0)[0]], [40, 10])

    def test_limit_and_no_access(self):
        with patch.object(logs, "MAX_EVENTS", 2):
            rows, cursor, notes = logs.journal(0)
            self.assertEqual(len(rows), 2)
            self.assertTrue(notes)
        self.entries.clear()
        self.assertTrue(logs.journal(0)[2])

class JournalFileTests(unittest.TestCase):
    def test_invalid_file(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "invalid.journal"
            file.write_bytes(b"not a journal")
            rows, cursor, notes = flatpak_journal.journal(0, file)
            self.assertEqual(rows, [])
            self.assertTrue(notes)
