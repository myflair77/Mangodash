"""Debounced local file watcher using watchdog."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer


class _DebouncedHandler(FileSystemEventHandler):
    def __init__(self, on_change: Callable[[], None], debounce_sec: float = 1.2) -> None:
        self.on_change = on_change
        self.debounce_sec = debounce_sec
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()

    def on_any_event(self, event: FileSystemEvent) -> None:
        src = str(getattr(event, "src_path", "") or "")
        if ".work-dashboard" in src or src.endswith((".db", ".db-journal", ".tmp", ".swp")):
            return
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.debounce_sec, self._fire)
            self._timer.daemon = True
            self._timer.start()

    def _fire(self) -> None:
        try:
            self.on_change()
        except Exception:
            pass


class WorkspaceWatcher:
    def __init__(self, on_change: Callable[[], None]) -> None:
        self.on_change = on_change
        self._observer: Observer | None = None

    def start(self, paths: list[str]) -> None:
        self.stop()
        valid_dirs: set[str] = set()
        for raw in paths:
            if not raw:
                continue
            p = Path(raw)
            if p.is_file():
                p = p.parent
            if p.exists() and p.is_dir():
                valid_dirs.add(str(p.resolve()))

        if not valid_dirs:
            return

        observer = Observer()
        handler = _DebouncedHandler(self.on_change)
        for d in valid_dirs:
            try:
                observer.schedule(handler, d, recursive=True)
            except Exception:
                pass
        observer.daemon = True
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        if self._observer:
            try:
                self._observer.stop()
                self._observer.join(timeout=2)
            except Exception:
                pass
            self._observer = None
