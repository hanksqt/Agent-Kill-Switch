"""The output format and the exit codes that every phase check relies on (Section 6, rule 3).

Copied from Agent-Border-Router tests/unit/test_checks_report.py, commit 1e014c5. Changed: `all`
starts processes, and the comparison with the spec and the real command are new.
"""

import importlib
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from arlp import LabNotReady
from arlp.checks import __main__ as command
from arlp.checks.report import run_checks


def run(checks, capsys):
    code = run_checks("p0", checks)
    return code, capsys.readouterr().out.splitlines()


def test_all_passing_prints_each_item_then_the_count_and_exits_0(capsys):
    code, out = run([("a.b", lambda: (True, "fine")), ("c", lambda: (True, "ok"))], capsys)
    assert out == ["PASS a.b: fine", "PASS c: ok", "check-p0: PASS (2/2)"]
    assert code == 0


def test_one_failure_fails_the_phase_and_exits_1(capsys):
    code, out = run([("a", lambda: (True, "x")), ("b", lambda: (False, "y"))], capsys)
    assert out == ["PASS a: x", "FAIL b: y", "check-p0: FAIL (1/2)"]
    assert code == 1


def test_info_lines_are_printed_but_never_counted(capsys):
    code, out = run([("a", lambda: (None, "note")), ("b", lambda: (True, "y"))], capsys)
    assert out == ["INFO a: note", "PASS b: y", "check-p0: PASS (1/1)"]
    assert code == 0


@pytest.mark.parametrize(
    ("error", "line"),
    [
        (ValueError("bad output"), "FAIL a: ValueError: bad output"),
        (SystemExit(0), "FAIL a: SystemExit: 0"),  # a command line that was called in here
    ],
)
def test_a_crashing_check_is_a_failure_and_the_rest_still_run(capsys, error, line):
    def crash():
        raise error

    code, out = run([("a", crash), ("b", lambda: (True, "y"))], capsys)
    assert out == [line, "PASS b: y", "check-p0: FAIL (1/2)"]
    assert code == 1


def test_lab_not_running_stops_and_exits_2(capsys):
    def missing():
        raise LabNotReady("clab-arlp-gw1 is not running")

    code, out = run([("a", missing), ("b", lambda: (True, "never reached"))], capsys)
    assert out == ["FAIL a: lab not ready: clab-arlp-gw1 is not running", "check-p0: FAIL (0/1)"]
    assert code == 2


def test_no_checks_is_not_a_pass(capsys):
    code, out = run([], capsys)
    assert out == ["check-p0: FAIL (0/0)"]
    assert code == 1


@pytest.mark.parametrize("detail", ["two\nlines", "tail\n"])
def test_a_check_always_prints_exactly_one_line(detail, capsys):
    _, out = run([("a", lambda: (True, detail))], capsys)
    assert len(out) == 2


@pytest.mark.parametrize(
    ("codes", "code", "line"),
    [
        ([0, 0, 0], 0, "check-all: PASS (p0 to p2)"),
        ([0, 1, -9], 1, "check-all: FAIL (p1 p2)"),  # -9: it was killed
        ([0, 0, 2], 2, "check-all: FAIL (p2)"),  # the lab is not running
        ([2, 1, 0], 1, "check-all: FAIL (p0 p1)"),
    ],
)
def test_all_gives_every_phase_a_process_of_its_own(monkeypatch, capsys, codes, code, line):
    """So a lab that one phase has started is gone before the next one looks."""
    started, left = [], list(codes)

    def run(argv, **_):
        started.append(argv)
        return subprocess.CompletedProcess(argv, left.pop(0))

    monkeypatch.setattr(command, "phases", lambda: ["p0", "p1", "p2"])
    monkeypatch.setattr(subprocess, "run", run)
    assert command.main(["all"]) == code
    assert started == [[sys.executable, "-m", "arlp.checks", phase] for phase in ("p0", "p1", "p2")]
    assert capsys.readouterr().out.splitlines()[-1] == line


@pytest.mark.parametrize("argv", [[], ["p99"], ["p0", "p1"], ["../p0"]])
def test_an_unknown_phase_is_a_wrong_command(argv, capsys):
    assert command.main(argv) == 64
    assert "usage: python -m arlp.checks" in capsys.readouterr().err


def test_one_phase_runs_its_own_checks(monkeypatch, capsys):
    broken = SimpleNamespace(CHECKS=[("a", lambda: (False, "no"))])
    monkeypatch.setitem(sys.modules, "arlp.checks.p0", broken)
    assert command.main(["p0"]) == 1
    assert capsys.readouterr().out.splitlines() == ["FAIL a: no", "check-p0: FAIL (0/1)"]


def test_the_exit_code_reaches_the_shell():
    done = subprocess.run([sys.executable, "-m", "arlp.checks", "p99"], capture_output=True)
    assert done.returncode == 64


SPEC = (Path(__file__).parents[3] / "PROJECT_SPEC.md").read_text()


@pytest.mark.parametrize("phase", command.phases())
def test_a_phase_has_exactly_the_lines_that_the_spec_shows(phase):
    text = SPEC.partition(f"\n### Phase {phase[1:]}: ")[2]
    shown = text.partition(f"`make check-{phase}`\n")[2].split("```")[1]
    checks = importlib.import_module(f"arlp.checks.{phase}").CHECKS
    assert [name for name, _ in checks] == re.findall(r"^ *(?:PASS|INFO) (\S+):", shown, re.M)
