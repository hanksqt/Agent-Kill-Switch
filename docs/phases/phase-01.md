# Phase 1: Project, layers, CI, keys, certificates

## What it adds

The small parts that everything later stands on: names, clocks, the event log, configuration files, keys and certificates. And the tests that keep the project in shape, because they read the source and fail when a module imports something from a higher layer, when a module has no test file, or when a private key gets into git. GitHub Actions runs all of it on every push.

## Files

| File | What for |
|---|---|
| `src/arlp/names.py` | Checks the name of a node, and reads and writes the ID of an entry like `soc1.corp.example/10/8a4ddf08` |
| `src/arlp/clock.py` | The time of day, the clock that nobody can set, and whether somebody has set the first one since the start |
| `src/arlp/events.py` | The event log, one JSON object per line. A full disk loses events, but never ends a session or a call |
| `src/arlp/jsonl.py` | Adds lines to a file and reads the whole ones back. With `fsync` when a line has to survive a power cut, and then the folder is synced too, because the name of a new file is in there |
| `src/arlp/config.py` | The YAML files of gateways and issuers. Unknown keys and keys that are there twice are errors, and one message has all problems of a file |
| `src/arlp/cli.py`, `__main__.py` | The command `arlp`, for now only with `arlp key new FILE` |
| `src/arlp/py.typed` | Tells mypy that this package has types |
| `src/arlp/crypto/__init__.py` | Makes `arlp.crypto` a package, nothing else |
| `src/arlp/crypto/keys.py` | Ed25519 keys and their files |
| `src/arlp/crypto/pki.py` | The lab CA, certificates with exactly one name, TLS 1.3 contexts for both sides, and who is on the other side |
| `src/arlp/__init__.py` | New: `in_the_lab()`, which everything asks that makes a node weaker on purpose |
| `src/arlp/checks/p1.py` | The 11 lines of `make check-p1` |
| `tests/unit/test_layers.py` | Who may import whom. Reads the source with `ast`, also the imports inside functions, and must find three planted ones |
| `tests/unit/test_structure.py` | Every module has its test file at the same place, and every folder is in the tree of Section 5.1 |
| `tests/unit/test_hygiene.py` | No `CLAUDE.md`, key, certificate, API key or real IP address in a tracked file |
| `tests/unit/test_version.py` | The versions, the settings and the CI jobs are the ones in Sections 5.3, 5.4 and 7.8 |
| `tests/support/cases.py` | Public keys that anybody can sign for. Phase 2 adds more cases |
| `tests/unit/checks/test_p1.py` | The lines of `make check-p1` that no other test stands behind can fail |
| The other files in `tests/unit/` | One for each module, at the same place and with the same name |
| `.github/workflows/ci.yml` | The jobs `unit` (lint, types, tests) and `product` (installed without the lab packages) |
| `README.md`, `SECURITY.md` | What this is, what it does not protect against, and how to report a problem |
| `docs/README.md` | Which document answers which question |
| `docs/decisions.md` | D1 to D30 from the plan, and everything I decide while building |
| `specs/phase-1/plan.md` | The plan this phase was built from |
| `pyproject.toml` | New: `README.md` is the description of the package |
| `PROJECT_SPEC.md` | Corrected where the plan was wrong or said less than the code needs: Sections 3.2, 3.12, 3.22, 4.11, 5.1, 5.2, this phase, and a sentence in Phase 12. The reasons are in `docs/decisions.md` |

`events.py`, `jsonl.py`, `crypto/keys.py`, `crypto/pki.py`, the checks, and parts of `names.py`, `config.py`, `cli.py` and `ci.yml` come from Agent-Border-Router, commit `1e014c5`. So do parts of `test_cli.py`, `test_config.py`, `test_events.py`, `test_hygiene.py`, `test_keys.py` and `test_pki.py`. Each file says so at the top.

## Run it

```
make setup
make lint test
uv run arlp key new /tmp/example.key
make check-p1
```

`arlp key new` prints the public key and never overwrites a file. The last line of `make check-p1` needs `gh`, because it waits until GitHub Actions is done with the newest commit on `main`.

## The gate

`make check-p1` on December 29, 2026:

```
PASS project.lint: ruff and mypy clean
PASS project.tests: 675 passed
PASS project.layers: 17 modules, 0 forbidden imports, 3 of 3 planted ones found
PASS project.structure: every module of layers 1 to 6 has its test file, no unknown folder
PASS project.product: installed without the extra lab, arlp --help works, mcp cannot be imported
PASS names.ids: soc1.corp.example/10/8a4ddf08 read and written, 6 broken ones refused
PASS clock.jump: 600 ms noticed, 400 ms not
PASS pki.strict: handshake with strict checks on both sides, TLS 1.3
PASS pki.names: 18 certificates, each with exactly one DNS name
PASS hygiene: nothing private is tracked
PASS ci: last run on main succeeded
check-p1: PASS (11/11)
```

`make check-all` ends with `check-all: PASS (p0 to p1)`.

## Decisions

D37 to D41, D43 to D47, D52, D58 to D60 and D62 to D65 in [decisions.md](../decisions.md). Many of them are stricter than the plan was, for example these four. A name whose last part has no letter is refused, because it could be an IP address. A certificate for `*.corp.example` identifies nobody. The core may import a short list of modules and nothing else, and the audience of a transmitter always has to be in the configuration.

What comes later on purpose: the job `product` in `ci.yml` will also import `arlp.guard` when Phase 6 has built it, and `arlp.config` gets a function for JSON in Phase 5, when the admin API needs it.

## Problems

1. The first run in GitHub Actions failed in one test. Typer colors its help when it sees `GITHUB_ACTIONS` in the environment, even if nobody watches, so `Usage: arlp` had color codes inside. The test asks for a plain terminal now. It failed on my laptop too with `GITHUB_ACTIONS=true`, before that change.
2. The tests of the TLS contexts passed on the first run, which says little. So I broke 57 lines of the new modules, one at a time, and looked whether a test notices. Two did not: a key file with an extra character was accepted when the strict mode of the base64 decoder was off, and nothing covered a disk that takes only half a line. Both have a test now.
3. The review of this phase found 15 things. Four of them were bad:
   - Python's `ssl` falls back to the common name when a server certificate has no DNS name. So a client would have talked to a server that Section 3.3 tells it to refuse.
   - `test_hygiene.py` looked for PEM headers, and the files that `arlp key new` writes have none. I could have committed a signing key without any test noticing.
   - `test_layers.py` counted the dots of a relative import wrong in an `__init__.py`, so `from ..http import listener` in `arlp.wire` went through.
   - `corp.1-2` counted as the name of a node.
4. Most of the others were about what an operator sees. A second block `neighbors` in a configuration replaced the first one without a word. A TLS key with a password made the program stop and ask for it, which nobody would see in a container. And a check of two keys was skipped when something else was wrong, so the problems came one after the other. All of them have a test that failed before the fix.
5. The second review found eight more. The worst one was my own fix from the first round: a key that is there twice was refused, but the message then hid every other problem of the file. Among the others:
   - A line that `fsync` had confirmed could be spoiled by the next one, because its line break only came with that next line. After a power cut the two could have become one line that nobody can read. Every line has a line break on both sides now.
   - `test_structure.py` did not know the folders below `results/`, so Phase 9 could not have committed its records.
   - The reviewer broke 154 lines and 29 changes went unnoticed. The ones that weaken a rule of the spec have a test now, for example that only a DNS name in a certificate counts and no URI, and that an empty test file is not a test.
6. The third review found seven, and the configuration was in it again. A check of two keys ran when another key was wrong, but not when the value itself was wrong too. So an issuer with a damaged key for `soc2` and no key of its own only heard about the first one. I had fixed this one case after the other, so now a test takes 22 mistakes and puts every two of them into one file: both have to be named. Among the others:
   - The core was allowed to import `in_the_lab()`, which reads the environment.
   - The line `ci` looked at the newest run that GitHub lists under `main`, and a pull request from the `main` of a fork is listed there too. It asks for the run of our commit now.
   - Phase 12 in the spec still had the issuer remember the audience of Keycloak, which D46 had given up.
   - A wrong `metadata` got a message about the address of a tool server. The message names the two forms that are allowed now.
7. The fourth review found seven:
   - The core was allowed to import `arlp.guard`, and would have got threads and a clock with it. I had a list of forbidden modules there, the same mistake as in the first round with the standard library. It is a list of allowed ones now.
   - Three changes of the spec had no row in the decisions. They are D58 to D60.
   - `jsonl.write` could report a line as failed and leave it in the file, when only its last octet did not fit. After a second try it was there twice. The file is cut back to its old length now, also when `fsync` fails.
   - The line `ci` was content with a run in which the jobs `unit` or `product` were missing or skipped.
   - A URL in a configuration could have letters like `<` and `{`, which have to be escaped first. Only the ones that RFC 3986 allows in a path are left.
   - The event log called an event lost when the disk was full, although Python often writes it later.
   - Two rules of the tests for layers and private files could be removed without any test noticing.

8. The fifth review found five:
   - With 64 zeros where the public key of an issuer belongs, a configuration loaded, and anybody could have signed for that issuer without a private key. There are a few more keys like that. All of them are refused now.
   - `pkgutil`, `runpy` and `__import__` load a module by name just like `importlib`, and the test of the layers did not know them.
   - A full disk left half a folder with a certificate behind, and the next try failed because the folder was already there.
   - The test for private files read the files on the disk. A key that was staged and then deleted would have reached GitHub before CI noticed. It reads what git holds now, and `KEY.PEM` counts like `key.pem`.
   - A configuration could name the same transmitter twice, with two audiences and two keys.

9. The sixth review found six:
   - About half of all mistyped public keys belong to no point of the curve. They were loaded, and the node would have stayed closed without saying why. The message names the key now.
   - Two issuers could have the same key, which happens when somebody copies a key file. Whoever has that key could lift the stops of both.
   - When `arlp key new` could not print the public key, the private one stayed behind and was in the way of the next try.
   - Everybody on the machine could read the file with the TLS secrets of the lab.
   - The line `clock.jump` named two cases and did not count them. The check asks the clock itself now.
   - This page left out Section 3.12, and it said that four decisions are stricter than the plan when it is more than twice as many.

10. The seventh review found four:
   - Two of the checks in the configuration named only the first problem of their kind. With two pairs of issuers that share a key, the second pair only came up at the next start.
   - `arlp key new` with a closed output said nothing and left a key behind whose public part nobody had seen.
   - One change of the spec had no reason in the decisions, and two lists on this page were shorter than the numbers in front of them.
11. The eighth review found five:
   - YAML takes 64 digits without quotes for a number, and the search for issuers with the same key only looked at texts.
   - `log`, `state` and `admin_socket` could be empty or contain a zero octet. The program would only have noticed when it opened them.
   - A file for TLS secrets that existed already kept its rights, also when everybody could read it.
   - No test noticed when a module of layer 1 was allowed to use what belongs to layer 2.
   - This page did not name all files that come from Agent-Border-Router.
12. The ninth review found two:
   - The layer test did not see a module that is taken out of another one, as in `from typing import sys`.
   - `test_cli.py` did not say that parts of it come from Agent-Border-Router. I compared the functions of all files with that repo now, and it was the only one.
13. The tenth review found two:
   - The layer test did not see what a file reaches through `arlp` itself. After `import arlp.names`, the core could call `arlp.in_the_lab()`. The test follows such names now, and also modules that come out of another module of `arlp`. It does not follow a module through a variable or `getattr()`, and its first lines say so.
   - A field called `t` or `node` could replace the time or the name of the node in the event log. No event has such a field, and now none can.
14. The eleventh review found five:
   - `FORCE_COLOR`, `PYTHON_COLORS`, `CLICOLOR_FORCE` or `GH_FORCE_TTY` in the shell turned a good repo into a FAIL, because colors came into outputs that the checks and tests read. Both forget these variables at their start now.
   - The layer test did not see a loader like `importlib` that is taken out of another module of `arlp`, nor `from arlp.names import *` in the core. mypy and ruff stopped both, and now it does too.
   - Nothing noticed when the layer test mixed up the top of a file and the inside of a function for a plain `import`.
   - `names.py` follows a file of Agent-Border-Router and did not say so.
15. The twelfth review found one small one: for six of the nine modules that Section 5.2 forbids the core, nothing noticed when somebody allowed them in the layer test. A test names all nine now.

## Not proven

1. `fsync` is tested by looking whether it is called. Nobody pulled a plug.
2. The clock that goes on while a laptop sleeps is tested by looking which clock is read.
3. The configuration has keys that no program reads yet, such as `routes` and `signals`. Phases 5, 6 and 10 will show whether they are right.
