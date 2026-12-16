"""
Run slow work beside a moving effect. A thread would share Python's lock and stall the animation for
hundreds of milliseconds, so the work runs in a forked process and hands its result back through memory.
"""
from __future__ import annotations

import os
import pickle
import tempfile


def run(work, frame):
    """work() in a child process, calling frame() until it is done. None if it failed. The result must pickle."""
    if not hasattr(os, "fork"):
        return work()
    fd, path = tempfile.mkstemp(prefix="framelink-", dir="/dev/shm" if os.path.isdir("/dev/shm") else None)
    pid = os.fork()
    if pid == 0:                      # child: no screen access here, and no cleanup of the parent's on the way out
        status = 1
        try:
            with os.fdopen(fd, "wb") as f:
                pickle.dump(work(), f, protocol=5)
            status = 0
        finally:
            os._exit(status)
    os.close(fd)
    try:
        while not (done := os.waitpid(pid, os.WNOHANG))[0]:
            frame()
        if done[1]:
            return None
        data = bytearray(os.path.getsize(path))       # two whole pictures: read them between frames, too
        with open(path, "rb") as f:
            view = memoryview(data)
            for start in range(0, len(data), 1 << 20):
                f.readinto(view[start:start + (1 << 20)])
                frame()
        return pickle.loads(data)
    finally:
        os.unlink(path)
