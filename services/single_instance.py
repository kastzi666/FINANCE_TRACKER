"""Tk-free OS-level single-instance lock for Finance Tracker.

Uses an advisory/mandatory non-blocking file lock on `app.lock` inside the data directory
(`msvcrt.locking` on Windows, `fcntl.flock` on POSIX). Because the OS releases file locks
automatically when the process exits or crashes, no stale-lock cleanup is needed.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Mapping, Optional

log = logging.getLogger("financetracker.single_instance")

ALLOW_MULTI_ENV = "FT_ALLOW_MULTI"


def should_enforce_single_instance(env: Optional[Mapping[str, str]] = None) -> bool:
    """Return False when `FT_ALLOW_MULTI=1` is set (developer/testing override)."""
    source = os.environ if env is None else env
    return source.get(ALLOW_MULTI_ENV) != "1"


class SingleInstanceLock:
    """Process-lifetime exclusive lock backed by a file descriptor."""

    def __init__(self, lock_path: Path | str):
        self.lock_path = Path(lock_path)
        self._fh = None
        self._acquired = False

    @property
    def acquired(self) -> bool:
        """Whether this instance currently holds the OS lock."""
        return self._acquired

    def acquire(self) -> bool:
        """Attempt to acquire the lock without blocking; return True on success, False if busy."""
        if self._acquired:
            return True
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        # Open in r+b / a+b mode so we never truncate an existing lock file owned by another process.
        fh = open(self.lock_path, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0, os.SEEK_END)
                if fh.tell() == 0:
                    fh.write(b"0")
                    fh.flush()
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        self._acquired = True
        return True

    def release(self) -> None:
        """Release the OS lock and close the underlying file handle (idempotent)."""
        fh = self._fh
        self._fh = None
        was_acquired = self._acquired
        self._acquired = False
        if fh is None:
            return
        try:
            if was_acquired:
                if sys.platform == "win32":
                    import msvcrt

                    try:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
                else:
                    import fcntl

                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass
        finally:
            try:
                fh.close()
            except OSError:
                pass

    def __enter__(self) -> SingleInstanceLock:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()
