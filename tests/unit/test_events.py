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
    class Full(io.StringIO):
        def flush(self):
            raise OSError(errno.ENOSPC, "No space left on device")

    EventLog("gw1.corp.example", Full()).write("session_up")
    assert "the event session_up is lost: [Errno 28] No space left on device" in caplog.text


def test_values_that_json_does_not_know_are_written_as_text():
    stream = io.StringIO()
    EventLog("gw1.corp.example", stream).write("session_down", why=OSError("no route"))
    assert json.loads(stream.getvalue())["why"] == "no route"
