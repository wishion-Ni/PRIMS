"""Single designated writer: process exclusion on ``store.lock`` (SC §3, T-02).

One process (and one open handle) holds the store at a time. There is no
distributed lock, network listener, lease or failover: the lock protects a
local directory on one host only, and a second opener — another process or
another handle in the same process — is refused with ``STORE_LOCKED``.
Readers take the same lock: read-only mode is an application-level refusal
of writes while holding it, never a lock-free fallback.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path

from prims.core.errors import PrimsError

LOCK_NAME = "store.lock"

if os.name == "nt":  # pragma: no cover - platform branch
    import msvcrt

    def _try_lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

    _BUSY = {errno.EACCES, errno.EDEADLK, errno.EAGAIN}
else:  # pragma: no cover - platform branch
    import fcntl

    def _try_lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)

    _BUSY = {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK}


class WriterLock:
    def __init__(self, store_dir: Path) -> None:
        self.path = Path(store_dir) / LOCK_NAME
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def acquire(self) -> "WriterLock":
        if self._fd is not None:
            raise PrimsError("STORE_LOCKED", "the store is already held by this handle")
        try:
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        except PermissionError:
            raise PrimsError("STORE_NOT_WRITABLE", "the store lock file cannot be opened", stage="lock") from None
        except FileNotFoundError:
            raise PrimsError("STORE_NOT_FOUND", "the store directory is not available") from None
        try:
            _try_lock(fd)
        except OSError as exc:
            os.close(fd)
            if exc.errno in _BUSY or isinstance(exc, PermissionError):
                raise PrimsError("STORE_LOCKED", "another process holds the store") from None
            raise PrimsError("STORE_NOT_WRITABLE", "the store lock could not be taken", stage="lock") from None
        self._fd = fd
        return self

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _unlock(fd)
        except OSError:
            pass
        finally:
            os.close(fd)

    def __enter__(self) -> "WriterLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()
