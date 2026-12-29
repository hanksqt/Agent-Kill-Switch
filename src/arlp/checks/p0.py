"""Phase 0: the laptop is ready, the outside tools are here, and private files stay private.

Copied from Agent-Border-Router src/abr/checks/p0.py, commit 1e014c5. Changed: names and addresses
of this lab, one tool instead of two, every route in every table counts, a newer Java, packages
that nobody asked for are noticed, and the items source, git.remote and node are new.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import platform
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from socket import create_connection, create_server

from arlp import ROOT
from arlp.checks.common import find, sh
from arlp.checks.report import Check

LAB = "arlp"
LAB_NETWORK = "arlp-mgmt"
LAB_SUBNET = "172.20.50.0/24"
SESSION_PORT = 61180
CONTAINERLAB = "0.83.0"
UV = "0.14.0"
PYTHON = "3.14.11"
REPO = "hanksqt/Agent-Kill-Switch"
SOURCE = Path.home() / "code/Agent-Border-Router"  # Section 5.6 copies from there
SOURCE_COMMIT = "1e014c5"
SKILLS = (
    "spec-to-tickets executing-plans test-first ponytail bug-hunt diff-review "
    "receiving-code-review prove-it-works security-scan code-architecture app-security-review "
    "dataviz humanizer session-handoff caveman-compress plan-grill explain-codebase "
    "interview-prep technical-resume-builder linkedin-post-writer llm-wiki"
).split()


def other_labs(labels: Iterable[str]) -> list[str]:
    return sorted({name for name in labels if name} - {LAB})


def foreign_users(networks: Mapping[str, Iterable[str]], subnet: str) -> list[str]:
    """Names of the networks, except our own, that overlap the subnet."""
    wanted = ipaddress.ip_network(subnet)
    return sorted(
        name
        for name, subnets in networks.items()
        if name != LAB_NETWORK and any(wanted.overlaps(ipaddress.ip_network(s)) for s in subnets)
    )


def routes(text: str) -> dict[str, list[str]]:
    """Which networks lie behind each device, from the JSON of `ip route`."""
    found: dict[str, list[str]] = {}
    for route in json.loads(text):
        # Some VPNs split their default route in two, to get in front of the one that is there
        if route["dst"] != "default" and ipaddress.ip_network(route["dst"]).prefixlen > 1:
            found.setdefault(f"route via {route.get('dev', 'no device')}", []).append(route["dst"])
    return found


def outside(range_text: str, port: int) -> bool:
    low, high = (int(n) for n in range_text.split())
    return not low <= port <= high


def lua_version(text: str) -> str:
    return find(r"(?:\+|with )Lua (\d[\d.]*\d)", text)


def cpus() -> tuple[bool, str]:
    n = os.cpu_count() or 0
    return n >= 4, f"{n} logical CPUs (need >= 4)"


def memory() -> tuple[bool, str]:
    text = Path("/proc/meminfo").read_text()
    total, free = (
        int(find(rf"^{key}:\s*(\d+)", text)) / 2**20 for key in ("MemTotal", "MemAvailable")
    )
    return free >= 5, f"{total:.1f} GiB, {free:.1f} GiB available (need >= 5)"


def kernel() -> tuple[bool, str]:
    release = platform.release()
    found = bool(sh("modinfo", "-n", "sch_netem"))
    return found, f"{release} {'with' if found else 'WITHOUT'} sch_netem"


def docker() -> tuple[bool, str]:
    version = sh("docker", "version", "--format", "{{.Server.Version}}")
    if not version:
        return False, "no Docker server answers"
    system = sh("docker", "info", "--format", "{{.OperatingSystem}}")
    if not system:
        return False, f"{version}, docker info gives no answer"
    if "Docker Desktop" in system:
        return False, f"{version}, Docker Desktop, need Docker Engine inside WSL"
    return True, f"{version}, native engine"


def containerlab() -> tuple[bool, str]:
    version = find(r"version:\s*(\S+)", sh("containerlab", "version"))
    if version != CONTAINERLAB:
        return False, f"found {version or 'none'}, need {CONTAINERLAB}"
    member = "clab_admins" in sh("id", "-nG").split()
    return member, f"{version}, user {'in' if member else 'NOT in'} clab_admins"


def labs() -> tuple[bool, str]:
    running = sh("docker", "ps", "--format", '{{.Label "containerlab"}}', failed="?")
    if running == "?":
        return False, "not known, docker ps gives no answer"
    names = other_labs(running.splitlines())
    if names:
        return False, f"stop these from their own repos first: {' '.join(names)}"
    return True, "no other containerlab lab is running"


def subnet() -> tuple[bool, str]:
    ids = sh("docker", "network", "ls", "-q").split()
    bridges = sh("docker", "network", "inspect", *ids)
    # Without `table all`, ip shows only the main table, and some VPNs have one of their own
    reachable = sh("ip", "-4", "-j", "route", "show", "table", "all")
    if not bridges or not reachable:
        return False, f"{LAB_SUBNET}: not known, docker network or ip route gives no answer"
    networks = routes(reachable)
    for net in json.loads(bridges):
        if net["Name"] == LAB_NETWORK:  # the route to our own bridge is no foreign one
            options = net.get("Options") or {}
            bridge = options.get("com.docker.network.bridge.name", f"br-{net['Id'][:12]}")
            networks.pop(f"route via {bridge}", None)
        pools = net["IPAM"]["Config"] or []
        networks[net["Name"]] = [pool["Subnet"] for pool in pools if "Subnet" in pool]
    users = foreign_users(networks, LAB_SUBNET)
    return not users, f"{LAB_SUBNET} is {'used by ' + ', '.join(users) if users else 'free'}"


def loopback() -> tuple[bool, str]:
    """The programs of the local lab have addresses like these and connect to each other."""
    one, other = "127.1.1.2", "127.3.8.2"
    with create_server((one, 0)) as server:
        create_connection(server.getsockname(), 5, (other, 0)).close()
    return True, f"{one} and {other} can be bound"


def port() -> tuple[bool, str]:
    text = Path("/proc/sys/net/ipv4/ip_local_port_range").read_text()
    ok = outside(text, SESSION_PORT)
    where = f"ip_local_port_range {' '.join(text.split())}"
    return ok, f"{SESSION_PORT} is {'outside' if ok else 'INSIDE'} {where}"


def tshark() -> tuple[bool, str]:
    text = sh("tshark", "--version")
    version = find(r"^TShark \(Wireshark\) (\d+\.\d+\.\d+)", text)
    if not version:
        return False, "not found: sudo apt-get install -y tshark"
    if not lua_version(text):
        return False, f"{version} was built without Lua"
    if os.geteuid() == 0:  # TShark silently ignores Lua scripts for root
        return False, f"{version} with Lua, but the user is root"
    return True, f"{version} with Lua, user is not root"


def java() -> tuple[bool, str]:
    major = find(r"^\S+ (\d+)", sh("java", "--version"))
    if not major:
        return False, "not found: sudo apt-get install -y default-jre-headless"
    if int(major) < 21:  # TLC would be content with 11, but Keycloak in Phase 12 is not
        return False, f"{major}, need 21 or newer"
    return True, major


def kramdown() -> tuple[bool, str]:
    version = find(r"kramdown-rfc (\S+)", sh("kramdown-rfc", "--version"))
    return bool(version), version or "not found: sudo apt-get install -y ruby-kramdown-rfc2629"


def tools() -> tuple[bool, str]:
    pins = dict(re.findall(r"^(\w+)=(\S+)$", (ROOT / "scripts/fetch-tools.sh").read_text(), re.M))
    jar = ROOT / "vendor/tla2tools.jar"
    if not jar.exists():
        return False, "run make tools-tla"
    if hashlib.sha256(jar.read_bytes()).hexdigest() != pins["TLA_SHA256"]:
        return False, f"{jar.name} differs from the pin, run make tools-tla"
    return True, f"tla2tools {pins['TLA_VERSION']} in vendor/, checksum matches"


def python() -> tuple[bool, str]:
    uv, version = find(r"^uv (\S+)", sh("uv", "--version")), platform.python_version()
    command = ("uv", "sync", "--locked", "--all-extras", "--check")
    # As after make setup, or with the tools for the draft on top. Any other package is one too many
    clean = any(sh(*command, *more, failed="?") != "?" for more in ((), ("--group", "draft")))
    found = ", ".join(
        f"{name} {there or 'none'}{'' if there == wanted else f' (need {wanted})'}"
        for name, there, wanted in (("uv", uv, UV), ("Python", version, PYTHON))
    )
    return (
        uv == UV and version == PYTHON and clean,
        f"{found}, uv sync {'clean' if clean else 'NOT clean, run make setup'}",
    )


def source() -> tuple[bool, str]:
    kind = sh("git", "-C", str(SOURCE), "cat-file", "-t", SOURCE_COMMIT)
    there = kind == "commit"
    return there, f"{SOURCE.name} has {'' if there else 'NO '}commit {SOURCE_COMMIT}"


def remote() -> tuple[bool, str]:
    """A phase is built on a branch of its own, which has to grow from main."""
    url = sh("git", "remote", "get-url", "origin")
    # The address of another host is not shown, because a password can be in it
    github = r"^(?:\w+://)?(?:[^@/]+@)?github\.com[:/](.+?)(?:\.git)?$"
    origin = find(github, url) or ("not on GitHub" if url else "missing")
    branch = sh("git", "branch", "--show-current")
    published = bool(sh("git", "rev-parse", "--verify", "origin/main"))
    # git merge-base prints a commit only if the two have a common past
    grown = bool(sh("git", "merge-base", "origin/main" if published else "main", "HEAD"))
    where = f"branch {branch}" if branch else "no branch"
    if not grown:
        where += f", NOT grown from {'the main of GitHub' if published else 'main'}"
    elif branch != "main":
        where += ", grown from main"
    return origin == REPO and grown and bool(branch), f"origin is {origin}, {where}"


def ignored_by_us(*paths: str) -> set[str]:
    """The paths that .gitignore keeps out. A setting of this laptop would not help others, and a
    pattern that begins with ! lets a path in again. With --no-index, a file that is tracked by
    mistake counts too."""
    lines = sh("git", "check-ignore", "-v", "--no-index", *paths)
    return set(re.findall(r"^\.gitignore:\d+:[^!].*\t(.+)$", lines, re.M))


def claude_md() -> tuple[bool, str]:
    ignored = bool(ignored_by_us("CLAUDE.md"))
    says = f"CLAUDE.md is {'ignored' if ignored else 'NOT ignored'}"
    # Without --full-history, git leaves out one side of a merge if nothing of it is left
    log = ("git", "log", "--all", "--full-history", "--oneline", "--", "CLAUDE.md")
    found = {sh(*log, failed="?"), sh("git", "ls-files", "CLAUDE.md", failed="?")}
    if found - {"", "?"}:
        return False, f"{says} and TRACKED"
    if "?" in found or sh("git", "rev-parse", "--is-shallow-repository") != "false":
        return False, f"{says}, not known whether it was tracked, git does not show all commits"
    return ignored, f"{says} and not tracked"


def private() -> tuple[bool, str]:
    paths = (".secrets/x", "run/x", "runs/x", "vendor/x")
    ignored = ignored_by_us(*paths)
    missing = [p for p in paths if p not in ignored]
    if missing:
        return False, f"{' '.join(missing)} NOT ignored"
    return True, f"{', '.join(paths[:-1])} and {paths[-1]} are ignored"


def node() -> tuple[None, str]:
    have = {name: sh(name, "--version").removeprefix("v") or "MISSING" for name in ("node", "npm")}
    return None, f"{have['node']}, npm {have['npm']}, needed in Phase 12"


def skills() -> tuple[None, str]:
    home = Path.home() / ".claude"
    found = {
        path.parent.name
        for folder in (home / "skills", home / "plugins/synced")
        for path in folder.rglob("SKILL.md")
        if not any(part.startswith(".") for part in path.relative_to(folder).parts)  # deleted ones
    }
    missing = [name for name in SKILLS if name not in found]
    return None, (
        f"{len(SKILLS) - len(missing)} of the skills of Section 0.2 found, "
        f"missing: {' '.join(missing) or 'none'}"
    )


CHECKS: list[Check] = [
    ("machine.cpus", cpus),
    ("machine.memory", memory),
    ("kernel", kernel),
    ("docker", docker),
    ("containerlab", containerlab),
    ("labs.other", labs),
    ("subnet", subnet),
    ("loopback", loopback),
    ("port", port),
    ("tshark", tshark),
    ("java", java),
    ("kramdown-rfc", kramdown),
    ("tools", tools),
    ("python", python),
    ("source", source),
    ("git.remote", remote),
    ("git.claude_md", claude_md),
    ("git.private", private),
    ("node", node),
    ("skills", skills),
]
