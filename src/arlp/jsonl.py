"""Files with one JSON object per line, for what must still be known after a crash.

Copied from Agent-Border-Router src/abr/jsonl.py, commit 1e014c5. Changed: a switch for fsync, a
line break on both sides, and without replace, which nothing here needs.
"""

from __future__ import annotations

import errno
import json
import os
from collections.abc import Iterable, Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any


def write(file: Path, entries: Iterable[object], *, fsync: bool = False) -> None:
    """Adds a line for each, or raises OSError and leaves the file as it was. With fsync they are
    on the disk when it returns, so they survive a power cut too."""
    # With a line break on both sides, no write that broke off can spoil the line before it or
    # after it. read() skips the empty lines.
    data = b"".join(b"\n" + json.dumps(entry).encode() + b"\n" for entry in entries)
    with open(file, "ab", buffering=0, opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        before = f.tell()
        try:
            if f.write(data) != len(data):
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(file))
            if fsync:
                os.fsync(f.fileno())
                sync_folder(file.parent)
        except OSError:
            f.truncate(before)  # or read() could find a line that nobody counts on
            raise


def sync_folder(folder: Path) -> None:
    """The name of a new file is in its folder, and that reaches the disk on its own."""
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read(file: Path) -> Iterator[Any]:
    """Every line that is whole."""
    try:
        lines = file.read_bytes().splitlines()
    except FileNotFoundError:  # nothing was written yet. Any other error must not look like that
        return
    for line in lines:
        with suppress(ValueError, RecursionError):
            yield json.loads(line)
