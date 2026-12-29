"""The commands an operator types (Section 4.12). Every phase adds its own."""

import base64
import os
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from arlp.cli import app
from arlp.crypto.keys import load_private, public_hex


@pytest.fixture
def arlp():
    def run(*argv, stdin=None):
        return CliRunner().invoke(app, [str(word) for word in argv], input=stdin)

    return run


def test_key_new_writes_the_private_key_and_prints_the_public_one(arlp, tmp_path):
    done = arlp("key", "new", tmp_path / "signing.key")
    key = load_private(tmp_path / "signing.key")
    assert (done.exit_code, done.stdout) == (0, public_hex(key) + "\n")
    assert base64.b64encode(key.private_bytes_raw()).decode() not in done.output


def test_key_new_never_overwrites_a_key(arlp, tmp_path):
    arlp("key", "new", tmp_path / "signing.key")
    before = (tmp_path / "signing.key").read_bytes()
    done = arlp("key", "new", tmp_path / "signing.key")
    assert done.exit_code == 1
    assert done.stderr.startswith("error: ") and "File exists" in done.stderr
    assert len(done.output.splitlines()) == 1
    assert (tmp_path / "signing.key").read_bytes() == before


def test_what_an_operator_gets_wrong_is_one_line_and_no_traceback(arlp, tmp_path):
    done = arlp("key", "new", tmp_path / "nowhere" / "signing.key")
    assert done.exit_code == 1
    assert done.output.startswith("error: ") and len(done.output.splitlines()) == 1


def test_without_a_command_there_is_help(arlp):
    assert "Usage: " in arlp("--help").stdout
    assert "Usage: " in arlp().output


def test_the_same_command_as_a_module():
    done = subprocess.run(
        [sys.executable, "-m", "arlp", "--help"],
        capture_output=True,
        text=True,
        env={**os.environ, "TERM": "dumb"},  # typer colors its help in GitHub Actions
    )
    assert done.returncode == 0
    assert "Usage: arlp " in done.stdout
