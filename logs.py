# SPDX-License-Identifier: MIT
"""Read systemd journals and bounded snapshots of local text logs."""
import csv
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime
import glob
import gzip
import io
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import tempfile
import time
import zlib

FLATPAK_ID = "io.github.ReMaker9.EventViewer"
FLATPAK = os.environ.get("FLATPAK_ID") == FLATPAK_ID and Path("/.flatpak-info").is_file()
HOST = socket.gethostname()
MAX_EVENTS = 25000
MAX_FILE = 8 * 1024 * 1024
MAX_JOURNAL = 64 * 1024 * 1024
LEVELS = ("Fehler", "Warnung", "Information")
PASSWORD = "Passwortabfrage"
SYSTEM = ("Kernel", "Dienste", "Anmeldung", PASSWORD, "Netzwerk", "Paketverwaltung")
APPS = ("Firefox", "Google Chrome", "Thunderbird", "LibreOffice", "VLC", "Timeshift")
ALL = "Alle Ereignisse"
SYS = "Systemprotokolle"
APP = "Anwendungen"
APP_IDS = (
    r"firefox|org.mozilla.firefox", r"google-chrome|chrome|chromium",
    r"thunderbird|org.mozilla.thunderbird", r"libreoffice|soffice|oosplash",
    r"vlc|org.videolan.vlc", r"timeshift",
)
APP_RE = [re.compile(r"(?<![a-z0-9])(?:" + pat.replace(".", r"\.") + r")(?![a-z0-9])")
          for pat in APP_IDS]
AUTH = re.compile(r"sshd|sudo|polkit|pam_|systemd-logind|lightdm|gdm|login|su\b|passwd")
NET = re.compile(r"networkmanager|nm-|dhclient|dhcpcd|wpa_supplicant|systemd-(networkd|resolved)|openvpn|avahi|wireguard|iwd\b")
PKG = re.compile(r"\bapt|dpkg|packagekit|mintupdate|unattended-upgrades|flatpak|snapd")
ERROR = re.compile(r"\b(error|err|fail(ed|ure)?|fatal|panic|critical|fehler|fehlgeschlagen|aborted|exception)\b", re.I)
WARN = re.compile(r"\b(warn(ing|ung)?|timeout|deprecated|achtung)\b", re.I)


def clean(value):
    if isinstance(value, list):
        if all(isinstance(n, int) and 0 <= n < 256 for n in value):
            value = bytes(value).decode(errors="replace")
        else:
            value = ", ".join(map(str, value))
    return str(value if value is not None else "").replace("\0", "�").encode(errors="replace").decode()


SGX_NOTICE = re.compile(r"x86/cpu:\s*SGX disabled(?: or unsupported)? by BIOS\.?", re.I)
PASSWORD_SOURCES = re.compile(r"(?:polkit-agent-helper(?:-\d+)?|unix_chkpwd|systemd-ask-password(?:-.*)?|ssh-askpass)", re.I)
PASSWORD_MESSAGE = re.compile(
    r"\bpam_[\w-]+\([^)]*:auth\)|\bpam_ecryptfs:.*\bpassphrase\b|"
    r"\b(?:incorrect password attempts?|authentication failure|password required|failed password)\b", re.I)


def category(source, unit="", transport="", facility="", message=""):
    name = f"{source} {unit}".lower()
    if transport == "kernel" or source.lower() == "kernel":
        return SYSTEM[0]
    if (PASSWORD_SOURCES.fullmatch(source) or
            (AUTH.search(name) or facility in ("4", "10")) and PASSWORD_MESSAGE.search(message)):
        return PASSWORD
    for app, pattern in zip(APPS, APP_RE):
        if pattern.search(name):
            return app
    if AUTH.search(name) or facility in ("4", "10"):
        return SYSTEM[2]
    if NET.search(name):
        return "Netzwerk"
    if PKG.search(name):
        return "Paketverwaltung"
    return SYSTEM[1]


def severity(message, priority=None, *, kernel=False):
    if kernel and SGX_NOTICE.fullmatch(message.strip()):
        return 2
    if str(priority) in ("0", "1", "2", "3", "4", "5", "6", "7"):
        return 0 if int(priority) <= 3 else 1 if int(priority) == 4 else 2
    return 0 if ERROR.search(message) else 1 if WARN.search(message) else 2


@dataclass(frozen=True, slots=True)
class Event:
    timestamp: float
    level: int
    source: str
    message: str
    group: str
    raw: str
    pid: str = ""
    host: str = HOST
    path: str = ""
    cursor: str = ""
    kind: str = "text"

    @property
    def date(self):
        return datetime.fromtimestamp(self.timestamp).strftime("%d.%m.%Y   %H:%M:%S")

    @property
    def identity(self):
        return self.timestamp, self.source, self.pid, self.message, self.cursor, self.path


def journal_event(record, raw, path=None):
    stamp = int(record["__REALTIME_TIMESTAMP"]) / 1e6
    datetime.fromtimestamp(stamp)
    unit = clean(record.get("_SYSTEMD_USER_UNIT") or record.get("_SYSTEMD_UNIT"))
    source = clean(record.get("SYSLOG_IDENTIFIER") or record.get("_COMM") or unit or "Journal")
    msg = clean(record.get("MESSAGE")) or "(Keine Textmeldung)"
    group = category(source, unit, record.get("_TRANSPORT"), clean(record.get("SYSLOG_FACILITY")), msg)
    level = severity(msg, clean(record.get("PRIORITY")), kernel=group == "Kernel")
    return Event(stamp, level, source, msg, group, raw,
                 clean(record.get("_PID") or record.get("SYSLOG_PID")), clean(record.get("_HOSTNAME")) or HOST,
                 str(path.absolute()) if path else "", clean(record.get("__CURSOR")),
                 "journal-file" if path else "journal")


def journal_files(start, end):
    """Narrow down candidates by time, never infer the file from its name or UID."""
    result = subprocess.run(
        ["/usr/bin/journalctl", "--header", "--no-pager", "--quiet"],
        env={**os.environ, "LC_ALL": "C"}, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=5, check=True, text=True, errors="replace")
    for section in result.stdout.split("File path: ")[1:]:
        filename = section.splitlines()[0]
        if not filename.startswith("/") or not filename.endswith((".journal", ".journal~")):
            continue
        times = re.findall(r"^(?:Head|Tail) realtime timestamp: .*\(([0-9a-fA-F]+)\)$", section, re.M)
        if len(times) == 2:
            first, last = sorted(int(t, 16) / 1e6 for t in times)
            if first > end or last < start:
                continue
        yield filename


def journal_paths(events):
    """Verify individual cursors in each candidate (system and user journals overlap)."""
    pending = {e.cursor: i for i, e in enumerate(events) if e.cursor}
    if not pending:
        return
    start = int(min(e.timestamp for e in events))
    end = int(max(e.timestamp for e in events)) + 1
    try:
        for path in journal_files(start, end):
            args = ["/usr/bin/journalctl", "--file=" + glob.escape(path), "--no-pager", "--quiet",
                    "--output=json", "--output-fields=__CURSOR", "--reverse", f"--lines={MAX_EVENTS}",
                    f"--since=@{start}", f"--until=@{end}"]
            try:
                result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        timeout=5, check=True)
            except (OSError, subprocess.SubprocessError):
                continue
            for line in result.stdout.splitlines():
                try:
                    cursor = json.loads(line)["__CURSOR"]
                except (KeyError, TypeError, ValueError):
                    continue
                index = pending.pop(cursor, None)
                if index is not None:
                    events[index] = replace(events[index], path=path)
                    if not pending:
                        return
    except (OSError, subprocess.SubprocessError):
        # A missing or unreadable header must never hide an event.
        return


def journal(since, path=None, cursor=None, until=None):
    if FLATPAK:
        from flatpak_journal import journal as read_journal
        return read_journal(since, path, cursor, until)

    args = ["/usr/bin/journalctl", "--no-pager", "--quiet", "--output=json"]
    if not cursor:
        args.extend(("--reverse", "--lines=" + str(MAX_EVENTS + 1)))
    if cursor:
        args.append("--after-cursor=" + cursor)
    elif since:
        args.append("--since=@" + str(int(since)))
    if until is not None:
        args.append(f"--until=@{until:.6f}")
    if path:
        if not path.is_file():
            raise OSError("Keine reguläre Journaldatei")
        args.append("--file=" + glob.escape(str(path.absolute())))
    events, warnings, latest = [], [], cursor
    # Bound memory even for unusually large journal entries. Read newest first.
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        size = 0
        try:
            for line in iter(lambda: proc.stdout.readline(2**20), b""):
                size += len(line)
                if size > MAX_JOURNAL or len(events) >= MAX_EVENTS or not line.endswith(b"\n"):
                    warnings.append("Journal begrenzt · kürzeren Zeitraum wählen")
                    proc.terminate()
                    break
                raw = line.decode(errors="replace").strip()
                try:
                    record = json.loads(raw)
                    event = journal_event(record, raw, path)
                    if cursor or not events:
                        latest = record.get("__CURSOR")
                    events.append(event)
                except (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError):
                    if not warnings:
                        warnings.append(raw[:160] if not raw.startswith("{") else "Ungültiger Journaleintrag")
        finally:
            proc.stdout.close()
            if proc.wait() and not warnings:
                warnings.append("Journal nicht lesbar")
    if not path:
        journal_paths(events)
    if cursor:
        events.reverse()
    return events, latest, warnings


ISO = re.compile(r"^\[?(\d{4}-\d\d-\d\d[ T]+\d\d:\d\d:\d\d(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?)\]?\s*(.*)")
SYSLOG = re.compile(r"^([A-Z][a-z]{2})\s+(\d+) (\d\d:\d\d:\d\d) (.*)")
SOURCE = re.compile(r"^(?:(\S+) )?([\w./@+-]+)(?:\[(\d+)\])?:\s+(.*)")
CLOCK = re.compile(r"^\[?(\d\d:\d\d:\d\d)\]?\s+(.*)")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def parse_line(line, fallback, default, group=None, *, path="", kind="text"):
    stamp, msg, host, source, pid = fallback, line, HOST, default, ""
    match = ISO.match(line)
    old = SYSLOG.match(line)
    clock = CLOCK.match(line)
    try:
        if match:
            value = re.sub(" +", " ", match[1]).replace("Z", "+00:00")
            stamp = datetime.fromisoformat(value).timestamp()
            msg = match[2] or line
        elif old:
            dt = datetime.fromtimestamp(fallback)
            dt = datetime.strptime(f"{dt.year}-{MONTHS.index(old[1])+1}-{old[2]} {old[3]}", "%Y-%m-%d %H:%M:%S")
            if dt.timestamp() > fallback + 86400:
                dt = dt.replace(year=dt.year - 1)
            stamp, msg = dt.timestamp(), old[4]
        elif clock:
            dt = datetime.fromtimestamp(fallback)
            h, m, s = map(int, clock[1].split(":"))
            stamp = dt.replace(hour=h, minute=m, second=s, microsecond=0).timestamp()
            msg = clock[2]
        datetime.fromtimestamp(stamp)
    except (ValueError, OverflowError, OSError):
        stamp = fallback
    fields = SOURCE.match(msg)
    if fields and not group and (match or old):
        host, source, pid, msg = fields.groups()
    group = group or category(source, message=msg)
    level = severity(msg if group == "Kernel" else line, kernel=group == "Kernel")
    return Event(stamp, level, source, msg, group, line, pid or "", host or HOST, path=path, kind=kind)


def read_text(path, source=None, group=None, *, nofollow=False):
    """Read regular files only, including gzip with a bounded expansion."""
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("Keine reguläre Protokolldatei")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY
    fd = os.open(path, flags | os.O_NOFOLLOW if nofollow else flags)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Keine reguläre Protokolldatei")
        is_gzip = f.read(2) == b"\x1f\x8b"
        f.seek(0)
        if is_gzip:
            with gzip.GzipFile(fileobj=f) as gz:
                data = gz.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                raise ValueError("Entpackte Datei überschreitet 8 MiB")
        else:
            if info.st_size > MAX_FILE:
                f.seek(info.st_size - MAX_FILE)
                f.readline(MAX_FILE)
            data = f.read(MAX_FILE)
    if b"\0" in data:
        raise ValueError("Binärdatei · Textprotokoll oder .journal wählen")
    lines = deque((line for line in io.BytesIO(data) if line.strip()), maxlen=MAX_EVENTS + 1)
    limited = len(lines) > MAX_EVENTS or (not is_gzip and info.st_size > MAX_FILE)
    if len(lines) > MAX_EVENTS:
        lines.popleft()
    result = []
    stamp = info.st_mtime
    filename = str(path.absolute())
    for line in lines:
        text = line.decode(errors="replace").rstrip()
        if text.startswith("Start-Date:"):
            stamp = parse_line(text[11:].strip(), info.st_mtime, "APT").timestamp
        result.append(parse_line(text, stamp, source or path.name, group,
                                 path=filename, kind="gzip" if is_gzip else "text"))
    return result[::-1], limited


def local_sources():
    yield Path("/var/log/dpkg.log"), "dpkg", "Paketverwaltung"
    yield Path("/var/log/apt/history.log"), "APT", "Paketverwaltung"
    for base in (Path.home()/".config/google-chrome", Path.home()/".config/chromium"):
        yield base/"chrome_debug.log", "chrome", APPS[1]
    try:
        for path in sorted(Path("/var/log/timeshift").glob("*.log"), reverse=True)[:12]:
            yield path, "timeshift", APPS[-1]
    except OSError:
        pass


class Reader:
    """Used by one background worker at a time."""
    def __init__(self):
        self.cache = {}
        self.snapshot = []
        self.cursor = self.key = None
        self.journal_notes = []

    def load(self, seconds, file=None, refresh=False, *, until=None):
        end = time.time() if until is None else until
        since = end - seconds if seconds else 0
        notes = []
        paths = []
        events = []
        if not file or file.suffix in (".journal", ".journal~"):
            key = (seconds, file, until)
            cursor = self.cursor if self.key == key and not refresh else None
            try:
                new, latest, warnings = journal(since, file, cursor, until)
                if cursor and warnings:
                    new, latest, warnings = journal(since, file, until=until)
                    cursor = None
                if not cursor:
                    self.snapshot = []
                    self.journal_notes = warnings
                self.key, self.cursor = key, latest
                batch = new + self.snapshot
                if len(batch) > MAX_EVENTS:
                    self.journal_notes = ["Journal auf 25.000 Einträge begrenzt"]
                self.snapshot = [r for r in batch[:MAX_EVENTS] if r.timestamp >= since]
                events.extend(self.snapshot)
                notes.extend(self.journal_notes)
            except OSError as exc:
                notes.append(str(exc))
            if not file:
                paths.extend(local_sources())
                if not events:
                    paths.append((Path("/var/log/syslog"), None, None))
        else:
            paths.append((file, None, None))
        current = {}
        for path, source, group in paths:
            try:
                info = path.stat()
                key = (path, info.st_ino, info.st_mtime_ns, info.st_size, source)
                if key in self.cache and not refresh:
                    result = self.cache[key]
                else:
                    result = read_text(path, source, group, nofollow=file is None)
                current[key] = result
                rows, limited = result
                events.extend(r for r in rows if r.timestamp >= since)
                if limited and (file or not rows or rows[-1].timestamp >= since):
                    notes.append(f"{path.name} gekürzt")
            except (OSError, EOFError, ValueError, zlib.error) as exc:
                if file or not isinstance(exc, FileNotFoundError):
                    notes.append(f"{path.name} · {exc}")
        self.cache = current
        if until is not None:
            events = [r for r in events if r.timestamp <= until]
        events.sort(key=lambda r: r.timestamp, reverse=True)
        return events, notes


def filtered(events, group, level, query):
    needle = query.casefold().strip()
    for r in events:
        if group == SYS and r.group not in SYSTEM or group == APP and r.group not in APPS:
            continue
        if group not in (SYS, APP, ALL) and group != r.group:
            continue
        if level >= 0 and r.level != level:
            continue
        if needle and not any(needle in s.casefold() for s in (r.message, r.source, r.host, r.pid, r.group)):
            continue
        yield r


def csv_cell(text):
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\r", "\t", "\n")) else text


def export_csv(path, events):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                         dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            writer = csv.writer(out, delimiter=";")
            writer.writerow(("Stufe", "Datum und Uhrzeit", "Quelle", "Meldung", "Protokoll", "Prozess-ID", "Computer", "Protokolldatei"))
            for r in events:
                writer.writerow(map(csv_cell, (LEVELS[r.level], r.date, r.source, r.message, r.group, r.pid, r.host, r.path)))
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
