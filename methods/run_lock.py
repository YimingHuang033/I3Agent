"""Serialize writers to one attempt; retain terminal smoke evidence."""

import json
import os
import time
from contextlib import contextmanager


@contextmanager
def attempt_lock(attempt_dir):
    with (attempt_dir / ".run.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0, 2)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            while True:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (13, 11, 36):
                        raise
                    time.sleep(1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def terminal_smoke_exit(attempt_dir):
    path = attempt_dir / "status.json"
    if not path.exists():
        return None
    status = json.loads(path.read_text(encoding="utf-8"))
    worker = status.get("stages", {}).get("worker", {})
    if worker.get("status") in {"failed", "interrupted"}:
        return int(worker.get("exit_code") or 1)
    if worker.get("status") == "completed":
        checks = attempt_dir / "checks.json"
        if not checks.exists() or json.loads(checks.read_text(encoding="utf-8")).get("status") != "passed":
            raise RuntimeError("Existing smoke has no passing checks; verify it or use a new attempt-id")
        return 0
    return None
