#!/usr/bin/env python3
"""One stale edit, four ways to write it: python3 demo.py"""
import os
import pathlib
import tempfile

tmp = pathlib.Path(tempfile.mkdtemp())
os.environ["SAFE_EDIT_STORE"] = str(tmp / "store")
import safe_edit  # noqa: E402

READ = b"retries = 3\ntimeout = 30\ndebug = False\n"
NOW = b"region = 'eu'\n" + READ                   # someone added a line on top
WANT = READ.replace(b"timeout = 30", b"timeout = 60")
f = tmp / "settings.py"


def show(title, data):
    print(f"$ {title}")
    print("".join(f"    {line}\n" for line in data.decode().splitlines()))


print("The agent reads the file, then plans: timeout = 60")
show("cat settings.py      # by the time it writes", NOW)

show("write the whole file", WANT)

lines = NOW.splitlines(True)
lines[1] = b"timeout = 60\n"
show("replace line 2", b"".join(lines))

show("replace 'timeout = 30', found once", NOW.replace(b"timeout = 30", b"timeout = 60"))

f.write_bytes(READ)
seen = safe_edit.read(f)
f.write_bytes(NOW)
try:
    result = safe_edit.write(f, WANT, seen.version)
except safe_edit.Conflict:
    result = "refused, file unchanged"
show(f"safe_edit.write -> {result}", f.read_bytes())
