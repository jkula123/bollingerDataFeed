"""Atomic JSON state/cache IO (audit item 3, John approved 2026-12-09).

State and cache files were written in place (open("w") / write_text),
so a crash mid-write corrupted them. save_json_atomic writes a temp
file in the same directory and os.replace()s it over the target —
readers see the old file or the new one, never a torn one.

Also: pruning for the per-ticker-per-day caches (options_cache.json,
earnings_cache.json — keys "TICKER|YYYY-MM-DD"), which grew forever.
The options bad-pull guard needs only the last 5 pulls per ticker;
14 days is ample.
"""
import json
import os
import tempfile
from datetime import date, timedelta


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
        prune_dated_keys(self._data, days=self.prune_days)
        save_json_atomic(self.path, self._data)
        try:
            self._mtime = os.path.getmtime(self.path)
        except OSError:
            self._mtime = None
