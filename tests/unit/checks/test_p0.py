"""The decisions of the preflight check that depend on more than one command's output."""

import subprocess

import pytest

from arlp.checks import p0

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
    ("text", "ok"), [("32768\t60999\n", True), ("1024 65535", False), ("61180 61200", False)]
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


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*argv):
        subprocess.run(["git", "-C", tmp_path, *argv], check=True, capture_output=True)

    def commit(text):
        name = ("-c", "user.name=t", "-c", "user.email=t@corp.example")
        git(*name, "commit", "--allow-empty", "-m", text)

    git("init", "-b", "main")
    git("remote", "add", "origin", "https://github.com/hanksqt/Agent-Kill-Switch.git")
    commit("first")
    monkeypatch.setattr("arlp.checks.common.ROOT", tmp_path)
    return git, commit


def test_a_branch_that_grows_from_main_belongs_to_the_repo(repo):
    git, commit = repo
    assert p0.remote() == (True, "origin is hanksqt/Agent-Kill-Switch, branch main")
    git("switch", "-c", "feat/phase-9")
    commit("work")
    assert p0.remote()[0]


def test_another_origin_or_a_history_apart_from_main_does_not(repo):
    git, commit = repo
    git("switch", "--orphan", "elsewhere")
    commit("something else")
    assert p0.remote() == (False, "origin is hanksqt/Agent-Kill-Switch, not grown from branch main")
    git("switch", "main")
    git("remote", "set-url", "origin", "https://github.com/hanksqt/Agent-Border-Router.git")
    assert p0.remote() == (False, "origin is hanksqt/Agent-Border-Router, branch main")
