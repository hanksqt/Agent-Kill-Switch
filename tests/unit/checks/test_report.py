"""The output format and the exit codes that every phase check relies on (Section 6, rule 3).

Copied from Agent-Border-Router tests/unit/test_checks_report.py, commit 1e014c5. Changed: `all`
starts processes, and the comparison with the spec and the real command are new.
"""

import importlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from arlp import ROOT, LabNotReady
from arlp.checks import __main__ as command
from arlp.checks import report
from arlp.checks.report import run_checks, spec_lines


def run(checks, capsys, spec=None):
    code = run_checks("p0", checks, spec)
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
    ("verdict", "detail", "shown", "same"),
    [
        (True, "12 CPUs (need >= 4)", "PASS a: <8> CPUs (need >= 4)", True),
        (True, "3 of 3, 0.4 s", "PASS a: <2> of <2>, <1.5> s", True),
        (None, "26.1, npm none", "INFO a: <26.15.1>, npm <11>", True),
        (True, "12 CPUs", "PASS a: <8> CPUs (need >= 4)", False),
        (True, "0.83.0, user in clab_admins", "PASS a: <29.10.2>, native engine", False),
        (True, "12 CPUs and more", "PASS a: <8> CPUs", False),
        (True, "/3 CPUs", "PASS a: <8>/3 CPUs", False),  # a value has to be there
        (True, "12 CPUsXneed", "PASS a: <8> CPUs.need", False),  # the spec has no patterns
        (True, "26.1", "INFO a: <26.15.1>", False),
        (None, "26.1", "PASS a: <26.15.1>", False),
        (True, "new", None, False),
    ],
)
def test_a_line_that_says_something_else_than_the_spec_fails(capsys, verdict, detail, shown, same):
    """Section 6, rule 4: values in angle brackets vary, all other text has to match."""
    code, out = run(
        [("a", lambda: (verdict, detail)), ("b", lambda: (True, "y"))],
        capsys,
        {
            "b": "PASS b: y",
            **({"a": shown} if shown else {}),
        },
    )
    if same:
        assert out[0] == f"{shown[:4]} a: {detail.strip()}"
        assert code == 0
    else:
        assert out[0] == f"FAIL a: {detail.strip()} (the spec shows: {shown or 'nothing'})"
        assert (out[1:], code) == (["PASS b: y", "check-p0: FAIL (1/2)"], 1)


def test_a_failure_keeps_its_own_words(capsys):
    _, out = run([("a", lambda: (False, "why"))], capsys, {"a": "PASS a: fine"})
    assert out[0] == "FAIL a: why"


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
    monkeypatch.setattr(
        command, "clean_environment", lambda: None
    )  # it asks git, and run() is not git
    monkeypatch.setattr(subprocess, "run", run)
    assert command.main(["all"]) == code
    assert started == [[sys.executable, "-m", "arlp.checks", phase] for phase in ("p0", "p1", "p2")]
    assert capsys.readouterr().out.splitlines()[-1] == line


def test_phase_10_comes_after_phase_2(tmp_path, monkeypatch):
    for name in ("p10", "p2", "p0", "report", "common"):
        (tmp_path / f"{name}.py").touch()
    monkeypatch.setattr(command, "__file__", str(tmp_path / "__main__.py"))
    assert command.phases() == ["p0", "p2", "p10"]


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


def test_one_phase_is_compared_with_its_lines_in_the_spec(monkeypatch, capsys):
    other = SimpleNamespace(CHECKS=[("port", lambda: (True, "61180 is free"))])
    monkeypatch.setitem(sys.modules, "arlp.checks.p0", other)
    assert command.main(["p0"]) == 1
    assert "(the spec shows: PASS port: 61180 is outside" in capsys.readouterr().out


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "\n### Phase 0, Preflight\n`make check-p0`\n```\nPASS a: x\n```\n",
        "\n### Phase 0: Preflight\n`make check-p1`\n```\nPASS a: x\n```\n",
        "\n### Phase 0: Preflight\n`make check-p0` prints 18 lines\n",
    ],
)
def test_a_spec_without_the_lines_of_a_phase_is_named(tmp_path, monkeypatch, text):
    if text is not None:
        (tmp_path / "PROJECT_SPEC.md").write_text(text)
    monkeypatch.setattr(report, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="^PROJECT_SPEC.md does not show what make check-p0 pri"):
        command.main(["p0"])


@pytest.mark.parametrize("phase", command.phases())
def test_a_phase_has_exactly_the_lines_that_the_spec_shows(phase):
    checks = importlib.import_module(f"arlp.checks.{phase}").CHECKS
    assert [name for name, _ in checks] == list(spec_lines(phase))


def test_every_phase_with_a_document_has_a_check():
    documents = sorted((ROOT / "docs/phases").glob("phase-*.md"))
    assert command.phases() == [f"p{int(path.stem[6:])}" for path in documents]
