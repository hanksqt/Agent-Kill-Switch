"""Every line of the preflight check on a good laptop, and on one where just that line is wrong.

Copied from Agent-Border-Router tests/unit/test_p0.py, commit 1e014c5. Changed: addresses, and
everything behind the TShark versions is new.
"""

import ipaddress
import json
import os
import re
import socket
import subprocess
from pathlib import Path

import pytest

from arlp.checks import p0
from arlp.checks.report import run_checks

SUBNET = "172.20.50.0/24"


def test_our_own_lab_is_not_another_lab():
    assert p0.other_labs(["arlp", "arlp", ""]) == []
    assert p0.other_labs(["arlp", "abr", "abr", "sdwan"]) == ["abr", "sdwan"]


@pytest.mark.parametrize(
    ("networks", "users"),
    [
        ({"bridge": ["172.17.0.0/16"]}, []),
        ({"arlp-mgmt": ["172.20.50.0/24"]}, []),  # our own lab is up
        ({"other": ["172.20.0.0/16"]}, ["other"]),
        ({"b": ["172.20.50.128/25"], "a": ["172.20.50.0/24"]}, ["a", "b"]),
        ({"v6": ["fd00::/64"], "none": []}, []),
    ],
)
def test_the_lab_subnet_is_taken_only_by_foreign_networks(networks, users):
    assert p0.foreign_users(networks, SUBNET) == users


@pytest.mark.parametrize(
    ("text", "ok"), [("32768\t60999\n", True), ("32768 61180", False), ("61180 61200", False)]
)
def test_the_session_port_must_lie_outside_the_range_for_outgoing_ports(text, ok):
    assert p0.outside(text, 61180) is ok


@pytest.mark.parametrize(
    ("text", "version"),
    [
        ("  +Lua 5.4.8                   +Zstandard 1.5.7", "5.4.8"),
        ("with libpcap, with Lua 5.4.6, with GnuTLS 3.8.3", "5.4.6"),
        (" Without:\n  -Lua", ""),
        ("with libpcap, without Lua, with GnuTLS 3.8.3", ""),
    ],
)
def test_lua_support_is_read_from_both_styles_of_tshark_version_text(text, version):
    assert p0.lua_version(text) == version


BRIDGES = [
    {"Name": "bridge", "IPAM": {"Config": [{"Subnet": "172.17.0.0/16"}]}},
    {"Name": "none", "IPAM": {"Config": None}},
    {"Name": "odd", "IPAM": {"Config": [{"Gateway": "10.0.0.1"}]}},
]
ROUTES = [{"dst": "default", "dev": "eth0"}, {"dst": "172.17.0.0/16", "dev": "docker0"}]
LAPTOP = {
    "modinfo -n sch_netem": "/lib/modules/sch_netem.ko",
    "docker version --format {{.Server.Version}}": "29.10.2",
    "docker info --format {{.OperatingSystem}}": "Ubuntu 26.04 LTS",
    'docker ps --format {{.Label "containerlab"}}': "arlp\n\narlp",
    "docker network ls -q": "1a\n2b",
    "docker network inspect 1a 2b": json.dumps(BRIDGES),
    "ip -4 -j route show table all": json.dumps(ROUTES),
    "containerlab version": "version: 0.83.0\n",
    "id -nG": "me docker clab_admins",
    "tshark --version": "TShark (Wireshark) 4.6.4.\n  +Lua 5.4.8\n",
    "java --version": "openjdk 25 2025-09-16",
    "kramdown-rfc --version": "kramdown-rfc 1.7.31",
    "uv --version": "uv 0.14.0",
    "uv sync --locked --all-extras --check": "",
    f"git -C {p0.SOURCE} cat-file -t 1e014c5": "commit",
    "git check-ignore -v --no-index CLAUDE.md": ".gitignore:2:CLAUDE.md\tCLAUDE.md",
    "git log --all --full-history --oneline -- CLAUDE.md": "",
    "git ls-files CLAUDE.md": "",
    "git rev-parse --is-shallow-repository": "false",
    "git check-ignore -v --no-index .secrets/x run/x runs/x vendor/x": (
        ".gitignore:3:.secrets/\t.secrets/x\n.gitignore:5:/run/\trun/x\n"
        ".gitignore:6:/runs/\truns/x\n.gitignore:7:/vendor/\tvendor/x"
    ),
    "node --version": "v26.15.1",
}


@pytest.fixture
def laptop(monkeypatch):
    """What the commands of a good laptop say. A command that is not in it is missing or fails."""
    said = dict(LAPTOP)
    monkeypatch.setattr(p0, "sh", lambda *argv, failed="": said.get(" ".join(argv), failed))
    return said


def vpn(*networks, **more):
    return json.dumps([*ROUTES, *({"dst": net, "dev": "tun0", **more} for net in networks)])


@pytest.mark.parametrize(
    ("check", "good", "command", "says", "bad"),
    [
        (p0.kernel, "with sch_netem", "modinfo -n sch_netem", "", "WITHOUT sch_netem"),
        (p0.docker, "29.10.2, native", "docker version", "", "no Docker server"),
        (p0.docker, "29.10.2, native", "docker info", "Docker Desktop", "need Docker Engine"),
        (p0.docker, "29.10.2, native", "docker info", "", "docker info gives no answer"),
        (p0.containerlab, "0.83.0, user in", "id -nG", "me docker", "user NOT in clab_admins"),
        (p0.containerlab, "0.83.0", "containerlab", "version: 0.84.0", "found 0.84.0, need 0.83.0"),
        (p0.containerlab, "0.83.0", "containerlab", "", "found none"),
        (
            p0.labs,
            "no other",
            "docker ps",
            "arlp\nabr",
            "stop these from their own repos first: abr",
        ),
        (p0.subnet, "is free", "ip -4", vpn("172.16.0.0/12", "192.168.0.0/16"), "route via tun0"),
        # strongSwan has a routing table of its own, and only `table all` shows it
        (p0.subnet, "is free", "ip -4", vpn("172.16.0.0/12", table="220"), "route via tun0"),
        (p0.subnet, "is free", "ip -4", '[{"type": "blackhole", "dst": "172.20.0.0/16"}]', "used"),
        # A network of Docker may have no route on this machine, ipvlan for example
        (
            p0.subnet,
            "is free",
            "docker network inspect",
            json.dumps(
                [*BRIDGES, {"Name": "corp", "IPAM": {"Config": [{"Subnet": "172.20.0.0/16"}]}}]
            ),
            "is used by corp",
        ),
        (p0.subnet, "is free", "ip -4", "", "not known"),
        (p0.subnet, "is free", "docker network ls", "", "not known"),
        (p0.subnet, "is free", "docker network inspect", "", "not known"),
        (p0.tshark, "4.6.4 with Lua, user is not", "tshark", "", "sudo apt-get install -y tshark"),
        (p0.tshark, "4.6.4", "tshark", "TShark (Wireshark) 4.6.4.\n -Lua", "built without Lua"),
        (p0.java, "25", "java", "", "sudo apt-get install -y default-jre-headless"),
        (p0.java, "25", "java", "openjdk 20.0.2 2023-07-18", "20, need 21 or newer"),
        (p0.kramdown, "1.7.31", "kramdown-rfc", "", "ruby-kramdown-rfc2629"),
        (p0.source, "has commit 1e014c5", "git -C", "", "has NO commit 1e014c5"),
        (
            p0.claude_md,
            "ignored and not tracked",
            "git check-ignore -v --no-index",
            "",
            "NOT ignored",
        ),
        (
            p0.claude_md,
            "ignored and not tracked",
            "git check-ignore -v --no-index",
            ".gitignore:9:!CLAUDE.md\tCLAUDE.md",  # git names the pattern that decided
            "NOT ignored",
        ),
        (p0.claude_md, "not tracked", "git ls-files CLAUDE.md", "CLAUDE.md", "and TRACKED"),
        (p0.claude_md, "not tracked", "git log --all --full-history", "1a x", "TRACKED"),
        (p0.claude_md, "not tracked", "git log --all --full-history", None, "not known whether"),
        (p0.claude_md, "not tracked", "git ls-files CLAUDE.md", None, "not known whether"),
        # A clone with --depth 1 has only the newest commit
        (p0.claude_md, "not tracked", "git rev-parse --is-sh", "true", "not known whether"),
        (p0.claude_md, "not tracked", "git rev-parse --is-sh", None, "not known whether"),
        (
            p0.private,
            "and vendor/x are",
            "git check-ignore -v --no-index .s",
            ".gitignore:3:.secrets/\t.secrets/x\n.git/info/exclude:7:run\trun/x\n"
            ".gitignore:6:/runs/\truns/x",
            "run/x vendor/x NOT ign",
        ),
        (
            p0.private,
            "and vendor/x are",
            "git check-ignore -v --no-index .s",
            ".gitignore:3:.secrets/\t.secrets/x\n.gitignore:5:/run/\trun/x\n"
            ".gitignore:7:/vendor/\tvendor/x",
            "runs/x NOT ign",
        ),
    ],
)
def test_one_wrong_answer_fails_its_line(laptop, monkeypatch, check, good, command, says, bad):
    monkeypatch.setattr(p0.os, "geteuid", lambda: 1000)
    verdict, line = check()
    assert verdict, line
    assert good in line
    command = next((known for known in laptop if known.startswith(command)), command)
    if says is None:
        del laptop[command]  # it fails, and that is another thing than an answer with no text
    else:
        laptop[command] = says
    verdict, line = check()
    assert not verdict, line
    assert bad in line


def test_a_default_route_in_two_halves_is_a_default_route(laptop):
    """This is how OpenVPN gets in front of the one that is there."""
    everything = ipaddress.ip_network("0.0.0.0/0")
    halves = [route for half in everything.subnets() for route in json.loads(vpn(str(half)))]
    laptop["ip -4 -j route show table all"] = json.dumps(halves)
    assert p0.subnet() == (True, f"{SUBNET} is free")
    quarter = str(list(everything.subnets(2))[2])
    for network in ("172.16.0.0/12", quarter):
        laptop["ip -4 -j route show table all"] = json.dumps([*halves, *json.loads(vpn(network))])
        assert p0.subnet() == (False, f"{SUBNET} is used by route via tun0")


@pytest.mark.parametrize(
    ("more", "device"),
    [
        ({"Id": "1a2b3c4d5e6f7a8b9c"}, "br-1a2b3c4d5e6f"),
        ({"Id": "1a2b", "Options": {"com.docker.network.bridge.name": "lab"}}, "lab"),
    ],
)
def test_our_own_bridge_is_no_foreign_route_but_a_vpn_next_to_it_is(laptop, more, device):
    ours = {"Name": "arlp-mgmt", "IPAM": {"Config": [{"Subnet": SUBNET}]}, **more}
    laptop["docker network inspect 1a 2b"] = json.dumps([*BRIDGES, ours])
    bridge = {"dst": SUBNET, "dev": device}
    bridge = [bridge, {"type": "local", "dst": "172.20.50.1", "dev": device, "table": "local"}]
    laptop["ip -4 -j route show table all"] = json.dumps([*ROUTES, *bridge])
    assert p0.subnet() == (True, f"{SUBNET} is free")
    tunnel = {"dst": "172.20.50.0/25", "dev": "tun0"}
    laptop["ip -4 -j route show table all"] = json.dumps([*ROUTES, *bridge, tunnel])
    assert p0.subnet() == (False, f"{SUBNET} is used by route via tun0")
    laptop["ip -4 -j route show table all"] = json.dumps(ROUTES)  # its bridge is down
    assert p0.subnet() == (True, f"{SUBNET} is free")


def test_without_docker_nobody_knows_whether_another_lab_runs(laptop):
    laptop['docker ps --format {{.Label "containerlab"}}'] = ""
    assert p0.labs() == (True, "no other containerlab lab is running")  # no container at all
    del laptop['docker ps --format {{.Label "containerlab"}}']
    assert p0.labs() == (False, "not known, docker ps gives no answer")


def test_the_loopback_line_needs_a_real_connection(monkeypatch):
    ends = []

    def connect(address, timeout, source):
        connection = socket.create_connection(address, timeout, source)
        ends.append((connection.getsockname()[0], connection.getpeername()[0]))
        return connection

    monkeypatch.setattr(p0, "create_connection", connect)
    assert p0.loopback() == (True, "127.1.1.2 and 127.3.8.2 can be bound")
    assert ends == [("127.3.8.2", "127.1.1.2")]


def test_a_laptop_without_a_working_loopback_fails_its_line(monkeypatch, capsys):
    """Both addresses can be bound while the interface is down."""

    def connect(*_):
        raise OSError(101, "Network is unreachable")

    monkeypatch.setattr(p0, "create_connection", connect)
    assert run_checks("p0", [("loopback", p0.loopback)]) == 1
    assert "FAIL loopback: OSError: [Errno 101] Network is unreachable" in capsys.readouterr().out


def test_a_small_laptop_or_root_fails_its_line(laptop, monkeypatch):
    monkeypatch.setattr(p0.os, "geteuid", lambda: 0)
    assert p0.tshark() == (False, "4.6.4 with Lua, but the user is root")
    for version, answer in (("20.0.2", (False, "20, need 21 or newer")), ("21.0.9", (True, "21"))):
        laptop["java --version"] = f"openjdk {version} 2025-10-21"
        assert p0.java() == answer
    for count, verdict in ((None, False), (3, False), (4, True)):
        monkeypatch.setattr(p0.os, "cpu_count", lambda count=count: count)
        assert p0.cpus()[0] is verdict
    for free, verdict in ((5 * 2**20 - 1, False), (5 * 2**20, True)):
        text = f"MemTotal:  12000000 kB\nMemFree: 1 kB\nMemAvailable:  {free} kB\n"
        monkeypatch.setattr(Path, "read_text", lambda _, text=text: text)
        assert p0.memory()[0] is verdict
    for ports, verdict in (
        ("32768\t60999\n", (True, "outside")),
        ("1024\t65535\n", (False, "INSIDE")),
    ):
        monkeypatch.setattr(Path, "read_text", lambda _, text=ports: text)
        where = f"ip_local_port_range {ports.replace('\t', ' ').strip()}"
        assert p0.port() == (verdict[0], f"61180 is {verdict[1]} {where}")


def test_the_lines_that_only_inform(laptop, tmp_path, monkeypatch):
    laptop["node --version"] = "v26.15.1"
    assert p0.node() == (None, "26.15.1, npm MISSING, needed in Phase 12")
    laptop["npm --version"] = "11.21.3"
    assert p0.node() == (None, "26.15.1, npm 11.21.3, needed in Phase 12")
    monkeypatch.setenv("HOME", str(tmp_path))
    folders = ("skills", "plugins/synced/x/skills")
    for number, name in enumerate(p0.SKILLS[:-1]):  # each of them is only in one of the two
        file = tmp_path / ".claude" / folders[number % 2] / name / "SKILL.md"
        file.parent.mkdir(parents=True)
        file.touch()
    known = "of the skills of Section 0.2 found, missing:"
    assert p0.skills() == (None, f"{len(p0.SKILLS) - 1} {known} {p0.SKILLS[-1]}")
    deleted = tmp_path / ".claude/skills/.trash/1-x" / p0.SKILLS[-1]
    deleted.mkdir(parents=True)
    (deleted / "SKILL.md").touch()
    assert p0.skills() == (None, f"{len(p0.SKILLS) - 1} {known} {p0.SKILLS[-1]}")
    (tmp_path / ".claude/skills" / p0.SKILLS[-1]).mkdir()
    (tmp_path / ".claude/skills" / p0.SKILLS[-1] / "SKILL.md").touch()
    assert p0.skills() == (None, f"{len(p0.SKILLS)} {known} none")


def test_a_tool_that_differs_from_its_pin_fails_its_line(tmp_path, monkeypatch):
    monkeypatch.setattr(p0, "ROOT", tmp_path)
    for folder in ("scripts", "vendor"):
        (tmp_path / folder).mkdir()
    sha256 = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"  # of hello
    (tmp_path / "scripts/fetch-tools.sh").write_text(f"TLA_VERSION=1.8.0\nTLA_SHA256={sha256}\n")
    assert p0.tools() == (False, "run make tools-tla")
    (tmp_path / "vendor/tla2tools.jar").write_text("hello")
    assert p0.tools() == (True, "tla2tools 1.8.0 in vendor/, checksum matches")
    (tmp_path / "vendor/tla2tools.jar").write_text("hello!")
    assert p0.tools() == (False, "tla2tools.jar differs from the pin, run make tools-tla")


@pytest.mark.parametrize(
    ("uv", "version", "group", "verdict", "line"),
    [
        ("0.14.0", "3.14.11", "", True, "uv 0.14.0, Python 3.14.11, uv sync clean"),
        ("0.14.0", "3.14.11", " --group draft", True, "uv 0.14.0, Python 3.14.11, uv sync clean"),
        (
            "0.13.9",
            "3.14.11",
            "",
            False,
            "uv 0.13.9 (need 0.14.0), Python 3.14.11, uv sync clean",
        ),
        (
            "0.14.0",
            "3.14.10",
            "",
            False,
            "uv 0.14.0, Python 3.14.10 (need 3.14.11), uv sync clean",
        ),
        # A package too few or too many, a lock file that does not fit, or no answer in a minute
        (
            "0.14.0",
            "3.14.11",
            None,
            False,
            "uv 0.14.0, Python 3.14.11, uv sync NOT clean, run make setup",
        ),
    ],
)
def test_the_python_line(laptop, monkeypatch, uv, version, group, verdict, line):
    # Without --locked or --check, uv would make a lock file or an environment that fits
    clean = "uv sync --locked --all-extras --check"
    del laptop[clean]
    laptop["uv --version"] = f"uv {uv}"
    if group is not None:
        laptop[clean + group] = ""
    monkeypatch.setattr(p0.platform, "python_version", lambda: version)
    assert p0.python() == (verdict, line)


@pytest.mark.parametrize(
    ("target", "commands"),
    [
        ("setup", ["uv sync --locked --all-extras"]),
        ("tools", ["scripts/fetch-tools.sh all"]),
        ("tools-tla", ["scripts/fetch-tools.sh tla"]),
        ("tools-mcp", ["scripts/fetch-tools.sh mcp"]),
        ("tools-keycloak", ["scripts/fetch-tools.sh keycloak"]),
        (
            "lint",
            [f"uv run --frozen {tool}" for tool in ("ruff check", "ruff format --check", "mypy")],
        ),
        ("test", ["uv run --frozen pytest -q"]),
        ("check-p7", ["uv run --frozen python -m arlp.checks p7"]),
        ("check-all", ["uv run --frozen python -m arlp.checks all"]),
    ],
)
def test_a_target_does_all_that_section_5_5_says(target, commands):
    """`make check-p1` and CI only see that `make lint` was content, not what it looked at."""
    env = {name: value for name, value in os.environ.items() if name[:4] != "MAKE"}
    done = subprocess.run(
        ["make", "-n", "--no-print-directory", target, "UV=uv"],
        cwd=p0.ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.splitlines() == commands


def test_no_target_of_the_makefile_writes_a_new_lock_file():
    makefile = re.sub(r"^#.*\n", "", (p0.ROOT / "Makefile").read_text(), flags=re.M)
    calls = re.findall(r"(?:\$\(UV\)|\buv) .*", makefile)
    assert "$(UV) run --frozen" in calls and "$(UV) sync --locked --all-extras" in calls
    for call in calls:
        assert call.startswith(("$(UV) run --frozen", "$(UV) sync --locked")), call


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for level in ("GLOBAL", "SYSTEM"):  # signing or a hook of the developer has no place here
        monkeypatch.setenv(f"GIT_CONFIG_{level}", "/dev/null")

    def git(*argv):
        subprocess.run(["git", "-C", tmp_path, *argv], check=True, capture_output=True)

    def commit(text):
        git("commit", "--allow-empty", "-m", text)

    git("init", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@corp.example")
    git("remote", "add", "origin", "https://github.com/hanksqt/Agent-Kill-Switch.git")
    commit("first")
    monkeypatch.setattr("arlp.checks.common.ROOT", tmp_path)
    return git, commit


def test_a_file_that_a_merged_branch_had_for_a_moment_is_in_the_history(repo, tmp_path):
    """By itself, git log leaves out one side of a merge if nothing of it is left in the end."""
    git, commit = repo
    (tmp_path / ".gitignore").write_text("CLAUDE.md\n")
    (tmp_path / "CLAUDE.md").write_text("private")
    git("add", ".gitignore")
    commit("ignore")
    assert p0.claude_md() == (True, "CLAUDE.md is ignored and not tracked")
    git("switch", "-c", "feat/phase-9")
    git("add", "-f", "CLAUDE.md")
    commit("work")
    git("rm", "--cached", "CLAUDE.md")
    commit("take it out again")
    git("switch", "main")
    git("merge", "--no-ff", "feat/phase-9", "-m", "merge")
    git("branch", "-D", "feat/phase-9")
    assert p0.claude_md() == (False, "CLAUDE.md is ignored and TRACKED")


OURS = "origin is hanksqt/Agent-Kill-Switch"


def test_a_branch_that_grows_from_main_belongs_to_the_repo(repo):
    git, commit = repo
    assert p0.remote() == (True, f"{OURS}, branch main")
    git("switch", "-c", "feat/phase-9")
    commit("work")
    assert p0.remote() == (True, f"{OURS}, branch feat/phase-9, grown from main")
    git("switch", "--detach")  # work on no branch is easy to lose
    assert p0.remote() == (False, f"{OURS}, no branch, grown from main")


def test_a_clone_that_never_had_a_main_of_its_own_knows_the_one_of_github(repo):
    git, commit = repo
    git("update-ref", "refs/remotes/origin/main", "main")
    git("switch", "-c", "feat/phase-9")
    git("branch", "-D", "main")
    assert p0.remote() == (True, f"{OURS}, branch feat/phase-9, grown from main")
    git("switch", "--orphan", "main")  # the same name, but another history
    commit("something else")
    assert p0.remote() == (False, f"{OURS}, branch main, NOT grown from the main of GitHub")


def test_another_origin_or_a_history_apart_from_main_does_not(repo):
    git, commit = repo
    git("switch", "--orphan", "elsewhere")
    commit("something else")
    assert p0.remote() == (False, f"{OURS}, branch elsewhere, NOT grown from main")
    git("switch", "main")
    git("remote", "set-url", "origin", "https://github.com/hanksqt/Agent-Border-Router.git")
    assert p0.remote() == (False, "origin is hanksqt/Agent-Border-Router, branch main")
    for address in (
        "https://me:secret@git.corp.example/x.git",
        "https://notgithub.com/hanksqt/Agent-Kill-Switch.git",
        "https://git.corp.example/github.com/hanksqt/Agent-Kill-Switch.git",
        "https://github.com.corp.example/hanksqt/Agent-Kill-Switch.git",
    ):
        git("remote", "set-url", "origin", address)
        assert p0.remote() == (False, "origin is not on GitHub, branch main")
    for address in (
        "git@github.com:hanksqt/Agent-Kill-Switch.git",
        "ssh://git@github.com/hanksqt/Agent-Kill-Switch.git",
        "https://me:secret@github.com/hanksqt/Agent-Kill-Switch",
    ):
        git("remote", "set-url", "origin", address)
        assert p0.remote() == (True, f"{OURS}, branch main")
    git("remote", "remove", "origin")
    assert p0.remote() == (False, "origin is missing, branch main")


def test_a_file_that_is_tracked_can_be_ignored_all_the_same(tmp_path, monkeypatch):
    """Without --no-index, git says nothing about the pattern for such a file."""
    monkeypatch.setattr("arlp.checks.common.ROOT", tmp_path)
    (tmp_path / ".gitignore").write_text("CLAUDE.md\n")
    (tmp_path / "CLAUDE.md").touch()
    for command in (["init", "-q"], ["add", "-f", "CLAUDE.md"]):
        subprocess.run(["git", *command], cwd=tmp_path, check=True)
    assert p0.claude_md() == (False, "CLAUDE.md is ignored and TRACKED")


def test_lines_that_the_spec_cannot_tell_apart_have_the_right_check():
    """The spec only has a value there, so these two could trade places."""
    checks = dict(p0.CHECKS)
    assert (checks["java"], checks["kramdown-rfc"]) == (p0.java, p0.kramdown)
