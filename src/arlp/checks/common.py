"""What more than one phase check needs: running commands, running tests, asking CI.

Copied from Agent-Border-Router src/abr/checks/common.py, commit 1e014c5. Changed: the package
name, the dissector file and its malformed field, tests are named by their path below tests/, only
the CI run of our own commit counts, and settings of the shell or a login that is missing are no
surprise any more.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path
from typing import Any

from arlp import ROOT

LIMIT = 900  # seconds, for one run of pytest, TShark, uv or the linters


def sh(*argv: str, failed: str = "", why: list[str] | None = None) -> str:
    """Output of a command, or `failed` when it is missing, ends with an error or takes a minute.
    The reason for that is added to `why`."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60, cwd=ROOT)
    except (OSError, subprocess.TimeoutExpired) as error:
        reason = str(error)
    else:
        if done.returncode == 0:
            return done.stdout.strip()
        reason = done.stderr.strip() or f"exit code {done.returncode}"
    if why is not None:
        why.append(reason)
    return failed


COLORS = ("FORCE_COLOR", "PYTHON_COLORS", "CLICOLOR_FORCE", "GH_FORCE_TTY")


def clean_environment() -> None:
    """Forgets what git sets for its hooks and for `git rebase --exec`, and orders to print in
    color. With GIT_DIR and its friends, every git that we start would work on the repository
    where this one began, whatever folder we name. And a color in an output is no JSON."""
    for name in (*sh("git", "rev-parse", "--local-env-vars").split(), *COLORS):
        os.environ.pop(name, None)


def find(pattern: str, text: str) -> str:
    match = re.search(pattern, text, re.M)
    return match.group(1) if match else ""


_PASSED = r"^(\d+) passed(?:, \d+ deselected)? in "


def pytest(*selection: str, says: str = _PASSED) -> str:
    """The output of the selected tests. Raises if one failed, was skipped or none ran."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *selection],
        capture_output=True,
        text=True,
        timeout=LIMIT,
        cwd=ROOT,
        env={**os.environ, "PYTEST_ADDOPTS": "", "PY_COLORS": "0"},
    )
    if done.returncode != 0 or not find(says, done.stdout):
        said = (done.stdout.strip() or done.stderr.strip()).splitlines()
        last = said[-1] if said else f"exit code {done.returncode} and no output"
        why = find(r"^E +(.+)", done.stdout) or last
        raise AssertionError(f"pytest {' '.join(selection)}: {why}")
    return done.stdout


def passed(*selection: str) -> int:
    """How many of the selected tests passed."""
    return int(find(_PASSED, pytest(*selection)))


@cache
def names(file: str) -> list[str]:
    """The names of all tests in tests/<file>.py, one per case. Raises if one of them fails."""
    marker = file.partition("/")[0]
    output = pytest("-rA", "-m", marker, f"tests/{file}.py")
    return re.findall(r"^PASSED \S+?::(\w+)", output, re.M)


type Verdict = Callable[[], tuple[bool, str]]


def missing(file: str, tests: str) -> set[str]:
    """Which of these tests tests/<file>.py does not have. Raises if any test there fails."""
    return {f"test_{test}" for test in tests.split()} - set(names(file))


def tested(detail: str, files: Mapping[str, str]) -> Verdict:
    """A check that these tests prove. The keys are files like unit/core/test_log."""

    def check() -> tuple[bool, str]:
        gone = {test for file, tests in files.items() for test in missing(file, tests)}
        return not gone, ", ".join([detail, *(f"there is no {test}" for test in sorted(gone))])

    return check


def local_tests(*files: str) -> Callable[..., Verdict]:
    """Makes checks out of files in tests/local.

    Every test there runs once, in a process of its own, eight at a time, because they mostly wait.
    """

    def run(node: str) -> str | Exception:
        try:
            return pytest("-rP", "-m", "local", node)
        except (AssertionError, subprocess.TimeoutExpired) as error:
            return error

    @cache
    def results() -> dict[str, str | Exception]:
        """What each test printed, or how it failed."""
        paths = [f"tests/local/{file}.py" for file in files]
        node = r"^(\S+?::.+)$"
        nodes = re.findall(node, pytest("--collect-only", "-m", "local", *paths, says=node), re.M)
        with ThreadPoolExecutor(8) as pool:
            return dict(zip(nodes, pool.map(run, nodes), strict=True))

    def shown(
        file: str, test: str, detail: str, runs: int = 1, also: Sequence[str] = ()
    ) -> Verdict:
        """A check that one test proves. It needs all tests of its file and of these others."""

        def check() -> tuple[bool, str]:
            output = []
            for node, result in results().items():
                if Path(node.partition("::")[0]).stem in (file, *also):
                    if isinstance(result, Exception):
                        raise result
                    if re.search(rf"/{file}\.py::{test}\b", node):
                        output.append(result)
            seconds = find(r" after ([\d.]+) s", "\n".join(output))
            return len(output) == runs, detail.format(seconds)

        return check

    return shown


PROBLEMS = "arlp.malformed || _ws.malformed || _ws.lua.error"  # a TShark filter


def tshark(capture: Path, *argv: str) -> str:
    """What TShark prints for a capture, with our dissector and without the user's settings.

    It works on copies in a temporary folder: AppArmor on Ubuntu 26.04 keeps it out of others.
    """
    with tempfile.TemporaryDirectory() as folder:
        script = shutil.copy(ROOT / "wireshark/arlp.lua", folder)
        packets = shutil.copy(capture, folder)
        done = subprocess.run(
            ["tshark", "-X", f"lua_script:{script}", "-r", packets, *argv],
            capture_output=True,
            text=True,
            timeout=LIMIT,
            env={**os.environ, "HOME": folder, "WIRESHARK_CONFIG_DIR": folder},
        )
    if done.returncode != 0 or "lua" in done.stderr.lower():  # a broken script is no error to it
        raise AssertionError(f"tshark: {done.stderr.strip()[:500]}")
    return done.stdout


def ci_run(limit: float = 1500) -> dict[str, Any]:
    """The finished CI run of the commit that main has on GitHub, with its jobs."""
    head = sh("git", "ls-remote", "origin", "refs/heads/main")[:40]
    if not head:
        raise ConnectionError("GitHub does not say which commit main has")
    if not sh("gh", "auth", "status"):
        raise ConnectionError("gh has no login, run gh auth login")
    find = ("--branch", "main", "--commit", head, "--workflow", "ci", "--limit", "1")
    why: list[str] = []  # GitHub has bad moments, but not ten of them in a row
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        command = "gh run list"
        said = sh("gh", "run", "list", *find, "--json", "databaseId,status", why=why)
        runs = json.loads(said or "[]")
        if runs and runs[0]["status"] == "completed":
            command, number = "gh run view", str(runs[0]["databaseId"])
            said = sh("gh", "run", "view", number, "--json", "conclusion,headSha,jobs", why=why)
            if said:
                run: dict[str, Any] = json.loads(said)
                return run
        if said:
            why.clear()
        if len(why) == 10:
            raise ConnectionError(f"{command}: {why[-1]}")
        time.sleep(10)
    raise TimeoutError(f"no finished CI run for {head[:7]} on main after {limit:.0f} s")
