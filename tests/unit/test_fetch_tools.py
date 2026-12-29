"""The download script with a file on this disk. What differs from its checksum is never kept."""

import hashlib
import re
import subprocess
import zipfile

import pytest

from arlp import ROOT

JAR = b"the TLA+ tools"


def sha256(octets):
    return hashlib.sha256(octets).hexdigest()


@pytest.fixture
def repo(tmp_path):
    """A repo with the script. The address of the TLA+ tools and their checksums are ours."""
    package = tmp_path / "package.vsix"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("extension/tools/tla2tools.jar", JAR)
    script = (ROOT / "scripts/fetch-tools.sh").read_text()
    for name, value in {
        "TLA_URL": package.as_uri(),
        "TLA_VSIX_SHA256": sha256(package.read_bytes()),
        "TLA_SHA256": sha256(JAR),
    }.items():
        script, found = re.subn(rf"^{name}=.*$", f"{name}={value}", script, flags=re.M)
        assert found == 1, name
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/fetch-tools.sh").write_text(script)
    return tmp_path


def fetch(repo, tool="tla"):
    script = repo / "scripts/fetch-tools.sh"
    return subprocess.run(["bash", script, tool], capture_output=True, text=True)


def test_a_second_run_downloads_nothing(repo):
    done = fetch(repo)
    assert done.returncode == 0, done.stderr
    assert [(path.name, path.read_bytes()) for path in (repo / "vendor").iterdir()] == [
        ("tla2tools.jar", JAR)
    ]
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
    ("pin", "why"),
    [("TLA_VSIX_SHA256", "SHA-256 is"), ("TLA_SHA256", "is not the one we expect")],
)
def test_a_wrong_checksum_stops_and_leaves_no_jar(repo, pin, why):
    script = repo / "scripts/fetch-tools.sh"
    script.write_text(re.sub(rf"^{pin}=.*$", f"{pin}={'0' * 64}", script.read_text(), flags=re.M))
    done = fetch(repo)
    assert done.returncode == 1
    assert why in done.stderr
    assert not list((repo / "vendor").glob("*.jar")) + list((repo / "vendor").glob("*.part"))


def test_an_unknown_tool_is_a_wrong_command(repo):
    assert fetch(repo, "java").returncode == 64
