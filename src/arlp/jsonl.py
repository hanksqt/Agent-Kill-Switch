"""Files with one JSON object per line, for what must still be known after a crash.

Copied from Agent-Border-Router src/abr/jsonl.py, commit 1e014c5. Changed: a switch for fsync, and
without replace, which nothing here needs.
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
    """Adds a line for each. Raises OSError if one of them is not in the file. With fsync they
    are on the disk when it returns, so they survive a power cut too."""
    # The line break comes first, so that a line that broke off cannot spoil the next one.
    data = b"".join(b"\n" + json.dumps(entry).encode() for entry in entries)
    with open(file, "ab", buffering=0, opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        if f.write(data) != len(data):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(file))
        if fsync:
            os.fsync(f.fileno())


def read(file: Path) -> Iterator[Any]:
    """Every line that is whole."""
    try:
        lines = file.read_bytes().splitlines()
    except FileNotFoundError:  # nothing was written yet. Any other error must not look like that
        return
    for line in lines:
        with suppress(ValueError, RecursionError):
            yield json.loads(line)
