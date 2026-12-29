# Phase 0 plan: preflight, repo, tools

Goal: the laptop is known to be ready, the repo has its rules in place, and the tool for the models is in `vendor/` with a checked checksum.
Spec: `PROJECT_SPEC.md`, Phase 0 in Section 6, with Sections 5.1, 5.3 to 5.6, 9.1 and 9.2.
Constraints: versions exactly as in Section 5.3. Check lines exactly as in the phase. `CLAUDE.md` is never tracked. No sudo.
Acceptance: `make check-p0` prints `check-p0: PASS (18/18)`.

Review focus:
1. `make check-all` runs later while our own lab is up. `labs.other` and `subnet` must not fail because of our own lab `arlp`.
2. Work happens on a branch per phase. `git.remote` must hold there too, and must fail in a repo whose history has nothing to do with `main`.
3. A half finished or tampered download in `vendor/` must be noticed and never unpacked.
4. `make test` must select the tests in `tests/unit` without a marker in each file, otherwise pytest exits with 5.
5. A check that crashes or hangs is a FAIL with a reason, never a stack trace that hides the other lines.

### Task 1: Python project with a locked dependency set
Files: create `pyproject.toml`, `.python-version`, `uv.lock`, `src/arlp/__init__.py`
Consumes: nothing
Produces: package `arlp` with `VERSION`, `ROOT: Path`, `LabNotReady(RuntimeError)`
Tests: none, configuration only.
Verify: `uv lock --check` and `uv sync --locked --all-extras --all-groups --check`, both exit 0
Commit: `phase0: add the Python project with pinned dependencies`

### Task 2: Check harness and Makefile
Files: create `src/arlp/checks/{__init__,__main__,report,common}.py`, `tests/conftest.py`, `tests/unit/checks/test_report.py`, `Makefile`
Consumes: `LabNotReady`
Produces: `run_checks(name, checks) -> int`, `Check`, `python -m arlp.checks pN|all`, the Makefile targets `help setup lint test check-p% check-all`
Tests: all pass, one fails, INFO not counted, a crash counts as FAIL, lab not ready gives exit code 2, no checks is not a pass, one line per check, `all` runs every phase in a process of its own and names those that failed.
Verify: `make lint test`, exit 0
Commit: `phase0: add the check runner from Agent-Border-Router and the Makefile`

### Task 3: Outside tools with checksums
Files: create `scripts/fetch-tools.sh`, change `Makefile`
Consumes: nothing
Produces: `scripts/fetch-tools.sh tla|mcp|keycloak|all`, targets `tools tools-tla tools-mcp tools-keycloak`, file `vendor/tla2tools.jar`
Tests: a second run downloads nothing, a damaged file is replaced, a wrong checksum stops with an error and leaves nothing behind.
Verify: `make tools-tla` twice, the second run without a download
Commit: `phase0: fetch the TLA+ tools, the MCP server and Keycloak with checksums`

### Task 4: Preflight check
Files: create `src/arlp/checks/p0.py`, test `tests/unit/checks/test_p0.py`
Consumes: `run_checks`, `vendor/`
Produces: `CHECKS` with 18 counted items and the INFO lines `node` and `skills`
Tests: only the parts with logic: a free subnet, port range, other labs than `arlp`, Lua support in the version text.
Verify: `make check-p0`, expected `check-p0: PASS (18/18)`
Commit: `phase0: add the preflight check`

### Task 5: Documents of the phase
Files: create `docs/phases/README.md`, `docs/phases/phase-00.md`
Verify: every file of the phase is named, no em or en dashes, no emojis
Commit: `phase0: document the phase`
