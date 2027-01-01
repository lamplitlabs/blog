#!/usr/bin/env python3
"""A file-edit tool for agents that never loses someone else's change.

    v = read(path)                     text plus a version (the SHA-256 of the bytes)
    write(path, new_text, v.version)   saves, merges, or refuses

If the file changed after the read, write() merges the two changes with
`git merge-file`, and raises Conflict (leaving the file alone) when they touch
the same lines. A lock file makes check-and-replace one step for every writer
that uses this module; os.replace() keeps readers from seeing half a file.

Python 3.9+, git 2.44+, macOS or Linux.
"""
import contextlib
import fcntl
import hashlib
import os
import pathlib
import subprocess
import tempfile
from typing import NamedTuple

STORE = pathlib.Path(os.environ.get("SAFE_EDIT_STORE", pathlib.Path.home() / ".cache/safe-edit"))


class Conflict(Exception):
    """Both sides changed the same lines. Read the file again and redo the edit."""


class Version(NamedTuple):
    text: bytes
    version: str


def read(path):
    data = pathlib.Path(path).read_bytes()
    version = hashlib.sha256(data).hexdigest()
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    saved = STORE / version                       # the merge base, if we need one
    if not saved.exists():
        put(saved, data)
    return Version(data, version)


def write(path, new, version):
    path = pathlib.Path(path).resolve()
    with locked(path):
        now = path.read_bytes()
        if hashlib.sha256(now).hexdigest() == version:
            put(path, new)
            return "saved"
        put(path, merge(now, (STORE / version).read_bytes(), new))
        return "merged"


def merge(now, base, new):
    with tempfile.TemporaryDirectory() as d:
        for name, data in (("now", now), ("base", base), ("new", new)):
            pathlib.Path(d, name).write_bytes(data)
        r = subprocess.run(["git", "merge-file", "-p", "--diff-algorithm=histogram",
                            "now", "base", "new"], cwd=d, capture_output=True)
    if r.returncode:                              # number of conflicts, or an error
        raise Conflict((r.stdout or r.stderr).decode("utf-8", "replace"))
    return r.stdout


@contextlib.contextmanager
def locked(path):
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = hashlib.sha256(str(path).encode()).hexdigest() + ".lock"
    with open(STORE / name, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)            # released when the file closes
        yield


def put(path, data):
    path = pathlib.Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".safe-edit-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
