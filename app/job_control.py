"""Cancellation for the single active Studio job and its FFmpeg children."""
import subprocess
import threading
from contextlib import contextmanager

stopped = threading.Event()
_guard = threading.Lock()
_children = set()


class Cancelled(Exception):
    pass


def check():
    if stopped.is_set():
        raise Cancelled("Cancelled")


def cancel():
    with _guard:
        stopped.set()
        for child in _children:
            if child.poll() is None:
                child.kill()


@contextmanager
def process(*args, **kwargs):
    with _guard:
        check()
        kwargs.setdefault("creationflags", getattr(subprocess, "CREATE_NO_WINDOW", 0))
        child = subprocess.Popen(*args, **kwargs)
        _children.add(child)
    try:
        with child:
            yield child
    finally:
        with _guard:
            _children.discard(child)
    check()
