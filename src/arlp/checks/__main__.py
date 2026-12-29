"""python -m arlp.checks pN runs one phase, all runs every phase that exists.

Copied from Agent-Border-Router src/abr/checks/__main__.py, commit 1e014c5. Changed: the package
name, and `all` starts every phase itself.
"""

from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path

from arlp.checks.common import clean_environment
from arlp.checks.report import run_checks, spec_lines


def phases() -> list[str]:
    names = [p.stem for p in Path(__file__).parent.glob("p[0-9]*.py")]
    return sorted(names, key=lambda n: int(n[1:]))


def run_all(names: list[str]) -> int:
    """Each phase in a process of its own: what a phase has started ends with it."""
    codes = {
        # No limit here, because every command of a phase has one
        name: subprocess.run([sys.executable, "-m", "arlp.checks", name], timeout=None).returncode
        for name in names
    }
    bad = {name: code for name, code in codes.items() if code}
    where = " ".join(bad) if bad else f"{names[0]} to {names[-1]}"
    print(f"check-all: {'FAIL' if bad else 'PASS'} ({where})", flush=True)
    return 0 if not bad else 2 if set(bad.values()) == {2} else 1


def main(argv: list[str]) -> int:
    clean_environment()
    names = phases()
    if len(argv) != 1 or argv[0] not in [*names, "all"]:
        print(f"usage: python -m arlp.checks {{{'|'.join(names)}|all}}", file=sys.stderr)
        return 64
    if argv[0] == "all":
        return run_all(names)
    checks = importlib.import_module(f"arlp.checks.{argv[0]}").CHECKS
    return run_checks(argv[0], checks, spec_lines(argv[0]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
