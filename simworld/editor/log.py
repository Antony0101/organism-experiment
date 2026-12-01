"""Bounded human-readable diagnostics, separate from deterministic world state."""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

LEVELS = ("debug", "info", "warning", "error")
__all__ = ["LEVELS", "LogEntry", "LogModel"]


def _level(level):
    if level not in LEVELS:
        raise ValueError(f"Invalid log level {level!r}; expected {LEVELS}.")
    return LEVELS.index(level)


@dataclass(frozen=True)
class LogEntry:
    level: str
    message: str
    source: str = "editor"
    stamp: datetime = field(default_factory=lambda: datetime.now().astimezone())
    seq: int = 0

    def __post_init__(self):
        _level(self.level)

    def format(self):
        return f"[{self.stamp:%H:%M:%S}] {self.level.upper():7} {self.source}: {self.message}"


class LogModel:
    def __init__(self, limit=1000):
        if type(limit) is not int or limit < 1:
            raise ValueError("Log limit must be a positive integer.")
        self.limit = limit
        self._entries = deque(maxlen=limit)
        self._subscribers = []
        self._seq = 0

    def __len__(self):
        return len(self._entries)

    def subscribe(self, fn):
        if not callable(fn):
            raise TypeError("A log subscriber must be callable.")
        self._subscribers.append(fn)
        def unsubscribe():
            if fn in self._subscribers:
                self._subscribers.remove(fn)
        return unsubscribe

    def log(self, level, message, source="editor"):
        _level(level)
        self._seq += 1
        entry = LogEntry(level, str(message), str(source), seq=self._seq)
        self._entries.append(entry)
        for fn in tuple(self._subscribers):
            fn(entry)
        return entry

    def debug(self, message, source="editor"):
        return self.log("debug", message, source)

    def info(self, message, source="editor"):
        return self.log("info", message, source)

    def warning(self, message, source="editor"):
        return self.log("warning", message, source)

    def error(self, message, source="editor"):
        return self.log("error", message, source)

    def plugin_error(self, plugin, exc):
        return self.error(f"{type(exc).__name__}: {exc}", source=f"plugin:{str(plugin).removeprefix('plugin:')}")

    def entries(self, min_level="debug", source=None):
        minimum = _level(min_level)
        return [e for e in self._entries if _level(e.level) >= minimum and (source is None or e.source == source)]

    @property
    def error_count(self):
        """Number of errors still retained in the bounded log."""
        return sum(e.level == "error" for e in self._entries)

    def clear(self):
        self._entries.clear()
