"""Every file has its place in the tree of Section 5.1, and every module of the product its test."""

import re
import subprocess
from pathlib import Path, PurePosixPath

import pytest

ROOT = Path(__file__).parents[2]
NOT_THE_PRODUCT = ("src/arlp/lab/", "src/arlp/checks/")  # layers 7 and 8
# Modules without a test of their own, and why
WITHOUT_A_TEST = {
    "__init__.py": "a line of text. What src/arlp/__init__.py has is used by the other tests",
    "__main__.py": "starts arlp.cli and nothing else",
}


def files():
    """What git knows, and what it would take with the next `git add`."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [name for name in listed.stdout.split("\0") if name and (ROOT / name).exists()]


def tree(spec):
    """The folders in the drawing of Section 5.1. A folder is a first word with a slash in it."""
    drawing = spec.partition("### 5.1 Layout")[2].split("```")[1]
    found, path = set(), []
    for line in drawing.strip().splitlines()[1:]:
        word = (line.split() or [""])[0]
        if "/" in word:
            depth = (len(line) - len(line.lstrip())) // 2
            path[depth - 1 :] = [word.rpartition("/")[0]]
            found.add("/".join(path))
    return found


def unknown_folders(names, known):
    known = {str(folder) for name in known for folder in (name, *PurePosixPath(name).parents)}
    found = set()
    for name in names:
        folder = str(PurePosixPath(name).parent)
        same = folder.replace("tests/unit/", "src/arlp/")  # tests/unit has the same folders
        same = re.sub(r"^specs/phase-\d+$", "specs/phase-N", same)
        same = re.sub(r"^results/[A-Z]\d+$", "results/<scenario>", same)
        if same not in known:
            found.add(folder)
    return found


def with_tests(names, root=ROOT):
    """Without the test files that have no test in them."""
    return [
        name
        for name in names
        if not PurePosixPath(name).name.startswith("test_")
        or re.search(r"^(?:async )?def test_", (root / name).read_text(), re.M)
    ]


def untested(names):
    """Modules of layers 1 to 6 whose test is not at the same place below tests/unit."""
    return [
        name
        for name in names
        if name.startswith("src/arlp/")
        and name.endswith(".py")
        and not name.startswith(NOT_THE_PRODUCT)
        and PurePosixPath(name).name not in WITHOUT_A_TEST
        and re.sub(r"^src/arlp/(.*?)(\w+)\.py$", r"tests/unit/\1test_\2.py", name) not in names
    ]


def test_every_module_has_its_test_at_the_same_place():
    assert untested(with_tests(files())) == []


def test_an_empty_test_file_tests_nothing(tmp_path):
    for name, text in {"names": "", "clock": "async def test_x(): ...\n"}.items():
        (tmp_path / f"test_{name}.py").write_text(text)
    names = ["names.py", "test_names.py", "test_clock.py"]
    assert with_tests(names, tmp_path) == ["names.py", "test_clock.py"]


def test_no_folder_is_missing_in_the_tree_of_the_spec():
    assert unknown_folders(files(), tree((ROOT / "PROJECT_SPEC.md").read_text())) == set()


def test_the_tree_is_read_with_its_folders_in_folders():
    folders = tree((ROOT / "PROJECT_SPEC.md").read_text())
    assert {
        ".github/workflows",
        "src/arlp/core",
        "tests/simulation",
        "lab/playbooks",
        "interop/keycloak",
        "draft/.refcache",
        "docs/phases",
        "results/<scenario>",
        "specs/phase-N",
    } <= folders


@pytest.mark.parametrize(
    ("names", "missing"),
    [
        (["src/arlp/core/log.py"], ["src/arlp/core/log.py"]),
        (["src/arlp/core/log.py", "tests/unit/core/test_log.py"], []),
        (["src/arlp/core/log.py", "tests/unit/test_log.py"], ["src/arlp/core/log.py"]),
        (["src/arlp/names.py", "tests/unit/test_names.py"], []),
        (["src/arlp/names.py"], ["src/arlp/names.py"]),
        (["src/arlp/lab/gen.py", "src/arlp/core/__init__.py"], []),
    ],
)
def test_a_module_without_a_test_is_found(names, missing):
    assert untested(names) == missing


def test_a_folder_without_a_place_is_found():
    known = {"src/arlp/core", "specs/phase-N", "results/<scenario>", "docs"}
    good = ["README.md", "docs/x.md", "tests/unit/core/test_log.py", "specs/phase-12/plan.md"]
    good += ["results/README.md", "results/S1/2027-01-02T03-04-05Z-local.json"]
    assert unknown_folders(good, known) == set()
    bad = ["utils/x.py", "src/arlp/misc/y.py", "docs/old/z.md", "specs/phase-x/plan.md"]
    bad += ["results/old/x.json"]
    assert unknown_folders(good + bad, known) == {
        "utils",
        "src/arlp/misc",
        "docs/old",
        "specs/phase-x",
        "results/old",
    }
