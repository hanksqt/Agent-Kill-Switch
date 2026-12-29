"""The download script with files on this disk. What differs from its pin is never used."""

import hashlib
import os
import re
import subprocess
import zipfile

import pytest

from arlp import ROOT

JAR = b"the TLA+ tools"
SCRIPT = (ROOT / "scripts/fetch-tools.sh").read_text()
PINS = dict(re.findall(r"^([A-Z]\w+)=(\S+)$", SCRIPT, re.M))
SERVER = "vendor/python-sdk/server.py"
SETUP = "vendor/keycloak-26.8.4/bin/kc.sh"


def sha256(octets):
    return hashlib.sha256(octets).hexdigest()


def package(file, name, octets):
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr(name, octets)
    return file


def git(folder, *argv):
    done = subprocess.run(["git", "-C", folder, *argv], capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repo with the script. The addresses and the checksums are ours, and so is npm."""
    for level in ("GLOBAL", "SYSTEM"):  # signing or a hook of the developer has no place here
        monkeypatch.setenv(f"GIT_CONFIG_{level}", "/dev/null")
    sdk = tmp_path / "sdk"
    sdk.mkdir()
    git(sdk, "init", "-q", "-b", "main")
    git(sdk, "config", "user.name", "t")
    git(sdk, "config", "user.email", "t@corp.example")
    (sdk / "server.py").write_text("everything")
    git(sdk, "add", "server.py")
    git(sdk, "commit", "-q", "-m", "v2.4.1")
    vsix = package(tmp_path / "package.vsix", "extension/tools/tla2tools.jar", JAR)
    keycloak = package(tmp_path / "keycloak.zip", "keycloak-26.8.4/bin/kc.sh", b"start")
    script = SCRIPT
    for name, value in {
        "TLA_URL": vsix.as_uri(),
        "TLA_VSIX_SHA256": sha256(vsix.read_bytes()),
        "TLA_SHA256": sha256(JAR),
        "KEYCLOAK_URL": keycloak.as_uri(),
        "KEYCLOAK_SHA256": sha256(keycloak.read_bytes()),
        "MCP_URL": sdk.as_uri(),
        "MCP_COMMIT": git(sdk, "rev-parse", "HEAD"),
    }.items():
        script, found = re.subn(rf"^{name}=.*$", f"{name}={value}", script, flags=re.M)
        assert found == 1, name
    for folder in ("scripts", "bin", "interop/mcp-conformance"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "scripts/fetch-tools.sh").write_text(script)
    (tmp_path / "interop/mcp-conformance/package-lock.json").write_text("{}")
    (tmp_path / "bin/npm").write_text(f'#!/bin/sh\necho "$*" >> {tmp_path}/npm.txt\n')
    (tmp_path / "bin/npm").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    return tmp_path


def fetch(repo, tool="tla"):
    script = repo / "scripts/fetch-tools.sh"
    return subprocess.run(["bash", script, tool], capture_output=True, text=True)


def pin(repo, name, value):
    script = repo / "scripts/fetch-tools.sh"
    script.write_text(re.sub(rf"^{name}=.*$", f"{name}={value}", script.read_text(), flags=re.M))


def vendor(repo):
    files = (path for path in (repo / "vendor").rglob("*") if path.is_file())
    return sorted(str(path.relative_to(repo / "vendor")) for path in files)


def test_every_pin_is_the_one_of_the_spec():
    spec = (ROOT / "PROJECT_SPEC.md").read_text()
    pinned = spec[spec.index("### 5.3 ") : spec.index("### 5.4 ")]
    values = {
        name: re.sub(r"\$(\w+)", lambda other: PINS[other[1]], value)
        for name, value in PINS.items()
        if name not in {"MCP_URL", "KEYCLOAK_URL"}  # it only says whose repos they are
    }
    assert len(values) == 9
    for name, value in values.items():
        assert re.search(rf"(?<!\w){re.escape(value)}(?!\w)", pinned), name


def test_it_stays_in_its_own_repo(repo, monkeypatch):
    """make calls it by a relative path, and cd looks for such a path in CDPATH first."""
    (repo / "other/scripts").mkdir(parents=True)
    monkeypatch.setenv("CDPATH", str(repo / "other"))
    monkeypatch.chdir(repo)
    done = subprocess.run(["bash", "scripts/fetch-tools.sh", "tla"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert vendor(repo) == ["tla2tools.jar"]
    assert not (repo / "other/vendor").exists()


def test_a_second_run_downloads_nothing(repo):
    done = fetch(repo)
    assert done.returncode == 0, done.stderr
    assert vendor(repo) == ["tla2tools.jar"]
    assert (repo / "vendor/tla2tools.jar").read_bytes() == JAR
    (repo / "package.vsix").unlink()
    done = fetch(repo)
    assert (done.returncode, done.stdout) == (
        0,
        "tla2tools.jar: already in vendor/, checksum matches\n",
    )


def test_a_damaged_file_is_replaced(repo):
    (repo / "vendor").mkdir()
    (repo / "vendor/tla2tools.jar").write_bytes(JAR[:-1])
    assert fetch(repo).returncode == 0
    assert (repo / "vendor/tla2tools.jar").read_bytes() == JAR


@pytest.mark.parametrize(
    ("tool", "name", "why"),
    [
        ("tla", "TLA_VSIX_SHA256", "SHA-256 is"),
        ("tla", "TLA_SHA256", "is not the one we expect"),
        ("keycloak", "KEYCLOAK_SHA256", "SHA-256 is"),
    ],
)
def test_a_wrong_checksum_stops_and_leaves_nothing_to_use(repo, tool, name, why):
    pin(repo, name, "0" * 64)
    done = fetch(repo, tool)
    assert done.returncode == 1
    assert why in done.stderr
    assert not {"tla2tools.jar", "keycloak-26.8.4.zip", SETUP[7:]} & set(vendor(repo))
    assert not [name for name in vendor(repo) if name.endswith(".part")]


def test_keycloak_is_unpacked_once(repo):
    done = fetch(repo, "keycloak")
    assert done.returncode == 0, done.stderr
    assert (repo / SETUP).read_text() == "start"
    (repo / "keycloak.zip").unlink()
    done = fetch(repo, "keycloak")
    assert (done.returncode, done.stdout) == (
        0,
        "keycloak-26.8.4.zip: already in vendor/, checksum matches\nkeycloak: already unpacked\n",
    )


def test_a_damaged_keycloak_is_replaced(repo):
    (repo / "vendor").mkdir()
    (repo / "vendor/keycloak-26.8.4.zip").write_bytes(b"half of it")
    assert fetch(repo, "keycloak").returncode == 0
    assert (repo / SETUP).read_text() == "start"


def test_an_unpacking_that_broke_off_starts_again(repo):
    assert fetch(repo, "keycloak").returncode == 0
    (repo / "vendor/keycloak-26.8.4/.unpacked").unlink()
    (repo / SETUP).write_text("st")
    assert fetch(repo, "keycloak").returncode == 0
    assert (repo / SETUP).read_text() == "start"


def test_the_mcp_server_is_the_one_of_the_pinned_commit(repo):
    (repo / "sdk/server.py").write_text("newer")
    git(repo / "sdk", "commit", "-q", "-am", "main goes on")
    git(repo / "sdk", "config", "uploadpack.allowAnySHA1InWant", "true")  # as GitHub does it
    done = fetch(repo, "mcp")
    assert done.returncode == 0, done.stderr
    assert (repo / SERVER).read_text() == "everything"
    (repo / SERVER).write_text("changed by somebody")
    (repo / "sdk").rename(repo / "gone")  # a second run asks nobody
    assert fetch(repo, "mcp").returncode == 0
    assert (repo / SERVER).read_text() == "everything"
    install = "ci --prefix interop/mcp-conformance --ignore-scripts --no-audit --no-fund\n"
    assert (repo / "npm.txt").read_text() == install * 2


def test_a_commit_that_does_not_exist_stops(repo):
    pin(repo, "MCP_COMMIT", "0" * 40)
    assert fetch(repo, "mcp").returncode != 0
    assert not (repo / "npm.txt").exists()


def test_the_mcp_server_needs_the_lock_file_of_phase_12(repo):
    (repo / "interop/mcp-conformance/package-lock.json").unlink()
    done = fetch(repo, "mcp")
    assert (done.returncode, vendor(repo)) == (1, [])
    assert "it comes with Phase 12" in done.stderr


def test_a_hook_of_git_does_not_send_the_script_to_our_own_repository(repo, monkeypatch):
    before = git(repo / "sdk", "rev-parse", "HEAD")
    git(repo / "sdk", "commit", "-q", "--allow-empty", "-m", "main goes on")
    git(repo / "sdk", "config", "uploadpack.allowAnySHA1InWant", "true")
    after = git(repo / "sdk", "rev-parse", "HEAD")
    monkeypatch.setenv("GIT_DIR", str(repo / "sdk/.git"))
    assert fetch(repo, "mcp").returncode == 0
    monkeypatch.delenv("GIT_DIR")
    assert git(repo / "sdk", "rev-parse", "HEAD") == after != before
    assert (repo / SERVER).read_text() == "everything"


def test_all_of_them(repo):
    done = fetch(repo, "all")
    assert done.returncode == 0, done.stderr
    assert {"tla2tools.jar", "keycloak-26.8.4.zip", "python-sdk/server.py"} <= set(vendor(repo))


def test_an_unknown_tool_is_a_wrong_command(repo):
    assert fetch(repo, "java").returncode == 64
    script = repo / "scripts/fetch-tools.sh"
    two = subprocess.run(["bash", script, "tla", "mcp"], capture_output=True, text=True)
    assert two.returncode == 64 and two.stderr.startswith("usage: ")
