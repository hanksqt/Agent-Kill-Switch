"""The two clocks of a node (Section 2.9)."""

import time

import pytest

from arlp.clock import Clock


class Set(Clock):
    """A clock that a test can set."""

    wall_ms = 1_800_000_000_000
    steady_ms = 5_000

    def wall(self):
        return self.wall_ms

    def steady(self):
        return self.steady_ms


def test_both_clocks_count_milliseconds():
    clock = Clock()
    assert abs(clock.wall() - time.time() * 1000) < 1000
    assert abs(clock.steady() - time.clock_gettime(time.CLOCK_BOOTTIME) * 1000) < 1000
    assert isinstance(clock.wall(), int) and isinstance(clock.steady(), int)


def test_the_steady_clock_goes_on_while_the_laptop_sleeps(monkeypatch):
    asked = []
    monkeypatch.setattr(time, "clock_gettime_ns", lambda which: asked.append(which) or 7_999_999)
    assert Clock().steady() == 7
    assert set(asked) == {time.CLOCK_BOOTTIME}


@pytest.mark.parametrize(
    ("moved", "seen"),
    [(0, 0), (400, 0), (-400, 0), (500, 0), (501, 501), (600, 600), (-600, -600), (-9000, -9000)],
)
def test_a_jump_is_seen_when_it_is_larger_than_the_margin(moved, seen):
    clock = Set()
    clock.steady_ms += 60_000
    clock.wall_ms += 60_000 + moved
    assert clock.jumped(500) == seen


def test_small_steps_add_up_because_the_start_is_what_counts():
    clock = Set()
    clock.wall_ms += 300
    assert clock.jumped(500) == 0
    clock.wall_ms += 300
    assert clock.jumped(500) == 600
    clock.wall_ms -= 300
    assert clock.jumped(500) == 0


def test_a_clock_that_nobody_sets_does_not_jump():
    clock = Clock()
    assert clock.jumped(500) == 0
