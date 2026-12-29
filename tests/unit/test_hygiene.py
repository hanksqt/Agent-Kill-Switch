"""Nothing private is ever tracked, because the repo is public.

Copied from Agent-Border-Router tests/unit/test_hygiene.py, commit 1e014c5. Changed: more names
that are private, and more numbers that only look like an address. The tests of the layers and of
the version have files of their own here.
"""

import re
import subprocess
from ipaddress import ip_address
from pathlib import Path, PurePath

import pytest

from arlp.crypto.keys import new_key, save_private

ROOT = Path(__file__).parents[2]
FOLDERS = {".claude", ".secrets", "build", "run", "runs", "vendor"}

# Put together at run time, so that this file does not find itself
SECRETS = re.compile(
    b"|".join(
        (
            b"-----BEGIN (?:[A-Z0-9]+ )*" + b"PRIVATE KEY-----",
            b"sk-" + b"ant-[\\w-]{20}",
            rb"\A\s*[A-Za-z0-9+/]{43}=\s*\Z",  # a file of `arlp key new`: 32 octets and no header
        )
    )
)


def git(*argv, root=ROOT):
    return subprocess.run(["git", *argv], cwd=root, capture_output=True, check=True).stdout


def tracked(root=ROOT):
    return [
        PurePath(name) for name in git("ls-files", "-z", root=root).decode().split("\0") if name
    ]


def content(path, root=ROOT):
    """What the next commit would have. The file itself may say something else by now."""
    return git("cat-file", "blob", f":{path}", root=root)


def files_with_secrets(root):
    return [str(path) for path in tracked(root) if SECRETS.search(content(path, root))]


def is_private(path):
    path = PurePath(str(path).lower())
    return (
        path.name in {"claude.md", ".env"}
        or path.name.startswith(".env.")
        or path.parts[0] in FOLDERS
        or path.suffix in {".key", ".pem"}
    )


@pytest.mark.parametrize(
    "name",
    ["CLAUDE.md", "docs/CLAUDE.md", ".env", "lab/.env.local", "a.pem", "b/c.key"]
    + ["docs/KEY.PEM", "b/c.Key", "claude.md", ".ENV", "lab/.Env.local", "Build/x"]
    + [".claude/x", ".secrets/x", "build/x", "run/lab/x", "runs/x", "vendor/x"],
)
def test_private_names_are_recognized(name):
    assert is_private(PurePath(name))


@pytest.mark.parametrize(
    "name", ["src/arlp/crypto/keys.py", "docs/runbook.md", "lab/run/x", "docs/.environment"]
)
def test_ordinary_names_are_not(name):
    assert not is_private(PurePath(name))


def test_git_ignores_what_the_spec_says():
    shown = (ROOT / "PROJECT_SPEC.md").read_text().partition("### 9.2 .gitignore")[2]
    assert (ROOT / ".gitignore").read_text() == shown.split("```")[1].removeprefix("gitignore\n")


def test_no_private_or_generated_file_is_tracked():
    files = tracked()
    assert PurePath("PROJECT_SPEC.md") in files
    assert [str(path) for path in files if is_private(path)] == []


def test_secrets_are_recognized(tmp_path):
    save_private(tmp_path / "signing", new_key())
    assert SECRETS.search((tmp_path / "signing").read_bytes())
    assert SECRETS.search(b"-----BEGIN EC " + b"PRIVATE KEY-----")
    assert SECRETS.search(b"key: sk-" + b"ant-" + b"x" * 20)
    assert not SECRETS.search(b"sha256: " + b"A" * 43 + b"=")


def test_a_key_that_is_only_staged_is_seen(tmp_path):
    """The next commit has it, also when the file itself is gone or harmless again."""
    git = ["git", "-C", tmp_path]
    subprocess.run([*git, "init", "-q"], check=True)
    save_private(tmp_path / "signing", new_key())
    save_private(tmp_path / "with space", new_key())
    subprocess.run([*git, "add", "."], check=True)
    (tmp_path / "signing").unlink()
    (tmp_path / "with space").write_text("harmless")
    assert files_with_secrets(tmp_path) == ["signing", "with space"]


def test_no_tracked_file_contains_a_private_key_or_an_api_key():
    assert files_with_secrets(ROOT) == []


ADDRESS = re.compile(r"(?<![\w.-])\d{1,3}(?:\.\d{1,3}){3}(?![\w-]|\.\d)")
VERSIONS = {"3.0.5.0", "25.0.5.1"}  # of WSL and of OpenJDK


def is_real(text):
    try:
        return text not in VERSIONS and ip_address(text).is_global
    except ValueError:  # 300.1.2.3 is some number and no address
        return False


def test_no_tracked_file_names_a_real_address():
    """Only private ones, loopback and those for documentation."""
    assert [is_real(text) for text in ADDRESS.findall("ask 8.8.8" + ".8. or 300.1.2.3")] == [
        True,
        False,
    ]
    found = {
        (str(path), address)
        for path in tracked()
        for address in ADDRESS.findall(content(path).decode(errors="ignore"))
        if is_real(address)
    }
    assert found == set()
