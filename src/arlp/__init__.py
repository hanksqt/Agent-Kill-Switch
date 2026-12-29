"""Agent-Kill-Switch: gateways and issuers that speak ARLP.

Copied from Agent-Border-Router src/abr/__init__.py, commit 1e014c5. Changed: names, and without
the folder of the runs.
"""

import os
from pathlib import Path

VERSION = "0.1.0"  # as in pyproject.toml
ROOT = Path(__file__).resolve().parents[2]


class LabNotReady(RuntimeError):
    """The lab is not running, or a part of it is missing (check exit code 2)."""


def in_the_lab() -> bool:
    """Whatever makes a node weaker on purpose, or lets it attack others, asks this first."""
    return os.environ.get("ARLP_LAB") == "1"
