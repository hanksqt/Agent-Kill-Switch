"""The event log of Section 4.13.

Copied from Agent-Border-Router tests/unit/test_events.py, commit 1e014c5. Changed: the names of
the fields.
"""

import errno
import io
import json
import time

from arlp.events import EventLog


def test_every_event_is_one_json_object_per_line_with_time_node_and_name():
    stream = io.StringIO()
    log = EventLog("gw1.corp.example", stream, clock=lambda: 1_800_000_000.123456)
    log.write("session_up", neighbor="gw2.corp.example", ms=12)
    log.write("session_down", neighbor="gw2.corp.example", why="line\nbreak \u00e9")
    first, second = stream.getvalue().splitlines()
    assert json.loads(first) == {
        "t": 1_800_000_000.1235,
        "node": "gw1.corp.example",
        "event": "session_up",
        "neighbor": "gw2.corp.example",
        "ms": 12,
    }
    assert json.loads(second)["why"] == "line\nbreak \u00e9"


def test_no_field_replaces_the_time_or_the_node():
    stream = io.StringIO()
    EventLog("gw1.corp.example", stream, clock=lambda: 7).write("open", t=0, node="gw2")
    assert json.loads(stream.getvalue()) == {"t": 7, "node": "gw1.corp.example", "event": "open"}


def test_the_time_is_the_time_of_day():
    stream = io.StringIO()
    before = time.time()
    EventLog("gw1.corp.example", stream).write("open")
    assert before - 0.001 <= json.loads(stream.getvalue())["t"] <= time.time() + 0.001


def test_an_event_is_in_the_file_as_soon_as_it_is_written(tmp_path):
    with (tmp_path / "events.jsonl").open("w") as stream:
        EventLog("gw1.corp.example", stream).write("open")
        assert json.loads((tmp_path / "events.jsonl").read_text())["event"] == "open"


def test_a_full_disk_does_not_stop_anything(caplog):
    """Python keeps the line, so it is often written with a later one. We don't call it lost."""

    class Disk(io.BytesIO):
        full = True

        def write(self, octets):
            if self.full:
                raise OSError(errno.ENOSPC, "No space left on device")
            return super().write(octets)

    disk = Disk()
    log = EventLog("gw1.corp.example", io.TextIOWrapper(io.BufferedWriter(disk)))
    log.write("session_up")
    assert caplog.messages == [
        "could not write the event session_up: [Errno 28] No space left on device"
    ]
    disk.full = False
    log.write("session_down")
    lines = disk.getvalue().splitlines()
    assert [json.loads(line)["event"] for line in lines] == ["session_up", "session_down"]


def test_values_that_json_does_not_know_are_written_as_text():
    stream = io.StringIO()
    EventLog("gw1.corp.example", stream).write("session_down", why=OSError("no route"))
    assert json.loads(stream.getvalue())["why"] == "no route"
