"""In the containers there is only the source and no installed package to ask for its version."""

import re
import tomllib
from pathlib import Path

import pytest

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
