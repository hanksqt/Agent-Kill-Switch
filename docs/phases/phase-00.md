# Phase 0: Preflight, repo, tools

## What it adds

A repo that keeps private files out from its first commit, a locked Python environment, and `make check-p0`, which looks at the laptop and says what is missing. It also downloads the TLA+ tools for Phase 3 and compares them with a checksum before anything uses them.

## Files

| File | What for |
|---|---|
| `.gitignore` | The first commit. Keeps `CLAUDE.md`, `.secrets/`, keys, captures and everything the labs create out of git |
| `LICENSE` | MIT, the same text as in my other repos |
| `PROJECT_SPEC.md` | The plan for everything. Section 5.1 has `docs/phases/` now. This phase also corrected Sections 5.4 to 5.6, the rules in Section 6, its own text there, and V9 in Appendix B |
| `pyproject.toml`, `uv.lock`, `.python-version` | Python 3.14.11 and 85 locked packages. The product needs 27 of them, the rest is for the lab, the tests and the draft |
| `Makefile` | The commands that I type and that CI runs. `make help` lists them all |
| `scripts/fetch-tools.sh` | Downloads the TLA+ tools, Keycloak and the MCP example server into `vendor/`. This phase only runs the part for TLA+ |
| `src/arlp/__init__.py` | The version, the path of the repo, and the exception that stands for "the lab is not running" |
| `src/arlp/checks/__init__.py` | One line that says what the package is |
| `src/arlp/checks/report.py` | Runs a list of checks and prints one PASS, FAIL or INFO line for each. A line that says something else than the spec shows is a FAIL |
| `src/arlp/checks/__main__.py` | `python -m arlp.checks p0`, or `all` |
| `src/arlp/checks/common.py` | What the checks share: run a command, run tests, ask GitHub for the last CI run, read a capture with TShark |
| `src/arlp/checks/p0.py` | The 20 lines of `make check-p0` |
| `tests/conftest.py` | Gives every test the marker of its folder, so `pytest -m local` runs `tests/local` and nothing else |
| `tests/unit/checks/test_report.py` | The format and the exit codes of a check, and the comparison with the spec. It also looks whether every phase has a check, a document and all lines that the spec shows, so nobody can leave one out |
| `tests/unit/checks/test_common.py` | A test that fails, is skipped or is missing never counts as passed |
| `tests/unit/checks/test_p0.py` | The 18 lines of the preflight check that count, on a good laptop and on one where only that line is wrong |
| `tests/unit/test_fetch_tools.py` | The download script with small files on this disk, for all three tools: a second run, a damaged file, a wrong checksum. Its pins are compared with Section 5.3 |
| `docs/phases/README.md`, `phase-00.md` | How far the project is, and this page |
| `specs/phase-0/plan.md` | The plan this phase was built from |

`src/arlp/__init__.py`, the check harness, the preflight check, `tests/conftest.py`, `test_report.py`, `test_p0.py`, `pyproject.toml`, the Makefile and the download script come from Agent-Border-Router, commit `1e014c5`. Each file says so at the top, and what changed. `LICENSE` is the same there, and most of `.gitignore`, whose text is in Section 9.2 of the spec. `test_common.py` and `test_fetch_tools.py` are new.

## Run it

```
make setup
make tools-tla
make lint test
make check-p0
```

`make setup` needs uv 0.14.0. It installs the product, the lab and the test tools into `.venv`. What only the Internet-Draft needs comes in Phase 13. A second `make tools-tla` downloads nothing.

## The gate

`make check-p0` on December 29, 2026:

```
PASS machine.cpus: 8 logical CPUs (need >= 4)
PASS machine.memory: 11.7 GiB, 10.6 GiB available (need >= 5)
PASS kernel: 6.18.58.1-microsoft-standard-WSL2 with sch_netem
PASS docker: 29.10.2, native engine
PASS containerlab: 0.83.0, user in clab_admins
PASS labs.other: no other containerlab lab is running
PASS subnet: 172.20.50.0/24 is free
PASS loopback: 127.1.1.2 and 127.3.8.2 can be bound
PASS port: 61180 is outside ip_local_port_range 32768 60999
PASS tshark: 4.6.4 with Lua, user is not root
PASS java: 25
PASS kramdown-rfc: 1.7.31
PASS tools: tla2tools 1.8.0 in vendor/, checksum matches
PASS python: uv 0.14.0, Python 3.14.11, uv sync clean
PASS source: Agent-Border-Router has commit 1e014c5
PASS git.remote: origin is hanksqt/Agent-Kill-Switch, branch main
PASS git.claude_md: CLAUDE.md is ignored and not tracked
PASS git.private: .secrets/x, run/x, runs/x and vendor/x are ignored
INFO node: 26.15.1, npm 11.21.3, needed in Phase 12
INFO skills: 20 of the skills of Section 0.2 found, missing: dataviz
check-p0: PASS (18/18)
```

`make check-all` runs the checks of both phases that exist, and ends with:

```
check-all: PASS (p0 to p1)
```

## Decisions

D31 to D36, D42 and D51 in [decisions.md](../decisions.md). The ones that shape how I work:

| Decision | Reason |
|---|---|
| Every phase is built on its own branch, `feat/phase-N`, and then merged into `main` without a merge commit | `main` only gets work that has passed its check. The history stays a straight line |
| `git.remote` prints the current branch and asks whether it has grown from `main`, and not whether it is `main` | The check has to work on the branch of a phase too. A history that has nothing in common with `main` still fails, and so does work on no branch at all |
| Every check compares its own lines with the ones in `PROJECT_SPEC.md` | The spec says that all text outside of angle brackets has to match. I did that by eye, and a review showed that five checks could trade places without any test noticing |
| `make check-all` starts every phase in a process of its own and prints a line at the end that names the phases that failed | The checks of the later phases start a lab. It has to be gone before the next phase looks. In Phase 13 this moves into the line `all` of `check-p13`, so that no phase runs twice |
| Every target of the Makefile runs Python with `uv run --frozen` | Plain `uv run` writes a new `uv.lock` when the old one does not fit `pyproject.toml`. The check would never see the old one |
| The checks name tests by their path below `tests/`, for example `unit/core/test_log` | Agent-Border-Router has all unit tests in one folder. Here they mirror `src/arlp`, and two files can have the same name |
| `scripts/fetch-tools.sh mcp` stops with a message until Phase 12 | It installs the conformance kit from a lock file that comes in that phase. So `make tools` works from Phase 12 on, and until then it is `make tools-tla` |

## Problems

1. pytest stopped before the first test. pytest-asyncio 1.5.0 warns when `asyncio_default_fixture_loop_scope` is not set, and warnings are errors here. Section 5.4 of the spec did not have the setting. It is in `pyproject.toml` and in the spec now.
2. The first review broke the check on purpose and found two lines that could not fail. `python` said that the environment is clean although `uv.lock` did not fit, because `uv run` had already written a new one. `subnet` only looked at the last route of every device, so it said "free" next to a VPN that has the whole range. Both are fixed. Every line that counts now has a test with a laptop on which it has to fail.
3. The same review found that nothing tested `common.py`, which every later check stands on. It has its own tests now. They also showed that a colored output or a run that dies without a word confused it.
4. The second review found 13 more, and most of them were about what the harness says when something around it is broken:
   - `labs.other` said that no other lab is running when Docker did not answer at all.
   - `loopback` passed with the loopback interface switched off, because it only bound two addresses. It connects from one to the other now. That also answers V9 of the spec: on this laptop, where WSL runs in its default network mode, these addresses reach each other.
   - pytest and TShark had no time limit, so one thread that never ends would have kept a check waiting forever.
   - A test that could not be imported showed up as `complete after  s` in the checks that run local tests, without any reason.
   - Nothing tested the switches `--locked` and `--check` of the line `python`, so the defect of the first review could have come back.
5. The third review broke the check in nine more ways. Two of them made a line say PASS when it was wrong:
   - `git.claude_md` said that `CLAUDE.md` is ignored when the last line of `.gitignore` was `!CLAUDE.md`. `git check-ignore -v` names the pattern that has decided, also when it lets the file in.
   - `subnet` still said "free" next to some VPNs. They keep their routes in a routing table of their own, and `ip route` only shows the main one.
   - `uv sync` and the commands in `p1.py` had no time limit, so a `uv` that waits for a lock kept the check waiting too. A test reads all checks now and wants a limit for every command.
   - `java` was content with version 11, which is enough for TLC but not for Keycloak in Phase 12. `python` said "clean" with packages on top that no lock file knows. Both ask for exactly what the project needs now.
   - Nothing tested that `loopback` can fail, that the Makefile calls `uv` only with `--frozen` or `--locked`, or that one passed and one skipped test are not a pass. When the spec has no lines for a phase, the command says so now and shows no stack trace. And `make` only knows the exit codes 0 and 2, which the spec says now.
6. The fourth review found nine more. Two of them were bad:
   - `git.claude_md` said "not tracked" when `CLAUDE.md` had been in a branch that was merged and then deleted. `git log` leaves out one side of a merge when nothing of it is left at the end, unless it gets `--full-history`. The line also said so when git gave no answer, or when the clone had only the newest commit. Now it says that it does not know.
   - git sets `GIT_DIR` for its hooks and for `git rebase --exec`. The tests that make small repos would then have worked on the real one. The checks, the tests and the download script forget these variables first.
   - When GitHub had a bad moment, `ci` ended with a JSON error, or waited 25 minutes and kept the reason to itself. It asks again now, and after ten bad answers in a row it gives up and says what the last one was.
   - Nothing tested the parts of `fetch-tools.sh` for Keycloak and the MCP server.
7. After that I stopped waiting for reviewers to find untested lines. A script changed every comparison, condition, constant and argument in the modules of Phases 0 and 1, one at a time, and I looked at each change that no test noticed. About a dozen needed a test, for example the order of the phases once there are ten. Most of what is left is the wording of messages, which the check compares with the spec, time limits, and arguments of programs that only the real check starts.
8. The fifth review found five:
   - Nobody would have noticed a `make lint` without mypy, a `make test` with a single file, or a `pyproject.toml` that ignores warnings. The checks only see that the command was content. Tests now compare the targets with Section 5.5, the settings with Section 5.4, and the CI jobs with Section 7.8.
   - `subnet` failed next to a VPN that writes its default route as two halves, which OpenVPN does. The halves count as a default route now.
   - This page left out `make check-all` and said that two new test files were copied, and the README did not mention Agent-Border-Router.
9. The sixth review found four. Three changes in the code went unnoticed by every test: a check that looks for its tests in all files and not only in its own, a lab network without a route, and a VPN route to a quarter of all addresses. The list of copied files above was not complete either.
10. The seventh review found three small ones. `java` and `kramdown-rfc` could still trade places, because the spec has nothing but a value in both lines. Only three rows of Section 5.4 were compared with `pyproject.toml`, and now it is the build backend, the packages and the script too. And `git.claude_md` said "NOT ignored" about a tracked file that `.gitignore` does name.
11. The eighth review found one: no test had a laptop where git ignores all private folders but one.
12. The ninth review found one: `pyproject.toml` did not say that it comes from Agent-Border-Router. I compared all files with that repo line by line now.
13. The tenth review found three. `skills` counted skills that were deleted and still lay in a hidden folder. With `CDPATH` set, the download script could work in another folder. And no test noticed when a check counted a test of the same name in another file.
14. The eleventh review found three. A Docker network without a subnet stopped the line `subnet` with an error, `fetch-tools.sh` ignored a second argument without a word, and the README said that `LICENSE` and `.gitignore` name their source, which they do not.
15. The twelfth review found two small ones. No test noticed when `skills` looked in only one of its two folders, and the list Open still named a network interface that a restart had removed.
16. The line `skills` says that `dataviz` is missing. That skill is built into Claude Code, so there is no `SKILL.md` for it in the folders where the check looks. The line is INFO and is never counted.

## Not proven

1. `scripts/fetch-tools.sh mcp` and `keycloak` have only run with small stand-ins in the tests, never with the real downloads. Phase 12 needs them.
2. The check was run on one laptop. I don't know what it says on another one.
