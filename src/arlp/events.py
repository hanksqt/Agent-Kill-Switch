"""The event log: one JSON object per line (Section 4.13).

Copied from Agent-Border-Router src/abr/events.py, commit 1e014c5. Changed: domain is node now and
ev is event.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import TextIO

_log = logging.getLogger(__name__)


class EventLog:
    def __init__(self, node: str, stream: TextIO, clock: Callable[[], float] = time.time) -> None:
        self._node = node
        self._stream = stream
        self._clock = clock

    def write(self, event: str, **fields: object) -> None:
        own = {"t": round(self._clock(), 4), "node": self._node, "event": event}
        line = {**own, **fields, **own}  # no field can take the place of these three
        try:
            self._stream.write(json.dumps(line, default=str) + "\n")
            self._stream.flush()
        except OSError as error:  # a full disk must not end sessions or calls
            _log.warning("could not write the event %s: %s", event, error)
