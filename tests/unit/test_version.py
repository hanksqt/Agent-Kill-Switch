"""The versions and settings of the project are the ones in Sections 5.3, 5.4 and 7.8.

The version of the project itself is a constant, because in the containers there is only the source
and no installed package to ask.
"""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

from arlp import VERSION
from arlp.checks import p0

ROOT = Path(__file__).parents[2]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())
CI = (ROOT / ".github/workflows/ci.yml").read_text()


def test_the_constant_is_the_version_of_the_package():
    assert VERSION == PROJECT["project"]["version"]


def pins():
    """The rows of Section 5.3. Some of them have several names and as many versions."""
    text = (ROOT / "PROJECT_SPEC.md").read_text()
    table = text[text.index("### 5.3 Pinned versions") : text.index("### 5.4 ")]
    found = {}
    for row in re.findall(r"^\| (.+?) \| (.+?) \|", table, re.M):
        names, versions = (cell.replace("`", "").split(", ") for cell in row)
        names = [name for name in names if not name.startswith("extra ")]
        found |= dict(zip(names, versions, strict=False))
    return found


PINS = pins()


def test_every_package_has_the_version_of_the_spec():
    project = PROJECT["project"]
    groups = [
        project["dependencies"],
        *project["optional-dependencies"].values(),
        *PROJECT["dependency-groups"].values(),
    ]
    wanted = {name.lower(): version for name, version in PINS.items()}
    packages = dict(line.split("==") for group in groups for line in group)
    assert len(packages) == 19
    for name, version in packages.items():
        assert wanted[name.partition("[")[0]] == version, name


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("Python", [(ROOT / ".python-version").read_text().strip(), p0.PYTHON]),
        ("Python", re.findall(r'python-version: "(.+)"', CI)),
        ("uv", [p0.UV, *re.findall(r' version: "(.+)"', CI)]),
        ("Containerlab", [p0.CONTAINERLAB]),
        ("Runner", re.findall(r"runs-on: (.+)", CI)),
    ],
)
def test_every_tool_has_the_version_of_the_spec(name, found):
    assert found
    assert set(found) == {PINS[name]}


def test_every_action_is_the_commit_of_the_spec():
    used = re.findall(r"uses: (\S+?)@(\S+) # (\S+)", CI)
    assert len(used) == CI.count("uses:") > 0
    text = (ROOT / "PROJECT_SPEC.md").read_text()
    for name, commit, version in used:
        assert f"| {name} | {version}, `{commit}` |" in text


def settings(row):
    """What a row of the table in Section 5.4 says in the form `name = value`, and its text."""
    text = (ROOT / "PROJECT_SPEC.md").read_text()
    table = text[text.index("### 5.4 ") : text.index("### 5.5 ")]
    [cell] = re.findall(rf"^\| {row} \| (.+) \|$", table, re.M)
    return tomllib.loads("\n".join(re.findall(r"`(\w[\w-]* = [^`]+)`", cell))), cell


def test_the_project_is_built_as_the_spec_says():
    project, uv = PROJECT["project"], PROJECT["tool"]["uv"]
    names = {
        row: re.findall(r"`([^`]+)`", settings(row)[1])
        for row in ("Name, version", "Python", "Build backend", "Dependencies", "Extra `lab`")
    }
    assert names["Name, version"] == [project["name"], uv["build-backend"]["module-name"]]
    assert names["Python"] == [project["requires-python"]]
    assert names["Build backend"][:1] == PROJECT["build-system"]["requires"]
    assert settings("Build backend")[0] == uv.pop("build-backend")
    assert settings("uv")[0] == uv
    assert settings("Script")[0] == project["scripts"]

    def without_versions(lines):
        return sorted(line.partition("==")[0] for line in lines)

    assert sorted(names["Dependencies"][:-1]) == without_versions(project["dependencies"])
    assert names["Dependencies"][-1] == "=="
    assert names["Extra `lab`"] == without_versions(project["optional-dependencies"]["lab"])


def test_pytest_runs_as_the_spec_says():
    """Without one of these a test could be left out, hang or hide a warning."""
    wanted, cell = settings("pytest")
    used = dict(PROJECT["tool"]["pytest"]["ini_options"])
    markers = [text.partition(":")[0] for text in used.pop("markers")]
    assert len(wanted) == 7
    assert used == wanted
    assert markers == re.findall(r"`(\w+)`", cell.partition("markers ")[2])


def test_ruff_and_mypy_look_at_everything_that_the_spec_says():
    wanted, cell = settings("ruff")
    ruff = dict(PROJECT["tool"]["ruff"])
    lint = ruff.pop("lint")
    assert ruff == wanted
    assert ", ".join(lint["select"]) == re.search(r"rules ([\w, ]+), with", cell)[1]
    assert set(lint) == {"select", "per-file-ignores"}
    assert lint["per-file-ignores"] == {
        "src/arlp/checks/**": ["S603", "S607"],
        "src/arlp/lab/**": ["S603", "S607"],
        "scripts/**": ["S603", "S607"],
        "tests/**": ["S101", "S603", "S607"],
    }
    assert PROJECT["tool"]["mypy"] == settings("mypy")[0] | {"files": ["src/arlp"]}


def test_every_job_does_what_the_spec_says():
    text = (ROOT / "PROJECT_SPEC.md").read_text().partition("### 7.8 GitHub Actions")[2]
    if not (ROOT / "src/arlp/guard.py").exists():  # Phase 6 builds it
        text = text.replace("import arlp.cli, arlp.guard;", "import arlp.cli;")
    wanted, used = yaml.safe_load(text.split("```yaml")[1].split("```")[0]), yaml.safe_load(CI)
    jobs = used.pop("jobs")
    assert {"unit", "product"} <= set(jobs)
    assert jobs == {name: wanted["jobs"][name] for name in jobs}
    del wanted["jobs"]
    assert used == wanted
