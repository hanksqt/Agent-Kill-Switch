"""In the containers there is only the source and no installed package to ask for its version."""

import tomllib
from pathlib import Path

from arlp import VERSION


def test_the_constant_is_the_version_of_the_package():
    file = Path(__file__).parents[2] / "pyproject.toml"
    assert VERSION == tomllib.loads(file.read_text())["project"]["version"]
