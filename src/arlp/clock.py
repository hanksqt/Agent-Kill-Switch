"""The two clocks of a node, both in milliseconds (Section 2.9)."""

from __future__ import annotations

import time


class Clock:
    def __init__(self) -> None:
        self._start = self.wall() - self.steady()

    def wall(self) -> int:
        """The time of day since 1970, as all other nodes have it too."""
        return time.time_ns() // 1_000_000

    def steady(self) -> int:
        """The time since this computer started. Nobody can set it, and unlike CLOCK_MONOTONIC it
        goes on while a laptop sleeps, so a lease does not survive a nap."""
        return time.clock_gettime_ns(time.CLOCK_BOOTTIME) // 1_000_000

    def jumped(self, margin: int) -> int:
        """How far the time of day was set since this object was made. 0 up to the margin."""
        moved = self.wall() - self.steady() - self._start
        return moved if abs(moved) > margin else 0
