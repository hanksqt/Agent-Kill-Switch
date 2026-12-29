"""What every phase check stands on: a test that fails, is skipped or is gone must never pass."""

import ast
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from arlp.checks import __main__ as checks
from arlp.checks import common

TESTS = Path(__file__).parents[2]


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A small project that has the markers of this one. Its tests are written by each test."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\nmarkers = ["unit", "local"]\n'
        'asyncio_default_fixture_loop_scope = "function"\n'
        'addopts = "--import-mode=importlib -p no:cacheprovider"\n'
    )
    for folder in ("unit", "local"):
        (tmp_path / "tests" / folder).mkdir(parents=True)
    shutil.copy(TESTS / "conftest.py", tmp_path / "tests")
    monkeypatch.setattr(common, "ROOT", tmp_path)
    common.names.cache_clear()
    yield tmp_path / "tests"
    common.names.cache_clear()


GOOD = "def test_one():\n    pass\n\ndef test_two():\n    print('seen')\n"


def test_a_command_that_is_missing_or_fails_says_nothing():
    assert common.sh("echo", "yes") == "yes"
    assert common.sh("sh", "-c", "echo no; exit 1") == ""
    assert common.sh("no-such-command") == ""
    assert common.sh("true", failed="?") == ""  # it had nothing to say, which is an answer
    assert common.sh("false", failed="?") == "?"
    assert common.sh("no-such-command", failed="?") == "?"


def test_a_command_that_nobody_may_look_for_or_that_hangs_says_nothing_too(tmp_path, monkeypatch):
    (tmp_path / "locked").mkdir(mode=0)
    monkeypatch.setenv("PATH", str(tmp_path / "locked"))  # PermissionError, not FileNotFoundError
    assert common.sh("no-such-command") == ""

    def hangs(argv, timeout, **_):
        raise subprocess.TimeoutExpired(argv, timeout)

    monkeypatch.setattr(subprocess, "run", hangs)
    assert common.sh("npm", "--version") == ""


def test_the_reason_why_a_command_said_nothing():
    why = []
    assert common.sh("sh", "-c", "echo half; echo no such run >&2; exit 1", why=why) == ""
    assert common.sh("sh", "-c", "exit 3", why=why) == ""
    assert common.sh("no-such-command", why=why) == ""
    assert common.sh("true", why=why) == ""
    assert why[:2] == ["no such run", "exit code 3"]
    assert "No such file or directory" in why[2] and len(why) == 3


def test_git_works_where_we_send_it_and_not_where_a_hook_came_from(tmp_path, monkeypatch):
    """git sets GIT_DIR and more for its hooks and for `git rebase --exec`. With them, every git
    that a check or a test starts would read and change the repository that started us."""
    for name in ("ours", "other"):
        common.sh("git", "init", "-b", name, str(tmp_path / name))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "ours/.git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "ours/.git/index"))
    ask = ("git", "-C", str(tmp_path / "other"), "symbolic-ref", "--short", "HEAD")
    assert common.sh(*ask) == "ours"
    common.clean_environment()
    assert common.sh(*ask) == "other"
    assert "GIT_INDEX_FILE" not in os.environ


def test_neither_the_checks_nor_the_tests_keep_what_git_sets_for_a_hook(project, monkeypatch):
    (project / "unit/test_x.py").write_text(
        "import os\n\ndef test_x():\n    assert 'GIT_DIR' not in os.environ\n"
    )
    monkeypatch.setenv("GIT_DIR", "/nowhere/.git")
    assert common.passed("tests/unit/test_x.py") == 1  # because of our conftest.py
    monkeypatch.setattr(checks, "phases", lambda: ["p0"])
    assert checks.main(["p0", "p1"]) == 64
    assert "GIT_DIR" not in os.environ


@pytest.mark.parametrize("name", common.COLORS)
def test_nothing_that_we_start_is_forced_to_print_in_color(project, monkeypatch, name):
    """gh would put colors into its JSON, and Python into a traceback."""
    (project / "unit/test_x.py").write_text(
        f"import os\n\ndef test_x():\n    assert {name!r} not in os.environ\n"
    )
    monkeypatch.setenv(name, "1")
    assert common.passed("tests/unit/test_x.py") == 1  # because of our conftest.py
    common.clean_environment()
    assert name not in os.environ


def test_the_output_of_tests_that_pass(project):
    (project / "unit/test_x.py").write_text(GOOD)
    assert "seen" in common.pytest("-rP", "tests/unit/test_x.py")
    assert common.passed("tests/unit/test_x.py") == 2
    assert common.passed("tests/unit/test_x.py", "-k", "one") == 1


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("def test_x():\n    assert 1 == 2\n", "assert 1 == 2"),
        ("import pytest\n\ndef test_x():\n    pytest.skip('later')\n", "1 skipped"),
        (
            f"{GOOD}\nimport pytest\n\ndef test_x():\n    pytest.skip('later')\n",
            "2 passed, 1 skipped",
        ),
        ("import os\n\ndef test_x():\n    os._exit(0)\n", "exit code 0"),  # it says nothing
        ("def x():\n    pass\n", "no tests ran"),
        ("import nothing_of_that_name\n", "No module named"),
        (f"{GOOD}\ndef test_x():\n    raise OSError('gone')\n", "gone"),
    ],
)
def test_everything_but_a_pass_is_an_error_with_its_reason(project, text, why):
    (project / "unit/test_x.py").write_text(text)
    with pytest.raises(AssertionError, match=f"^pytest tests/unit/test_x.py: .*{why}"):
        common.pytest("tests/unit/test_x.py")


def test_an_exit_code_counts_even_if_the_last_line_sounds_good(project):
    """pytest prints its last line before the plugins are done."""
    (project / "unit/test_x.py").write_text(GOOD)
    with (project / "conftest.py").open("a") as conftest:
        conftest.write("\n\ndef pytest_unconfigure():\n    raise RuntimeError('not over')\n")
    with pytest.raises(AssertionError, match="^pytest tests/unit/test_x.py: "):
        common.passed("tests/unit/test_x.py")


def test_settings_of_the_shell_change_nothing(project, monkeypatch):
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("PYTEST_ADDOPTS", "-v")
    (project / "unit/test_x.py").write_text(GOOD)
    assert common.passed("tests/unit/test_x.py") == 2
    assert common.names("unit/test_x") == ["test_one", "test_two"]
    (project / "local/test_y.py").write_text(GOOD)
    assert common.local_tests("test_y")("test_y", "test_one", "fine")() == (True, "fine")
    (project / "unit/test_x.py").write_text("import nothing_of_that_name\n")
    with pytest.raises(AssertionError, match="No module named"):
        common.pytest("tests/unit/test_x.py")


def test_a_test_that_never_ends_is_an_error(project, monkeypatch):
    """pytest's own time limit does not cover a thread that a test has left behind."""
    monkeypatch.setattr(common, "LIMIT", 2)
    (project / "unit/test_x.py").write_text(
        "import threading, time\n\ndef test_x():\n"
        "    threading.Thread(target=time.sleep, args=[30]).start()\n"
    )
    with pytest.raises(subprocess.TimeoutExpired):
        common.pytest("tests/unit/test_x.py")


def test_a_local_test_that_never_ends_costs_only_the_checks_that_need_it(project, monkeypatch):
    for name in ("good", "hangs"):
        (project / f"local/test_{name}.py").write_text(GOOD)
    ends = common.subprocess.run

    def run(argv, **options):
        if argv[-1] == "tests/local/test_hangs.py::test_one":
            raise subprocess.TimeoutExpired(argv, 900)
        return ends(argv, **options)

    monkeypatch.setattr(subprocess, "run", run)
    shown = common.local_tests("test_good", "test_hangs")
    assert shown("test_good", "test_one", "fine")() == (True, "fine")
    with pytest.raises(subprocess.TimeoutExpired):
        shown("test_hangs", "test_two", "fine")()


def test_a_check_needs_every_test_that_it_names(project):
    (project / "unit/test_x.py").write_text(GOOD)
    assert common.tested("fine", {"unit/test_x": "one two"})() == (True, "fine")
    assert common.tested("fine", {"unit/test_x": "one three nine"})() == (
        False,
        "fine, there is no test_nine, there is no test_three",
    )
    (project / "unit/test_y.py").write_text("def test_three():\n    pass\n")
    common.names.cache_clear()
    assert common.tested("fine", {"unit/test_x": "three"})()[0] is False  # it is in the other file
    common.names.cache_clear()
    (project / "unit/test_x.py").write_text(f"{GOOD}\ndef test_x():\n    assert not 'broken'\n")
    with pytest.raises(AssertionError, match="broken"):
        common.tested("fine", {"unit/test_x": "one two"})()


def test_local_tests_run_once_and_each_check_looks_at_its_own(project):
    count = "from pathlib import Path\n\ndef note():\n    with Path(__file__).with_suffix('.runs')"
    count += ".open('a') as file:\n        file.write('x')\n\n"
    (project / "local/test_stop.py").write_text(
        f"import pytest\n{count}@pytest.mark.parametrize('n', [1, 2])\n"
        "def test_a_stop(n):\n    note()\n    print('complete after 1.5 s')\n\n"
        "def test_a_stop_and_more():\n    pass\n"
    )
    (project / "local/test_other.py").write_text("def test_x():\n    assert not 'broken'\n")
    (project / "local/test_same.py").write_text("def test_a_stop():\n    print('after 9 s')\n")
    (project / "local/test_not_asked_for.py").write_text(f"{count}def test_y():\n    note()\n")
    shown = common.local_tests("test_same", "test_stop", "test_other")
    assert shown("test_stop", "test_a_stop", "took {} s", runs=2)() == (True, "took 1.5 s")
    assert shown("test_stop", "test_a_stop", "took {} s")() == (False, "took 1.5 s")  # not one
    both = shown("test_stop", "test_a_stop", "took {} s", runs=2, also=["test_same"])
    assert both() == (True, "took 1.5 s")  # the other file has a test with the same name
    assert shown("test_stop", "test_gone", "gone")() == (False, "gone")
    with pytest.raises(AssertionError, match="broken"):
        shown("test_stop", "test_a_stop", "", runs=2, also=["test_other"])()
    assert (project / "local/test_stop.runs").read_text() == "xx"
    assert not (project / "local/test_not_asked_for.runs").exists()


@pytest.mark.parametrize(
    ("text", "why"),
    [("import nothing_of_that_name\n", "No module named"), ("def x():\n    pass\n", "no tests")],
)
def test_local_tests_that_cannot_run_say_why(project, text, why):
    (project / "local/test_stop.py").write_text(text)
    with pytest.raises(AssertionError, match=why):
        common.local_tests("test_stop")("test_stop", "test_a_stop", "complete after {} s")()


@pytest.mark.parametrize(
    ("script", "why"),
    [
        ("echo packets", None),
        ("echo Lua: syntax error >&2; echo packets", "syntax error"),  # to TShark that is fine
        ("echo no such field >&2; exit 1", "no such field"),
        ("sleep 30", "timed out"),
    ],
)
def test_a_broken_dissector_is_an_error(tmp_path, monkeypatch, script, why):
    (tmp_path / "wireshark").mkdir()
    (tmp_path / "wireshark/arlp.lua").touch()
    (tmp_path / "x.pcap").touch()
    (tmp_path / "tshark").write_text(f"#!/bin/sh\n{script}\n")
    (tmp_path / "tshark").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setattr(common, "ROOT", tmp_path)
    monkeypatch.setattr(common, "LIMIT", 2)
    if why:
        with pytest.raises((AssertionError, subprocess.TimeoutExpired), match=why):
            common.tshark(tmp_path / "x.pcap")
    else:
        assert common.tshark(tmp_path / "x.pcap") == "packets\n"


@pytest.mark.parametrize(
    "file", sorted((TESTS.parent / "src/arlp/checks").glob("*.py")), ids=lambda file: file.name
)
def test_no_command_of_a_check_can_keep_it_waiting_forever(file):
    without = []
    for function in ast.parse(file.read_text()).body:
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "subprocess.run":
                limits = [ast.unparse(k.value) for k in node.keywords if k.arg == "timeout"]
                if limits in ([], ["None"]):
                    without.append(getattr(function, "name", f"line {node.lineno}"))
    # Every phase that `all` starts has a limit for each of its own commands
    assert without == (["run_all"] if file.name == "__main__.py" else [])


HEAD = "a" * 40


@pytest.fixture
def github(monkeypatch):
    """GitHub's answers. Each question gets the next list of runs, and time passes only in sleep."""
    now = [0.0]
    said = {"ls-remote": f"{HEAD}\trefs/heads/main", "auth": "logged in", "runs": [], "asked": []}
    said["errors"] = []  # what the next calls of `gh run view` die with

    def sh(*argv, failed="", why=None):
        if argv[1] in ("ls-remote", "auth"):
            return said[argv[1]]
        if argv[1:3] == ("run", "list"):
            options = dict(zip(argv[3::2], argv[4::2], strict=True))
            assert (options["--branch"], options["--workflow"]) == ("main", "ci")
            runs = said["runs"].pop(0) if said["runs"] else []
            if isinstance(runs, str):
                why.append(runs)
                return failed
            commit = options.get("--commit")
            runs = [run for run in runs if commit in (None, run["headSha"])]
            return json.dumps(runs[: int(options["--limit"])])
        said["asked"].append(argv[3])
        if said["errors"]:
            why.append(said["errors"].pop(0))
            return failed
        return json.dumps({"conclusion": "success", "headSha": HEAD, "jobs": []})

    monkeypatch.setattr(common, "sh", sh)
    monkeypatch.setattr(common.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(common.time, "sleep", lambda seconds: now.append(now.pop() + seconds))
    return said


def run(number, commit=HEAD, status="completed"):
    return {"databaseId": number, "headSha": commit, "status": status}


def test_only_the_finished_run_of_the_newest_commit_counts(github):
    before = run(1, "b" * 40)
    github["runs"] = [[before], [run(2, status="in_progress"), before], [run(2), before]]
    assert common.ci_run()["conclusion"] == "success"
    assert (github["asked"], github["runs"]) == (["2"], [])


def test_a_pull_request_from_the_main_branch_of_a_fork_hides_nothing(github):
    """GitHub lists it under our main too, and it is newer than our run."""
    github["runs"] = [[run(3, "c" * 40), run(2)]]
    assert common.ci_run()["conclusion"] == "success"
    assert github["asked"] == ["2"]


def test_waiting_for_ci_has_an_end(github):
    with pytest.raises(TimeoutError, match="no finished CI run for aaaaaaa on main after 30 s"):
        common.ci_run(limit=30)


def test_github_may_have_a_bad_moment(github):
    github["runs"] = ["HTTP 502", [run(2)], [run(2)]]
    github["errors"] = ["HTTP 502: Bad Gateway"]
    assert common.ci_run()["conclusion"] == "success"
    assert github["asked"] == ["2", "2"]


def test_but_ten_bad_answers_in_a_row_are_believed(github):
    """And not only after 25 minutes."""
    bad = [f"no, {number}" for number in range(100)]
    github["runs"] = [*bad[:9], [run(2, status="queued")], *bad]
    with pytest.raises(ConnectionError, match="^gh run list: no, 9$"):
        common.ci_run()
    github["runs"], github["errors"] = [[run(2)]] * 100, bad
    with pytest.raises(ConnectionError, match="^gh run view: no, 9$"):
        common.ci_run()


@pytest.mark.parametrize(("silent", "why"), [("ls-remote", "GitHub"), ("auth", "gh auth login")])
def test_nobody_waits_for_an_answer_that_cannot_come(github, silent, why):
    github[silent] = ""
    with pytest.raises(ConnectionError, match=why):
        common.ci_run()
