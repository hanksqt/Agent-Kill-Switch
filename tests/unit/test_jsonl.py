"""Files with one JSON object per line."""

import os
import resource
import stat

import pytest

from arlp import jsonl


def test_what_is_written_can_be_read_again_in_the_same_order(tmp_path):
    file = tmp_path / "signals.jsonl"
    jsonl.write(file, [{"jti": "a"}, {"jti": "b\n\u00e9"}])
    jsonl.write(file, [{"jti": "c"}])
    assert list(jsonl.read(file)) == [{"jti": "a"}, {"jti": "b\n\u00e9"}, {"jti": "c"}]


def test_no_file_has_no_lines(tmp_path):
    assert list(jsonl.read(tmp_path / "nothing.jsonl")) == []


def test_a_file_that_cannot_be_read_is_not_an_empty_one(tmp_path):
    folder = tmp_path / "closed"
    folder.mkdir()
    jsonl.write(folder / "signals.jsonl", [{"jti": "a"}])
    folder.chmod(0)
    try:
        with pytest.raises(PermissionError):
            list(jsonl.read(folder / "signals.jsonl"))
    finally:
        folder.chmod(0o700)


def test_a_line_that_broke_off_costs_only_itself(tmp_path):
    """The program died in the middle of a line, and the next one goes on in the same file."""
    file = tmp_path / "signals.jsonl"
    jsonl.write(file, [{"jti": "a"}])
    with file.open("ab") as stream:
        stream.write(b'\n{"jti": "b')
    jsonl.write(file, [{"jti": "c"}])
    assert list(jsonl.read(file)) == [{"jti": "a"}, {"jti": "c"}]


def test_others_cannot_read_the_file(tmp_path):
    old = os.umask(0)
    try:
        jsonl.write(tmp_path / "signals.jsonl", [1])
    finally:
        os.umask(old)
    assert stat.S_IMODE((tmp_path / "signals.jsonl").stat().st_mode) == 0o600


@pytest.mark.parametrize("wanted", [False, True])
def test_the_disk_confirms_only_when_asked(tmp_path, monkeypatch, wanted):
    synced = []
    monkeypatch.setattr(os, "fsync", synced.append)
    jsonl.write(tmp_path / "signals.jsonl", [1], fsync=wanted)
    assert len(synced) == wanted


@pytest.mark.parametrize(
    ("room", "error"), [(0, "File too large"), (10, "No space left on device")]
)
def test_a_line_that_does_not_fit_on_the_disk_is_an_error(tmp_path, room, error):
    """Also when the disk still takes a part of it, which is no error to the system."""
    file = tmp_path / "signals.jsonl"
    before = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (room, before[1]))
    try:
        with pytest.raises(OSError, match=error):
            jsonl.write(file, [{"jti": "a long one"}])
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, before)
    assert file.stat().st_size == room
