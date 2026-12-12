"""Atomic JSON state/cache IO (audit item 3, John approved 2026-12-09).

State and cache files were written in place (open("w") / write_text),
so a crash mid-write corrupted them. save_json_atomic writes a temp
file in the same directory and os.replace()s it over the target —
readers see the old file or the new one, never a torn one.

Also: pruning for the per-ticker-per-day caches (options_cache.json,
earnings_cache.json — keys "TICKER|YYYY-MM-DD"), which grew forever.
The options bad-pull guard needs only the last 5 pulls per ticker;
14 days is ample.

Locking (audit item 1, 2026-12-09): overlapping crons (Wed/Fri
06:52 Bottoms+Tops, TA 06:45, Saturday chain) share cache files;
atomic replace prevented corruption but last-writer-wins silently
lost entries. file_lock() is an flock on "<path>.lock";
DatedCacheFile.save() re-reads and merges under the lock.
"""
import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import date, timedelta


@contextmanager
def file_lock(path):
    """Exclusive flock on "<path>.lock" for the block's duration."""
    lock_path = str(path) + ".lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def merge_dicts(disk, memory):
    """Merge two dict-shaped caches; memory wins per key, one level
    deep for dict values (insider cache kinds under one dated key)."""
    merged = dict(disk) if isinstance(disk, dict) else {}
    for key, value in (memory or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def load_json(path, default=None):
    """Parsed JSON at path, or default on any failure."""
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save_json_atomic(path, obj, **dump_kwargs):
    """Write obj as JSON to path atomically (tmp file + os.replace)."""
    path = str(path)
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, **dump_kwargs)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def prune_dated_keys(cache, days=14, today=None):
    """Drop "TICKER|YYYY-MM-DD" keys older than `days` (in place).

    Keys that don't parse as dated are kept. Returns the cache.
    """
    if not isinstance(cache, dict):
        return cache
    cutoff = (today or date.today()) - timedelta(days=days)
    for key in list(cache):
        try:
            stamp = date.fromisoformat(str(key).rsplit("|", 1)[1])
        except Exception:
            continue
        if stamp < cutoff:
            del cache[key]
    return cache


class DatedCacheFile:
    """In-process memo of a dated-key JSON cache file.

    Loaded once per process; reloaded only when the file's mtime
    changes (so a same-day second process still sees the first
    process's pulls). save() prunes old keys and writes atomically.
    """

    def __init__(self, path, prune_days=14):
        self.path = str(path)
        self.prune_days = prune_days
        self._data = None
        self._mtime = None

    def load(self):
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            mtime = None
        if self._data is None or mtime != self._mtime:
            data = load_json(self.path, {})
            self._data = data if isinstance(data, dict) else {}
            self._mtime = mtime
        return self._data

    def save(self):
        # Merge under lock: another process may have saved entries
        # since our load; re-read disk and keep both sets.
        with file_lock(self.path):
            disk = load_json(self.path, {})
            merged = merge_dicts(disk, self._data or {})
            prune_dated_keys(merged, days=self.prune_days)
            save_json_atomic(self.path, merged)
            self._data = merged
        try:
            self._mtime = os.path.getmtime(self.path)
        except OSError:
            self._mtime = None
