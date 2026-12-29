# Phase 1 plan: project, layers, CI, keys, certificates

Goal: a locked, linted, typed project whose structure is guarded by tests, with CI, and the parts that decide who is who.
Spec: `PROJECT_SPEC.md`, Phase 1 in Section 6, with Sections 3.2, 3.3, 4.9, 4.11, 5.1, 5.2, 5.6 and 7.8.
Constraints: names and signatures of Section 5.2. Private key files are created with mode 0600. No new dependencies. Copied files name their source in the first lines.
Acceptance: `make check-p1` prints `check-p1: PASS (11/11)`, and `make check-all` passes.

Review focus:
1. A name with a trailing newline, an upper case letter, a non ASCII letter or an IP address must be refused, never repaired.
2. A certificate with two DNS names, a wildcard or an upper case name identifies nobody.
3. `arlp key new` must never overwrite an existing key, and no error message may show the content of a key file.
4. The layer test has to see imports inside functions and relative imports, and must not depend on a list of files that somebody has to keep up to date.
5. All problems of a configuration file come in one message, also when the file is empty, a list, or no YAML at all.

### Task 1: Structure and layer tests, hygiene, version
Files: create `tests/unit/{test_layers,test_structure,test_hygiene,test_version}.py`
Consumes: Section 5.1 and 5.2 of the spec
Produces: one test for each module, the tree of Section 5.1 read from the spec
Tests: three planted files with a forbidden import each are found, a module without a test file and a folder without a place in the tree are found.
Verify: `uv run pytest -q tests/unit/test_layers.py tests/unit/test_structure.py tests/unit/test_hygiene.py tests/unit/test_version.py`
Commit: `phase1: guard layers, structure and private files with tests`

### Task 2: Names, clock, events, JSON lines
Files: create `src/arlp/{names,clock,events,jsonl}.py`, tests `tests/unit/{test_names,test_clock,test_events,test_jsonl}.py`
Produces: `check_name(text) -> str`, `EntryId(issuer, number, digest)` with `parse` and `str()`, `Clock` with `wall()`, `steady()`, `jumped(margin) -> int`, `EventLog(node, stream).write(event, **fields)`, `write(file, entries, fsync=False)`, `read(file)`
Tests: limits at the limit and one above it, broken ids, a jump forward and back, a line that broke off.
Verify: `uv run pytest -q tests/unit`
Commit: `phase1: add names, the two clocks, the event log and JSON lines`

### Task 3: Keys and certificates
Files: create `src/arlp/crypto/{__init__,keys,pki}.py`, tests `tests/unit/crypto/{test_keys,test_pki}.py`, change `src/arlp/__init__.py`
Consumes: `check_name`
Produces: `new_key`, `save_private`, `load_private`, `load_public(hex)`, `public_hex(key)`, `write_private`, `create_ca`, `issue_leaf`, `server_context(certificate, key, ca, alpn, client_required=True)`, `client_context`, `peer_name`, `log_keys`, `arlp.in_the_lab()`
Tests: handshake in memory, strict on both sides, TLS 1.2 refused, other CA, no certificate with both kinds of server, wrong name, missing authority key identifier, two names, wildcard.
Verify: `uv run pytest -q tests/unit/crypto`
Commit: `phase1: add keys, the lab CA and strict TLS contexts`

### Task 4: Configuration
Files: create `src/arlp/config.py`, test `tests/unit/test_config.py`
Consumes: `check_name`, `load_public`, `in_the_lab`
Produces: `load(file, kind)`, `Section`, `GatewayConfig`, `IssuerConfig`
Tests: defaults of Section 4.11, unknown and missing keys, all problems in one error, timers that cannot work, `lab` without `ARLP_LAB=1`.
Verify: `uv run pytest -q tests/unit/test_config.py`
Commit: `phase1: add the configuration of gateways and issuers`

### Task 5: Command line
Files: create `src/arlp/{cli,__main__}.py`, `src/arlp/py.typed`, test `tests/unit/test_cli.py`
Produces: `arlp key new FILE`
Tests: a key file with mode 0600 whose public key is printed, a second one refused in one line.
Verify: `uv run arlp --help`
Commit: `phase1: add the arlp command with arlp key new`

### Task 6: CI and documents
Files: create `.github/workflows/ci.yml`, `README.md`, `SECURITY.md`, `docs/README.md`, `docs/decisions.md`, change `pyproject.toml`
Produces: the jobs `unit` and `product`, the decision table D1 to D30 plus what is decided while building
Verify: the first push starts a run
Commit: `phase1: add CI, the decisions, a first README and the security notes`

### Task 7: Phase check and document
Files: create `src/arlp/checks/p1.py`, `docs/phases/phase-01.md`
Produces: `CHECKS` with 11 items
Verify: `make check-p1`, then `make check-all`
Commit: `phase1: add the phase check and the document`
