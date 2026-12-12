"""Swallowed-error counter (fresh-eyes audit item 2, 2026-12-09).

~200 `except Exception` sites degrade silently (Yahoo resilience by
design). The NVDA options glitch was caught by eyeball, not by the
system. Fetch/parse swallow sites call note(context); run summaries
print one line — "swallowed errors: N (options:2, info:5)" — into
stdout/run records, never chat. Nil overhead, no behavior change.
"""
import threading

_lock = threading.Lock()
_counts = {}


def note(context):
    with _lock:
        _counts[context] = _counts.get(context, 0) + 1


def counts():
    with _lock:
        return dict(_counts)


def reset():
    with _lock:
        _counts.clear()


def summary_line():
    c = counts()
    total = sum(c.values())
    if not total:
        return "swallowed errors: 0"
    parts = ", ".join(f"{k}:{v}" for k, v in
                      sorted(c.items(), key=lambda kv: -kv[1]))
    return f"swallowed errors: {total} ({parts})"


def print_summary():
    print(summary_line())
