"""Who may import whom (Section 5.2). The files are only read, nothing is imported.

This finds mistakes, not tricks: it does not follow a module through a variable or getattr().
"""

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
# The core computes and nothing else: it gets the time from outside, reads no environment and
# writes no file. So it may only have these parts of Python, and these of arlp
CORE = {
    *("__future__", "abc", "bisect", "collections", "contextlib", "dataclasses", "enum"),
    *("functools", "heapq", "itertools", "math", "operator", "typing"),
}
FOR_THE_CORE = {"arlp.core", "arlp.names", "arlp.wire", "arlp.crypto.sign"}
# These two load arlp.lab.switches by name. Anywhere else a name in a text could be any module
BY_NAME = {"arlp.gateway.run", "arlp.issuer.run"}
LOADERS = {"importlib", "pkgutil", "runpy", "__import__"}
# Modules that a module of arlp may have imported. The core may not take them from there
OTHERS = {file.stem for file in (SOURCE / "arlp").rglob("*.py")} | set().union(*OUTSIDE.values())


def layer(name):
    while name not in LAYERS:
        name = name.rpartition(".")[0]
    return LAYERS[name]


def is_module(name):
    path = SOURCE.joinpath(*name.split("."))
    ours = Path(f"{path}.py").is_file() or (path / "__init__.py").is_file()
    return ours or name == "collections.abc"  # the only one inside of another that CORE has


def package_of(module, node):
    """What `from ... import` takes its names from."""
    base = ".".join(module.split(".")[: -node.level]) if node.level else ""
    return ".".join(filter(None, [base, node.module]))


def imports(module, tree):
    """Every name that a file imports, or takes out of a module that it has imported, and whether
    this happens at the top of the file."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    later = {
        inner
        for function in ast.walk(tree)
        if isinstance(function, functions)
        for inner in ast.walk(function)
    }
    known = {}  # what the file calls a module, and its real name
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                whole = {".".join(parts[:n]): ".".join(parts[:n]) for n in range(1, len(parts) + 1)}
                known |= {alias.asname: alias.name} if alias.asname else whole
        elif isinstance(node, ast.ImportFrom):
            names = {a.asname or a.name: f"{package_of(module, node)}.{a.name}" for a in node.names}
            known |= {name: real for name, real in names.items() if is_module(real)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, node not in later
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                yield f"{package_of(module, node)}.{alias.name}", node not in later
        elif "__import__" in (getattr(node, "id", ""), getattr(node, "attr", "")):
            yield "__import__", node not in later
        elif isinstance(node, ast.Attribute):
            owner = known.get(ast.unparse(node.value))
            other = node.attr in LOADERS | sys.stdlib_module_names
            other &= not f".{owner}".endswith(f".{node.attr}")  # time.time is no other module
            if owner and (other or inside(owner, {"arlp"})):
                yield f"{owner}.{node.attr}", node not in later


def inside(name, modules):
    return any(f"{name}.".startswith(f"{module}.") for module in modules)


def borrowed(name):
    """Whether it is a module that another file has imported, like arlp.crypto.sign.keys."""
    owner, _, last = name.rpartition(".")
    return last in OTHERS and last != owner.rpartition(".")[2] and not is_module(name)


def forbidden(module, source):
    own, core, guard = layer(module), module.startswith("arlp.core"), module == "arlp.guard"
    outside = {name for n, names in OUTSIDE.items() if n <= own and not core for name in names}
    found = [] if own or module == "arlp.__init__" else [f"{module} has no layer"]
    for name, at_the_top in imports(module, ast.parse(source)):
        top, last = name.partition(".")[0], name.rpartition(".")[2]
        if core and last in sys.stdlib_module_names - CORE:
            allowed = False
        elif top == "arlp" and (last in LOADERS or core and last == "*"):
            allowed = last in LOADERS and own >= 7
        elif top == "arlp" and guard:
            allowed = inside(name, {"arlp.clock"})
        elif top == "arlp":
            lazy = module == "arlp.cli" and layer(name) == 7 and not at_the_top
            allowed = layer(name) <= own or lazy
            allowed &= not core or inside(name, FOR_THE_CORE) and not borrowed(name)
        elif LOADERS & {top, last}:
            allowed = module in BY_NAME or own >= 7
        elif top in sys.stdlib_module_names:
            allowed = not core or top in CORE
        else:
            allowed = top in outside
        if not allowed:
            found.append(name)
    return found


def module_name(file, source):
    """With .__init__ at the end, because dots in a relative import count from the package."""
    return ".".join(file.relative_to(source).with_suffix("").parts)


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


def test_an_init_file_counts_the_dots_from_its_own_package(tmp_path):
    file = tmp_path / "arlp/wire/__init__.py"
    file.parent.mkdir(parents=True)
    file.write_text(
        "from ..names import check_name\nfrom . import buffer\nfrom .records import x\n"
    )
    assert forbidden(module_name(file, tmp_path), file.read_text()) == []
    assert [name for name, _ in imports("arlp.wire.__init__", ast.parse(file.read_text()))] == [
        "arlp.names.check_name",
        "arlp.wire.buffer",
        "arlp.wire.records.x",
    ]


@pytest.mark.parametrize(
    ("module", "text", "found"),
    [
        ("arlp.cli", "def lab():\n    from arlp.lab import gen\n", []),
        ("arlp.cli", "async def lab():\n    from arlp.lab import gen\n", []),
        ("arlp.cli", "def lab():\n    if True:\n        from arlp.lab import gen\n", []),
        ("arlp.cli", "from arlp.lab import gen\n", ["arlp.lab.gen"]),
        ("arlp.cli", "if True:\n    from arlp.lab import gen\n", ["arlp.lab.gen"]),
        ("arlp.cli", "def lab():\n    import arlp.lab.gen\n", []),
        ("arlp.cli", "import arlp.lab.gen\n", ["arlp.lab.gen"]),
        ("arlp.wire.codec", "from ..core import node\n", ["arlp.core.node"]),
        ("arlp.wire.codec", "from . import buffer\n", []),
        ("arlp.wire.__init__", "from ..http import listener\n", ["arlp.http.listener"]),
        ("arlp.core.node", "import cryptography.x509\n", ["cryptography.x509"]),
        ("arlp.core.node", "from arlp.clock import Clock\n", ["arlp.clock.Clock"]),
        ("arlp.core.node", "from arlp import events, jsonl\n", ["arlp.events", "arlp.jsonl"]),
        ("arlp.core.node", "import arlp.crypto.keys\n", ["arlp.crypto.keys"]),
        ("arlp.core.node", "from arlp import ROOT, names\n", ["arlp.ROOT"]),
        ("arlp.core.node", "from arlp import in_the_lab\n", ["arlp.in_the_lab"]),
        ("arlp.core.node", "from .. import in_the_lab\n", ["arlp.in_the_lab"]),
        ("arlp.core.node", "import arlp\n", ["arlp"]),
        # Threads, processes and a clock come with it
        ("arlp.core.node", "from arlp.guard import Guard\n", ["arlp.guard.Guard"]),
        ("arlp.core.node", "from arlp.crypto import sign, tokens\n", ["arlp.crypto.tokens"]),
        ("arlp.core.node", "import arlp.crypto\n", ["arlp.crypto"]),
        ("arlp.core.node", "from . import log\nfrom .settings import Settings\n", []),
        ("arlp.crypto.pki", "from arlp import in_the_lab\n", []),
        ("arlp.core.node", "from arlp.crypto import pki\n", ["arlp.crypto.pki"]),
        ("arlp.core.node", "from arlp.crypto.sign import verify\n", []),
        ("arlp.core.node", "import datetime, subprocess\n", ["datetime", "subprocess"]),
        (
            "arlp.core.node",  # every name that the rule of layer 3 in Section 5.2 forbids
            "import asyncio, socket, ssl, threading, time, datetime, os, pathlib, random\n",
            [
                "asyncio",
                "socket",
                "ssl",
                "threading",
                "time",
                "datetime",
                "os",
                "pathlib",
                "random",
            ],
        ),
        ("arlp.core.node", "import io, enum, collections.abc\n", ["io"]),
        ("arlp.core.node", "from arlp.wire import records\nfrom arlp import names\n", []),
        ("arlp.session.fsm", "import mcp, httpx\n", ["mcp"]),
        ("arlp.session.fsm", "import jwt\n", ["jwt"]),
        ("arlp.gateway.app", "import jwt, typer\n", ["typer"]),
        # Only the lab commands of the program may wait with an import, and only for the lab
        (
            "arlp.gateway.app",
            "def run():\n    from arlp.lab import switches\n",
            ["arlp.lab.switches"],
        ),
        ("arlp.cli", "def lab():\n    from arlp.checks import p0\n", ["arlp.checks.p0"]),
        ("arlp.names", "import yaml\n", ["yaml"]),
        *(
            (
                f"arlp.{name}",
                "import cryptography\nfrom arlp.crypto import keys\n",
                ["cryptography", "arlp.crypto.keys"],
            )
            for name in ("names", "clock", "events", "jsonl", "guard")
        ),
        ("arlp.guard", "import asyncio\nfrom arlp.clock import Clock\n", []),
        ("arlp.guard", "import arlp.clockwork\n", ["arlp.clockwork"]),
        ("arlp.gateway.run", "import importlib\n", []),
        ("arlp.gateway.app", "import importlib\n", ["importlib"]),
        ("arlp.config", "from importlib import import_module\n", ["importlib.import_module"]),
        ("arlp.gateway.run", "import runpy, pkgutil\n__import__('arlp.lab.switches')\n", []),
        ("arlp.gateway.app", "from pkgutil import resolve_name\n", ["pkgutil.resolve_name"]),
        ("arlp.gateway.app", "import runpy\n", ["runpy"]),
        # A module can also be taken out of another one that has imported it
        (
            "arlp.gateway.app",
            "from builtins import __import__ as load\n",
            ["builtins.__import__"],
        ),
        ("arlp.gateway.app", "from pyclbr import importlib as i\n", ["pyclbr.importlib"]),
        ("arlp.gateway.app", "import pyclbr as p\np.importlib\n", ["pyclbr.importlib"]),
        ("arlp.gateway.app", "import inspect\ninspect.importlib.util\n", ["inspect.importlib"]),
        ("arlp.gateway.run", "from pyclbr import importlib\n", []),
        ("arlp.gateway.app", "from contextlib import os\n", []),
        ("arlp.core.node", "from typing import sys\n", ["typing.sys"]),
        ("arlp.core.node", "from arlp.names import time\n", ["arlp.names.time"]),
        ("arlp.core.node", "import contextlib as c\nc.os.environ\n", ["contextlib.os"]),
        (
            "arlp.core.node",
            "import collections.abc\ncollections.abc.sys\n",
            ["collections.abc.sys"],
        ),
        # And everything of arlp can be reached through arlp itself
        ("arlp.core.node", "import arlp.names\narlp.in_the_lab()\n", ["arlp.in_the_lab"]),
        ("arlp.core.node", "import arlp.names\narlp.ROOT.exists()\n", ["arlp.ROOT"]),
        ("arlp.core.node", "import arlp.names\narlp.clock.Clock()\n", ["arlp.clock"]),
        ("arlp.core.node", "import arlp.names\narlp.names.check_name('a')\n", []),
        ("arlp.core.node", "from arlp import names\nnames.time.time()\n", ["arlp.names.time"]),
        ("arlp.session.fsm", "import arlp.names\narlp.lab.switches\n", ["arlp.lab"]),
        ("arlp.gateway.app", "from importlib import util\n", ["importlib.util"]),
        ("arlp.core.node", "from collections import abc\nabc.sys\n", ["collections.abc.sys"]),
        ("arlp.gateway.app", "from .run import importlib\n", ["arlp.gateway.run.importlib"]),
        ("arlp.core.node", "from arlp.names import *\n", ["arlp.names.*"]),
        ("arlp.core.node", "from arlp.crypto.sign import keys\n", ["arlp.crypto.sign.keys"]),
        (
            "arlp.core.node",
            "from arlp.crypto.sign import cryptography\n",
            ["arlp.crypto.sign.cryptography"],
        ),
        ("arlp.core.node", "import typing, enum\ntyping.cast(int, 5)\nenum.auto()\n", []),
        ("arlp.core.node", "from bisect import bisect\nreport.time\n", []),
        ("arlp.gateway.app", "__import__('arlp.lab.switches')\n", ["__import__"]),
        ("arlp.gateway.app", "import builtins\nbuiltins.__import__('x')\n", ["__import__"]),
        ("arlp.core.node", "time = __import__('time')\n", ["__import__"]),
        ("arlp.lab.gen", "import runpy\n__import__('arlp.lab.switches')\n", []),
        ("arlp.http.listener", "from arlp import gateway\n", ["arlp.gateway"]),
        ("arlp.utils", "import re\n", ["arlp.utils has no layer"]),
    ],
)
def test_the_exceptions_and_the_other_ways_to_write_an_import(module, text, found):
    assert forbidden(module, text) == found
