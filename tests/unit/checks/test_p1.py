"""The lines of the Phase 1 check that no other test stands behind: each one can fail."""

import subprocess
from pathlib import Path

import pytest

from arlp.checks import p1
from arlp.crypto.pki import issue_leaf


@pytest.fixture
def commands(monkeypatch):
    """Exit code and output of each command that starts with these words. All others are fine."""
    answers = {}

    def run(argv, **_):
        line = " ".join(argv)
        found = [answer for start, answer in answers.items() if line.startswith(start)]
        code, output = found[0] if found else (0, "Usage: arlp \nNone\n")
        return subprocess.CompletedProcess(argv, code, output, "")

    monkeypatch.setattr(subprocess, "run", run)
    return answers


def test_lint(commands):
    assert p1.lint() == (True, "ruff and mypy clean")
    commands["make lint"] = 2, "x.py:1:1: F401 unused\n"
    assert p1.lint() == (False, "x.py:1:1: F401 unused\n")


@pytest.mark.parametrize(
    ("command", "answer"),
    [
        ("uv sync --locked --no-dev", (1, "the lock file needs to be updated")),
        ("uv run --no-sync arlp --help", (1, "Usage: arlp ")),
        ("uv run --no-sync arlp --help", (0, "")),
        ("uv run --no-sync python -c", (1, "No module named 'arlp'")),
        ("uv run --no-sync python -c", (0, "ModuleSpec(name='mcp')\n")),
    ],
)
def test_product(commands, command, answer):
    assert p1.product()[0]
    commands[command] = answer
    verdict, detail = p1.product()
    assert not verdict
    assert command[:20] in detail and answer[1] in detail


def test_layers(monkeypatch):
    ran = ["test_a_module_imports_only_from_its_own_layer_and_below"] * len(
        list(Path(p1.__file__).parents[1].rglob("*.py"))
    )
    planted = ["test_a_planted_import_is_found"] * 3
    for tests, verdict in (
        (ran + planted, True),
        (ran[1:] + planted, False),
        (ran + planted[1:], False),
    ):
        monkeypatch.setattr(p1, "names", lambda _, tests=tests: tests)
        assert p1.layers()[0] is verdict


def test_ids(monkeypatch):
    for count in (6, 5):
        monkeypatch.setattr(p1, "names", lambda _, n=count: ["test_a_broken_id_is_refused"] * n)
        assert p1.ids()[0] is (count == 6)


def test_an_id_that_changes_on_the_way_is_noticed(monkeypatch):
    monkeypatch.setattr(p1, "names", lambda file: ["test_a_broken_id_is_refused"] * 6)
    assert p1.ids()[0]
    monkeypatch.setattr(p1.EntryId, "__str__", lambda self: "soc1.corp.example/10/00000000")
    assert not p1.ids()[0]


@pytest.mark.parametrize("broken", [lambda self, margin: 0, lambda self, margin: 600])
def test_clock_jump(monkeypatch, broken):
    assert p1.clock_jump() == (True, "600 ms noticed, 400 ms not")
    monkeypatch.setattr(p1.Clock, "jumped", broken)
    assert not p1.clock_jump()[0]


def test_certificate_names(monkeypatch):
    def with_another_name(ca, name, folder):
        issue_leaf(ca, name.replace("gw8.", "gw9."), folder)

    monkeypatch.setattr(p1, "issue_leaf", with_another_name)
    assert p1.certificate_names() == (False, "18 certificates, NOT each with exactly one DNS name")


def jobs(**conclusions):
    return [{"name": name, "conclusion": said} for name, said in conclusions.items()]


@pytest.mark.parametrize("conclusion", ["success", "failure", "cancelled", ""])
def test_ci(monkeypatch, conclusion):
    run = {"conclusion": conclusion, "jobs": jobs(unit="success", product="success")}
    monkeypatch.setattr(p1, "ci_run", lambda: run)
    verdict, detail = p1.ci()
    assert verdict is (conclusion == "success")
    assert detail == f"last run on main {'succeeded' if verdict else conclusion}"


@pytest.mark.parametrize(
    ("ran", "missing"),
    [
        (jobs(unit="success", model="success"), "product"),
        (jobs(unit="skipped", product="success"), "unit"),  # GitHub calls such a run a success
        ([], "unit product"),
    ],
)
def test_a_run_without_our_jobs_proves_nothing(monkeypatch, ran, missing):
    monkeypatch.setattr(p1, "ci_run", lambda: {"conclusion": "success", "jobs": ran})
    assert p1.ci() == (False, f"last run on main succeeded without {missing}")
