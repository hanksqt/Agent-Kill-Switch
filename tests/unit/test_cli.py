"""The commands an operator types (Section 4.12). Every phase adds its own.

How a command is called and the tests of `arlp key new` are from Agent-Border-Router
tests/unit/test_cli.py, commit 1e014c5, with other messages.
"""

import base64
import os
import resource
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


def test_a_public_key_that_does_not_fit_on_the_disk_is_an_error(tmp_path):
    with (tmp_path / "public").open("w") as public:
        done = subprocess.run(
            [sys.executable, "-m", "arlp", "key", "new", tmp_path / "signing.key"],
            stdout=public,
            stderr=subprocess.PIPE,
            text=True,
            # room for the 45 octets of the private key, but not for the 65 of the public one
            preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (50, 50)),
        )
    assert done.returncode != 0
    # Python itself adds two lines, because it tries once more at the exit
    assert done.stderr.startswith("error: [Errno 27] File too large\n")
    assert "Traceback" not in done.stderr
    assert not (tmp_path / "signing.key").exists()  # nobody knows its public key, so try again


def test_without_an_output_there_is_no_new_key(tmp_path):
    """Python writes nothing then, and does not complain either."""
    file = tmp_path / "signing.key"
    done = subprocess.run(
        ["sh", "-c", 'exec "$@" >&-', "sh", sys.executable, "-m", "arlp", "key", "new", file],
        stderr=subprocess.PIPE,
        text=True,
    )
    assert done.returncode == 1
    assert done.stderr.startswith("error: ") and len(done.stderr.splitlines()) == 1
    assert not file.exists()


def test_an_error_of_ours_shows_no_variables(tmp_path):
    """typer could print a box with the variables of every function, and one of them is a key."""
    code = "from arlp import cli; cli.keys.public_hex = lambda key: 1 / 0; cli.app()"
    done = subprocess.run(
        [sys.executable, "-c", code, "key", "new", tmp_path / "signing.key"],
        capture_output=True,
        text=True,
    )
    assert done.stderr.startswith("Traceback (most recent call last):\n")
    assert done.stderr.endswith("ZeroDivisionError: division by zero\n")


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
