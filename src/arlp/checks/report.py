"""Run a phase's checks and print one PASS, FAIL or INFO line per item.

Copied from Agent-Border-Router src/abr/checks/report.py, commit 1e014c5. Changed: the package
name, a check that ends the program is a failure too, and every line is compared with the spec.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from arlp import ROOT, LabNotReady

# A check returns (verdict, detail). The verdict None means INFO: printed, not counted.
Check = tuple[str, Callable[[], tuple[bool | None, str]]]


@dataclass
class Result:
    id: str
    passed: bool | None
    detail: str

    def line(self) -> str:
        mark = "INFO" if self.passed is None else "PASS" if self.passed else "FAIL"
        return f"{mark} {self.id}: {' '.join(self.detail.split())}"


def spec_lines(phase: str) -> dict[str, str]:
    """The lines that `make check-pN` prints according to the spec, by the names of the checks."""
    file = ROOT / "PROJECT_SPEC.md"
    text = file.read_text() if file.exists() else ""
    for start in (f"\n### Phase {phase[1:]}: ", f"`make check-{phase}`", "```"):
        text = text.partition(start)[2]
    block = text.partition("```")[0]
    lines = {
        match[2]: match[1] for match in re.finditer(r"^ *((?:PASS|INFO) (\S+): .+)$", block, re.M)
    }
    if not lines:
        raise SystemExit(f"{file.name} does not show what make check-{phase} prints")
    return lines


def says_the_same(line: str, shown: str) -> bool:
    """Values in angle brackets vary, all other text has to match (Section 6, rule 4)."""
    return bool(re.fullmatch(".+".join(map(re.escape, re.split(r"<[^<>]+>", shown))), line))


def run_checks(name: str, checks: Sequence[Check], spec: Mapping[str, str] | None = None) -> int:
    """Run every check, print the report and return the exit code: 0 pass, 1 fail, 2 no lab.

    With the lines of the spec, a check that says something else than its line fails.
    """
    results: list[Result] = []
    ready = True
    for check_id, fn in checks:
        try:
            result = Result(check_id, *fn())
        except LabNotReady as exc:
            result, ready = Result(check_id, False, f"lab not ready: {exc}"), False
        except (Exception, SystemExit) as exc:
            result = Result(check_id, False, f"{type(exc).__name__}: {exc}")
        if spec is not None and result.passed is not False:
            shown = spec.get(check_id, "nothing")
            if not says_the_same(result.line(), shown):
                detail = f"{result.detail.strip()} (the spec shows: {shown})"
                result = Result(check_id, False, detail)
        results.append(result)
        print(result.line(), flush=True)
        if not ready:
            break

    counted = [r for r in results if r.passed is not None]
    passed = sum(1 for r in counted if r.passed)
    ok = bool(counted) and passed == len(counted)
    print(f"check-{name}: {'PASS' if ok else 'FAIL'} ({passed}/{len(counted)})", flush=True)
    return 0 if ok else 1 if ready else 2
