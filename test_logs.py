# SPDX-License-Identifier: MIT
import csv
from datetime import datetime
import gzip
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import logs


class JournalTests(unittest.TestCase):
    def record(self, i):
        return {"SYSLOG_IDENTIFIER": "firefox", "__CURSOR": str(i),
                "__REALTIME_TIMESTAMP": str(i * 1000000), "_PID": "42",
                "PRIORITY": "4", "MESSAGE": [65, 66, 0, 67]}

    def test_priority_and_binary(self):
        r = logs.journal_event(self.record(1), "raw")
        self.assertEqual((r.message, r.level, r.group), ("AB�C", 1, "Firefox"))
        self.assertEqual([logs.severity("error", i) for i in range(8)], [0, 0, 0, 0, 1, 2, 2, 2])
        self.assertEqual(logs.severity("Zeitüberschreitung: timeout"), 1)

    def test_groups(self):
        for name, category in zip(("kernel", "cups", "lightdm", "polkit-agent-helper-1", "NetworkManager", "apt-get",
                                    "firefox-bin", "chrome", "thunderbird", "soffice.bin", "vlc", "timeshift-gtk"),
                                   logs.SYSTEM + logs.APPS):
            self.assertEqual(logs.category(name), category)
        self.assertEqual(logs.category("systemd", "app-flatpak-org.mozilla.firefox-123.scope"), "Firefox")

    def test_sgx_only_known_kernel_notice_is_info(self):
        record = dict(self.record(1), PRIORITY="3", SYSLOG_IDENTIFIER="kernel",
                      MESSAGE="x86/cpu: SGX disabled or unsupported by BIOS.")
        raw = json.dumps(record)
        event = logs.journal_event(record, raw)
        self.assertEqual((event.group, event.level, event.raw), ("Kernel", 2, raw))
        self.assertFalse(list(logs.filtered([event], "Kernel", 0, "")))
        for change in (dict(SYSLOG_IDENTIFIER="example"), dict(MESSAGE="SGX driver error"),
                       dict(MESSAGE=record["MESSAGE"] + " Hardware failure")):
            self.assertEqual(logs.journal_event(record | change, raw).level, 0)

    def test_password_events_are_distinct_from_sessions(self):
        msg = "pam_ecryptfs: Error adding passphrase key token to user session keyring; rc = [-5]"
        record = dict(self.record(1), PRIORITY="3", SYSLOG_IDENTIFIER="polkit-agent-helper-1", MESSAGE=msg)
        event = logs.journal_event(record, json.dumps(record))
        self.assertEqual((event.group, event.level), ("Passwortabfrage", 0))
        self.assertEqual(logs.category("sudo", message="pam_unix(sudo:auth): authentication failure"), event.group)
        self.assertEqual(logs.category("sudo", message="pam_unix(sudo:session): session opened"), "Anmeldung")
        self.assertEqual(logs.category("lightdm", message="login successful"), "Anmeldung")
        line = "2026-01-01T10:00:00 host polkit-agent-helper-1[42]: " + msg
        self.assertEqual(logs.parse_line(line, 0, "auth.log").group, event.group)
        self.assertEqual(list(logs.filtered([event], logs.SYS, -1, "")), [event])

    @patch("logs.subprocess.run")
    def test_journal_paths_match_cursor_not_time(self, run):
        header = "File path: /log/system.journal\nFile path: /log/user.journal\n"
        run.side_effect = [MagicMock(stdout=header), MagicMock(stdout=b'{"__CURSOR":"c2"}\n'),
                           MagicMock(stdout=b'{"__CURSOR":"c1"}\n')]
        rows = [logs.journal_event(dict(self.record(1), __CURSOR=key), "{}") for key in ("c1", "c2", "c3")]
        logs.journal_paths(rows)
        self.assertEqual([r.path for r in rows], ["/log/user.journal", "/log/system.journal", ""])
        self.assertEqual(rows[1].kind, "journal")
        explicit = logs.journal_event(self.record(1), "{}", Path("/log/backup.journal"))
        self.assertEqual((explicit.path, explicit.kind), ("/log/backup.journal", "journal-file"))

    def test_filters(self):
        r = logs.journal_event(self.record(1), "raw")
        self.assertEqual(list(logs.filtered([r], logs.APP, 1, "FIREFOX")), [r])
        self.assertFalse(list(logs.filtered([r], logs.SYS, -1, "")))
        self.assertFalse(list(logs.filtered([r], logs.ALL, 0, "")))
        self.assertFalse(list(logs.filtered([r], "VLC", -1, "")))

    @patch("logs.journal_paths", lambda events: None)
    @patch("logs.local_sources", return_value=[])
    @patch("logs.subprocess.Popen")
    def test_incremental_journal(self, popen, sources):
        def proc(indices):
            p = MagicMock()
            p.__enter__.return_value = p
            p.stdout = io.BytesIO(b"".join((json.dumps(self.record(i)) + "\n").encode() for i in indices))
            p.wait.return_value = 0
            return p
        popen.side_effect = [proc([2, 1]), proc([3, 4]), proc([])]
        reader = logs.Reader()
        reader.load(0)
        rows, notes = reader.load(0)
        self.assertEqual([r.timestamp for r in rows], [4, 3, 2, 1])
        self.assertEqual(notes, [])
        self.assertEqual(reader.load(0)[0], rows)
        args = popen.call_args.args[0]
        self.assertIn("--after-cursor=4", args)
        self.assertNotIn("--reverse", args)


class FileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"test.log"

    def test_file_reload_and_expiry(self):
        reader = logs.Reader()
        self.path.write_text("2022-01-19 10:11:12 host vlc[99]: failed\n")
        rows, notes = reader.load(0, self.path)
        self.assertEqual(notes, [])
        self.assertEqual(rows[0].path, str(self.path))
        self.assertEqual((rows[0].pid, rows[0].level, rows[0].group), ("99", 0, "VLC"))
        self.assertFalse(reader.load(3600, self.path)[0])
        self.path.write_text("warning!\nnext\n")
        self.assertEqual([e.level for e in reader.load(3600, self.path)[0]], [2, 1])

    def test_log_formats(self):
        dt = datetime(2026, 1, 1)
        old = logs.parse_line("Dec 31 16:00:00 host sudo[123]: monitor", dt.timestamp(), "syslog")
        self.assertEqual(datetime.fromtimestamp(old.timestamp).year, 2025)
        self.assertEqual(old.group, "Anmeldung")
        row = logs.parse_line("2026-03-03T08:30:12.123456+01:00 host kernel: event", 0, "syslog")
        self.assertEqual(row.group, "Kernel")
        self.path.write_text("Start-Date: 2026-02-01  10:20:30\nInstall: test\n")
        rows, _ = logs.read_text(self.path, "APT", "Paketverwaltung")
        self.assertEqual(datetime.fromtimestamp(rows[0].timestamp), datetime(2026, 2, 1, 10, 20, 30))

    def test_gzip_and_oversize(self):
        self.path.write_bytes(gzip.compress(b"error: test\n"))
        self.assertEqual(logs.read_text(self.path)[0][0].level, 0)
        with patch.object(logs, "MAX_FILE", 5):
            self.assertRaises(ValueError, logs.read_text, self.path)
        self.path.write_bytes(b"abc\0\x01")
        self.assertRaises(ValueError, logs.read_text, self.path)
        self.path.unlink()
        os.mkfifo(self.path)
        self.assertRaises(ValueError, logs.read_text, self.path)

    def test_export(self):
        row = logs.Event(0, 1, "foo", " =2+2;\nÄ", "group", "private-raw", path="/var/log/example.log")
        logs.export_csv(self.path, [row])
        with self.path.open(encoding="utf-8-sig", newline="") as f:
            table = list(csv.reader(f, delimiter=";"))
        self.assertEqual(table[1][3], "' =2+2;\nÄ")
        self.assertNotIn("private-raw", self.path.read_text())
        self.assertEqual(table[1][-1], row.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
