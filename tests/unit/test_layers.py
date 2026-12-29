"""Who may import whom (Section 5.2). The files are only read, nothing is imported."""

import ast
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[2] / "src"

# The table of Section 5.2. The longest name that fits says where a module belongs. Layer 0 is
# src/arlp/__init__.py
LAYERS = {
    "arlp": 0,
    **dict.fromkeys(["arlp.names", "arlp.clock", "arlp.events", "arlp.jsonl", "arlp.guard"], 1),
    **dict.fromkeys(["arlp.wire", "arlp.crypto"], 2),
    "arlp.core": 3,
    **dict.fromkeys(
        ["arlp.session", "arlp.http", "arlp.config", "arlp.admin", "arlp.ask"],
        4,
    ),
    **dict.fromkeys(["arlp.gateway", "arlp.issuer"], 5),
    **dict.fromkeys(["arlp.cli", "arlp.__main__"], 6),
    "arlp.lab": 7,
    "arlp.checks": 8,
}
# Outside packages under the names that Python imports. Higher layers may use them too
OUTSIDE = {
    2: {"cryptography"},
    4: {"httpx", "uvicorn", "starlette", "pydantic", "yaml"},
    5: {"jwt"},
    6: {"typer"},
    7: {"mcp", "httpx2", "a2a", "anthropic"},  # mcp brings httpx2 and its client needs one
}
NOT_IN_THE_CORE = {"asyncio", "socket", "ssl", "threading", "time", "os", "pathlib", "random"}


def layer(name):
    while name not in LAYERS:
        name = name.rpartition(".")[0]
    return LAYERS[name]


def imports(module, tree):
    """Every name that a file imports, and whether this happens at the top of the file."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    later = {
        inner
        for function in ast.walk(tree)
        if isinstance(function, functions)
        for inner in ast.walk(function)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, node not in later
        elif isinstance(node, ast.ImportFrom):
            base = ".".join(module.split(".")[: -node.level]) if node.level else ""
            package = ".".join(filter(None, [base, node.module]))
            for alias in node.names:
                yield f"{package}.{alias.name}", node not in later


def forbidden(module, source):
    own, core, guard = layer(module), module.startswith("arlp.core"), module == "arlp.guard"
    outside = {name for n, names in OUTSIDE.items() if n <= own and not core for name in names}
    found = [] if own or module == "arlp" else [f"{module} has no layer"]
    for name, at_the_top in imports(module, ast.parse(source)):
        top = name.partition(".")[0]
        if top == "arlp" and guard:
            allowed = name.startswith("arlp.clock")
        elif top == "arlp":
            lazy = module == "arlp.cli" and layer(name) == 7 and not at_the_top
            allowed = layer(name) <= own or lazy
        elif top in sys.stdlib_module_names:
            allowed = not (core and top in NOT_IN_THE_CORE)
        else:
            allowed = top in outside
        if not allowed:
            found.append(name)
    return found


def module_name(file, source):
    parts = file.relative_to(source).with_suffix("").parts
    return ".".join(parts).removesuffix(".__init__")


FILES = sorted((SOURCE / "arlp").rglob("*.py"))


@pytest.mark.parametrize("file", FILES, ids=lambda file: module_name(file, SOURCE))
def test_a_module_imports_only_from_its_own_layer_and_below(file):
    assert forbidden(module_name(file, SOURCE), file.read_text()) == []


@pytest.mark.parametrize(
    ("name", "text", "culprit"),
    [
        ("arlp/core/log.py", "def now():\n    import time\n    return time.time()\n", "time"),
        ("arlp/guard.py", "from arlp.names import check_name\n", "arlp.names.check_name"),
        ("arlp/gateway/run.py", "from arlp.lab import switches\n", "arlp.lab.switches"),
    ],
)
def test_a_planted_import_is_found(tmp_path, name, text, culprit):
    file = tmp_path / name
    file.parent.mkdir(parents=True)
    file.write_text(text)
    assert forbidden(module_name(file, tmp_path), file.read_text()) == [culprit]


@pytest.mark.parametrize(
    ("module", "text", "found"),
    [
        ("arlp.cli", "def lab():\n    from arlp.lab import gen\n", []),
        ("arlp.cli", "from arlp.lab import gen\n", ["arlp.lab.gen"]),
        ("arlp.wire.codec", "from ..core import node\n", ["arlp.core.node"]),
        ("arlp.wire.codec", "from . import buffer\n", []),
        ("arlp.core.node", "import cryptography.x509\n", ["cryptography.x509"]),
        ("arlp.session.fsm", "import mcp, httpx\n", ["mcp"]),
        ("arlp.names", "import yaml\n", ["yaml"]),
        ("arlp.guard", "import asyncio\nfrom arlp.clock import Clock\n", []),
        ("arlp.http.listener", "from arlp import gateway\n", ["arlp.gateway"]),
        ("arlp.utils", "import re\n", ["arlp.utils has no layer"]),
    ],
)
def test_the_exceptions_and_the_other_ways_to_write_an_import(module, text, found):
    assert forbidden(module, text) == found
