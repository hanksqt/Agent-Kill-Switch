"""Phase 1: a project whose structure is guarded by tests, and the parts that say who is who.

Copied from Agent-Border-Router src/abr/checks/p1.py, commit 1e014c5. Changed: layers, structure,
product and clock are new, grants are gone.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from cryptography import x509

from arlp import ROOT
from arlp.checks.common import LIMIT, ci_run, names, passed, tested
from arlp.checks.report import Check
from arlp.clock import Clock
from arlp.crypto.pki import create_ca, issue_leaf
from arlp.names import EntryId

NODES = (
    "gw1 gw2 gw3 gw4 gw5 gw6 gw7 gw8 soc1 soc2 sts soar worker tools-hq tools-cloud tools-branch "
    "triage patrol"
).split()  # Section 4.9


def lint() -> tuple[bool, str]:
    done = subprocess.run(["make", "lint"], capture_output=True, text=True, timeout=LIMIT, cwd=ROOT)
    if done.returncode != 0:
        return False, (done.stdout + done.stderr)[-300:]
    return True, "ruff and mypy clean"


def tests() -> tuple[bool, str]:
    return True, f"{passed()} passed"


def layers() -> tuple[bool, str]:
    ran = names("unit/test_layers")
    modules = ran.count("test_a_module_imports_only_from_its_own_layer_and_below")
    planted = ran.count("test_a_planted_import_is_found")
    files = len([*(ROOT / "src/arlp").rglob("*.py")])
    detail = f"{modules} modules, 0 forbidden imports, {planted} of 3 planted ones found"
    return modules == files and planted == 3, detail


def product() -> tuple[bool, str]:
    """What somebody gets who wants the gateway and not the lab."""
    with tempfile.TemporaryDirectory() as folder:
        env = {**os.environ, "UV_PROJECT_ENVIRONMENT": f"{folder}/venv", "TERM": "dumb"}
        env.pop("VIRTUAL_ENV", None)
        find_mcp = "import arlp.cli, importlib.util as u; print(u.find_spec('mcp'))"
        for argv, wanted in (
            (["uv", "sync", "--locked", "--no-dev"], ""),
            (["uv", "run", "--no-sync", "arlp", "--help"], "Usage: arlp "),
            (["uv", "run", "--no-sync", "python", "-c", find_mcp], "None\n"),
        ):
            done = subprocess.run(
                argv, capture_output=True, text=True, timeout=LIMIT, cwd=ROOT, env=env
            )
            if done.returncode != 0 or wanted not in done.stdout:
                return False, f"{' '.join(argv[:4])}: {(done.stdout + done.stderr)[-300:]}"
    return True, "installed without the extra lab, arlp --help works, mcp cannot be imported"


def ids() -> tuple[bool, str]:
    text = "soc1.corp.example/10/8a4ddf08"
    broken = names("unit/test_names").count("test_a_broken_id_is_refused")
    same = str(EntryId.parse(text)) == text
    return same and broken == 6, f"{text} read and written, {broken} broken ones refused"


def clock_jump() -> tuple[bool, str]:
    class Moved(Clock):
        by = 0

        def wall(self) -> int:
            return super().wall() + self.by

    clock, noticed = Moved(), []
    for clock.by in (600, 400):
        noticed.append(clock.jumped(500) != 0)
    first, second = ("noticed" if seen else "not" for seen in noticed)
    return noticed == [True, False], f"600 ms {first}, 400 ms {second}"


def certificate_names() -> tuple[bool, str]:
    wanted, found = [[f"{node}.corp.example"] for node in NODES], []
    with tempfile.TemporaryDirectory() as folder:
        ca = create_ca(Path(folder) / "ca")
        for [name] in wanted:
            issue_leaf(ca, name, Path(folder) / name)
            leaf = x509.load_pem_x509_certificate((Path(folder) / name / "cert.pem").read_bytes())
            alternative = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            found.append(alternative.value.get_values_for_type(x509.DNSName))
    each = "each" if found == wanted else "NOT each"
    return found == wanted, f"{len(found)} certificates, {each} with exactly one DNS name"


def ci() -> tuple[bool, str]:
    run = ci_run()
    if run["conclusion"] != "success":
        return False, f"last run on main {run['conclusion']}"
    done = {job["name"] for job in run["jobs"] if job["conclusion"] == "success"}
    missing = [name for name in ("unit", "product") if name not in done]
    if missing:  # a job that was skipped does not spoil a run
        return False, f"last run on main succeeded without {' '.join(missing)}"
    return True, "last run on main succeeded"


CHECKS: list[Check] = [
    ("project.lint", lint),
    ("project.tests", tests),
    ("project.layers", layers),
    (
        "project.structure",
        tested(
            "every module of layers 1 to 6 has its test file, no unknown folder",
            {
                "unit/test_structure": "every_module_has_its_test_at_the_same_place "
                "no_folder_is_missing_in_the_tree_of_the_spec a_module_without_a_test_is_found "
                "a_folder_without_a_place_is_found"
            },
        ),
    ),
    ("project.product", product),
    ("names.ids", ids),
    (
        "clock.jump",
        clock_jump,
    ),
    (
        "pki.strict",
        tested(
            "handshake with strict checks on both sides, TLS 1.3",
            {
                "unit/crypto/test_pki": "tls_1_2_is_refused "
                "strict_on_both_sides_and_tls_1_3_and_each_side_knows_the_other "
                "a_certificate_that_only_strict_checks_refuse_is_refused_on_both_sides"
            },
        ),
    ),
    ("pki.names", certificate_names),
    (
        "hygiene",
        tested(
            "nothing private is tracked",
            {
                "unit/test_hygiene": "no_private_or_generated_file_is_tracked "
                "no_tracked_file_contains_a_private_key_or_an_api_key"
            },
        ),
    ),
    ("ci", ci),
]
