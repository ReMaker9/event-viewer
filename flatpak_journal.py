# SPDX-License-Identifier: MIT
"""Read the mounted journal files through the Flatpak runtime's libsystemd."""
from contextlib import ExitStack, closing
import ctypes as c
from dataclasses import replace
import heapq
import json
import os
from pathlib import Path

import logs


def _check(value, function, args):
    if value < 0:
        raise OSError(-value, os.strerror(-value))
    return value


sd = c.CDLL("libsystemd.so.0")
free = c.CDLL(None).free
free.argtypes, free.restype = [c.c_void_p], None
ptr = c.c_void_p


def _function(name, *args, void=False):
    func = getattr(sd, "sd_journal_" + name)
    func.argtypes = args
    func.restype = None if void else c.c_int
    if not void:
        func.errcheck = _check
    return func


_open = _function("open_files", c.POINTER(ptr), c.POINTER(c.c_char_p), c.c_int)
_close = _function("close", ptr, void=True)
_tail = _function("seek_tail", ptr)
_seek = _function("seek_realtime_usec", ptr, c.c_uint64)
_previous = _function("previous", ptr)
_time = _function("get_realtime_usec", ptr, c.POINTER(c.c_uint64))
_cursor = _function("get_cursor", ptr, c.POINTER(c.c_char_p))
_test = _function("test_cursor", ptr, c.c_char_p)
_restart = _function("restart_data", ptr, void=True)
_field = _function("enumerate_available_data", ptr, c.POINTER(ptr), c.POINTER(c.c_size_t))


def _record(handle, timestamp):
    cursor = c.c_char_p()
    _cursor(handle, c.byref(cursor))
    try:
        record = {"__CURSOR": cursor.value.decode(), "__REALTIME_TIMESTAMP": str(timestamp)}
    finally:
        free(cursor)
    _restart(handle)
    address, length = ptr(), c.c_size_t()
    remaining = 1024 * 1024
    while _field(handle, c.byref(address), c.byref(length)):
        remaining -= length.value
        if remaining < 0:
            record["__TRUNCATED"] = True
            break
        data = c.string_at(address, length.value)
        key, _, content = data.partition(b"=")
        key = key.decode(errors="replace")
        value = content.decode(errors="replace")
        if key in record:
            old = record[key]
            if not isinstance(old, list):
                record[key] = [old]
            record[key].append(value)
        else:
            record[key] = value
    return record


def _stream(file, since, until, notes):
    """Yield a positioned handle. Only decode records selected by the merge."""
    handle, stamp = ptr(), c.c_uint64()
    try:
        files = (c.c_char_p * 2)(os.fsencode(file), None)
        _open(c.byref(handle), files, 0)
        if until is None:
            _tail(handle)
        else:
            _seek(handle, int(until * 1e6) + 1)
        while _previous(handle):
            _time(handle, c.byref(stamp))
            if stamp.value < since * 1e6:
                break
            if until is None or stamp.value <= until * 1e6:
                yield stamp.value, file, handle
    except OSError as exc:
        notes.append(f"{file.name} · {exc.strerror}")
    finally:
        if handle:
            _close(handle)


def files():
    for root in (Path("/var/log/journal"), Path("/run/log/journal")):
        for folder in root.glob("*"):
            if folder.is_symlink() or not folder.is_dir():
                continue
            for file in folder.glob("*.journal"):
                if not file.is_symlink() and file.is_file() and os.access(file, os.R_OK):
                    yield file


def journal(since, path=None, cursor=None, until=None):
    if path and not path.is_file():
        raise OSError("Keine reguläre Journaldatei")
    paths = [path] if path else sorted(files())
    if not paths:
        return [], None, ["Kein lesbares Journal im Flatpak"]
    rows, notes, size = [], [], 0
    matched = False
    with ExitStack() as stack:
        streams = [stack.enter_context(closing(_stream(p, since, until, notes))) for p in paths]
        for stamp, file, handle in heapq.merge(*streams, key=lambda x: x[0], reverse=True):
            if cursor and _test(handle, cursor.encode()):
                matched = True
                break
            if len(rows) >= logs.MAX_EVENTS:
                notes.append("Journal auf 25.000 Einträge begrenzt")
                break
            try:
                record = _record(handle, stamp)
                raw = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
                size += len(raw.encode())
                if size > logs.MAX_JOURNAL:
                    notes.append("Journal begrenzt · kürzeren Zeitraum wählen")
                    break
                event = logs.journal_event(record, raw, path)
                rows.append(replace(event, path=str(file)) if not path else event)
            except (OSError, ValueError, OverflowError):
                if not notes:
                    notes.append("Ungültiger Journaleintrag")
    if cursor and not matched:
        # Reader retries without a cursor, replacing its snapshot after rotation.
        return [], None, ["Journal wird neu eingelesen"]
    return rows, rows[0].cursor if rows else cursor, notes
