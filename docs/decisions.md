# Decisions

Section numbers point to [PROJECT_SPEC.md](../PROJECT_SPEC.md). `[tested]` means that I measured it while planning.

## Made while planning

| ID | Decision | Instead of | Because |
|---|---|---|---|
| D1 | Flood stops from gateway to gateway | A central server that every gateway asks (I measured that: 2 s polling, closed after 10 s) | Polling is a fair alternative and as safe. But a stop takes up to 2 s instead of 0.05 s, "complete" always takes 10.5 s, and every gateway needs a direct way to an issuer. With flooding, a stop takes any way that is left [tested: around the cut link in 14 ms] |
| D2 | Leases that end by themselves | Waiting for answers only | Silence must mean something. It is the only way to be sure about a gateway nobody can reach |
| D3 | Confirmation by reports, in addition to leases | Leases alone | Without reports every stop needs 10.5 s to be certain. With them 0.05 s |
| D4 | 10 s lease, signed every 2 s | 3 s or 60 s | Three leases in a row may get lost and nobody notices. An issuer can restart (2 s) without closing anything |
| D5 | Two issuers, each with its own log and key | One, or a cluster with consensus | With one, a dead issuer closes everything after 10 s. Consensus needs three nodes and stops working in the smaller half of a split network, which is exactly when a stop has to be possible. draft-daniel-ai-agent-internet-architecture-03 also asks to avoid a single kill switch with rights over everything. Two issuers answer half of that: each can still stop everybody, but neither can undo the other |
| D6 | A stop needs all issuers to be complete, but only one to take effect | Any one is enough | The other issuer could still hand out leases that do not cover it |
| D7 | Fail closed | Fail open | A gateway that does not know whether an agent is stopped must not guess. That is a decision for security over availability, and the lease length sets the price |
| D8 | Gateways keep nothing on disk | A database on each | An empty gateway gets everything from its neighbors in milliseconds, and an old disk can never bring back an old state |
| D9 | Issuers write every entry to disk before anybody sees it | Memory and a backup | An issuer that forgets its own entry would use the number twice |
| D10 | Stop by lineage, a claim written by the token service | Stop by `act` | The standards forbid decisions based on earlier actors (Section 2.6) |
| D11 | Stop an agent or a task | Stop single tokens | One agent holds many tokens, and the SOC does not know them. A token id would miss the exchanged ones |
| D12 | A lift needs a person | Lift by an event or after a time | An attacker who can send "all clear" would undo the stop |
| D13 | No language model may stop anything | Let Claude judge the alerts | Text in an alert could talk it into stopping the wrong agent, or none |
| D14 | The gateway cuts running calls and then asks the tool to block what has not begun | Only refuse new calls | A call can take minutes. And a call that waits in front of the tool would begin later |
| D15 | A start limit in every call, checked by a guard at the tool | Trust the gateway's cut | A frozen tool server does not see that the connection is gone. In my test it woke up 1.5 s late and refused all five calls [tested] |
| D16 | The guard is ASGI middleware, a few lines in a Python tool server | Changing the MCP SDK, or a proxy next to every tool | Works with every MCP and A2A server of the official SDKs [tested] |
| D17 | HTTP 401 for "stopped", 503 for "closed" | 403 for both | MCP asks for 401 when a token is no longer valid. "Closed" is no judgment about the agent, it may try again |
| D18 | TCP and TLS 1.3 with certificates on both sides | UDP like OSPF | Delivery, order and identity for free. Session code exists in Agent-Border-Router |
| D19 | Binary format like ABRP, no JSON | JSON or CBOR | Practice for reading and writing protocols, a real dissector, and one way only to write each record, which signatures need |
| D20 | Signatures over the octets as received | Decode, encode again, check | Two encodings of the same thing would then both be valid |
| D21 | The core has no sockets, no clock and no threads | One asyncio program | 10,200 random histories took about 20 minutes of CPU time, and the same code runs in the lab |
| D22 | The tracker is part of the issuer | A separate service | It needs exactly what an issuer holds anyway |
| D23 | A conflict in a log raises an alarm, and each node keeps its version | Everybody closes | One restored disk would otherwise stop every agent in the company. Only the nodes with the other version close, because no lease fits theirs |
| D24 | The token service is an ARLP node like a gateway | Only gateways | A stopped agent should not get new tokens. It is the same core with another door in front |
| D25 | One bait tool that nobody should call | Anomaly detection | The trigger has to be simple and certain. This project is about what happens after it |
| D26 | Baselines run inside the same gateway behind a lab switch | Separate programs | Only the source of the decision differs, so the comparison is fair |
| D27 | Python | Go or Rust | A call takes 2.6 ms through the gateway and 1.4 ms straight [tested]. That is enough for a lab, and the core is easy to test |
| D28 | One package with layers that a test enforces | Several packages in a uv workspace | The parts always change together, and one version number is enough. Section 5.2 has the rule for who may import whom |
| D29 | Package, command and lab are called `arlp` | `aks`, the initials of the repo | Every cloud engineer reads AKS as Azure Kubernetes Service, and `az aks stop` is a real command that stops a cluster |
| D30 | A protocol of its own between the gateways | etcd or Consul: write the stop once, and every gateway watches the key | Both need a majority of their servers for a write, so nobody could stop an agent in the smaller half of a split network. A watch brings the change to a gateway, but the writer does not learn who has acted on it and who is gone. And every gateway needs a way to the cluster. With leases and reports on top it would work, and then it would be this design on another transport [inferred, not tested] |

## Made while building

| ID | Phase | Decision | Instead of | Because |
|---|---|---|---|---|
| D31 | 0 | Every phase has a document in `docs/phases/`, and its README shows how far the project is | Only the plan and the commits | A reader sees what was checked, and with which output. Section 5.1 of the spec has the folder now |
| D32 | 0 | Every phase is built on its own branch and merged without a merge commit | Work on `main` | `main` only gets work that has passed its check, and the history stays a straight line |
| D33 | 0 | `git.remote` prints the current branch and asks whether it has grown from `main` | Whether it is `main` | The check has to work on the branch of a phase too |
| D34 | 0 | `make check-all` gives every phase its own process, and the last line names the phases that failed. From Phase 13 on it starts only `check-p13`, because the line `all` there runs the earlier ones | The check of the newest phase runs all earlier ones, as Section 5.5 had it | Only Phase 13 has such a line. Checks of later phases start a lab, and it has to be gone before the next phase looks |
| D35 | 0 | A check names tests by their path below `tests/`, for example `unit/core/test_log` | Only the file name, as in Agent-Border-Router | The tests mirror `src/arlp` here, so two files can have the same name |
| D36 | 0 | `asyncio_default_fixture_loop_scope = "function"` in `pyproject.toml` | Leaving it out, as Section 5.4 did | pytest-asyncio 1.5.0 warns without it, and warnings are errors here. The spec has the setting now |
| D37 | 1 | The last part of a node's name needs a letter | Any DNS name in lower case | `10.1.1.2` fits the letters of Section 3.2 too. An address must not pass where a name is checked against a certificate. The spec says it now |
| D38 | 1 | A certificate whose only DNS name is a wildcard or has upper case letters identifies nobody | Taking whatever text is there | No node can have such a name, so nothing good would come of comparing it |
| D39 | 1 | Checks between two keys of a configuration run field by field, also when the value of that field is wrong itself | One check of the whole file at the end | pydantic runs that one only when everything else is right, and then not all problems would come in one message |
| D40 | 1 | Numbers in a configuration must be numbers, and an address must be text | pydantic's usual conversions | They turn `port: true` into port 1 and `address: 10` into 0.0.0.10 |
| D41 | 1 | `tests/unit/test_cli.py` | The list of files in Phase 1, which left it out | Step 3 of the same phase wants a test file for every module of layers 1 to 6. The spec lists it now |
| D42 | 0 | The Makefile runs Python with `uv run --frozen` | `uv run`, as Section 5.5 had it | Without the switch uv writes a new `uv.lock` when it does not fit `pyproject.toml`. The line `python` of `check-p0` then sees a file that fits, so it could never fail |
| D43 | 1 | The core may import a short list of modules that only compute, and nothing else of the standard library. Of `arlp` it may only have `arlp.names`, `arlp.wire` and `arlp.crypto.sign` | A list of modules that it must not import, as Section 5.2 had it | That list had `time` and not `datetime`, and `arlp.clock` and `arlp.guard` were open too. A list of what is forbidden is never complete. The spec says it now |
| D44 | 1 | A key that is in a configuration twice is an error | PyYAML's way, where the second one replaces the first without a word | Somebody adds a second block `neighbors`, and the node loses all neighbors of the first one |
| D45 | 1 | `metadata` of a transmitter may be an address without TLS, but only at 127.0.0.1 | https only | Keycloak in Section 7.5 runs without TLS on the same machine. Nobody can stand in between there |
| D46 | 1 | `audience` of a transmitter is always in the configuration | An issuer that creates the stream itself and remembers what it got, which Section 3.22 allowed | Keycloak picks the audience once, when the stream is created, and Section 7.5 leaves that to the setup. An issuer that takes tokens for any audience would take some that were meant for others |
| D47 | 1 | `arlp.lab` may import `httpx2` | Only the packages that Section 5.2 had for it | It comes with the MCP SDK, and the client of that SDK takes one (Section 7.5) |
| D51 | 0 | Every check compares its lines with the ones in `PROJECT_SPEC.md`, and a line that says something else fails | A test that only compares the names of the lines | Section 6 wants all text outside of angle brackets to match. With the names alone, five checks could trade places and all of them passed |
| D52 | 1 | No signature is right for a public key whose point has a small order, and `load_public` refuses such a key | Leaving it to the library, which takes them | With 32 zero octets as the key, one of the first few tries gives a signature that OpenSSL accepts, without any private key. Zeros are what somebody types where a key still has to come. The spec says it now |
| D58 | 1 | Below layer 7, only `arlp.gateway.run` and `arlp.issuer.run` may import `importlib` | Leaving it open to every module, as Section 5.2 did | A module loaded by name does not show up in the test of the layers. These two need it for the lab switches. The spec says it now |
| D59 | 1 | The tree in Section 5.1 shows `results/<scenario>/` as a folder of its own | Naming it only in the text behind `results/` | `test_structure` reads its list of folders from that tree. Without the line, Phase 9 could not have committed a single record |
| D60 | 1 | `test_hygiene` also refuses a file that is only 32 octets in base64, reads what git holds, and takes `KEY.PEM` for `key.pem` | Looking for PEM headers in the files on the disk, as step 8 of Phase 1 had it | `arlp key new` writes a private key without a header. A key that was staged and then deleted is gone from the disk and still in the next commit. The spec says it now |
| D62 | 1 | `pkgutil`, `runpy` and `__import__` count like `importlib` in the test of the layers | Only looking for `importlib`, as D58 had it | They load a module by name too, and the test would not have seen it. The spec says it now |
| D63 | 1 | A configuration that has the same transmitter twice is refused | Letting the first or the last one count | An event names its sender only by `iss`. With two entries it would be a matter of luck which audience and which key it is checked against. The spec says it now |
| D64 | 1 | `load_public` refuses 32 octets that belong to no point of the curve | Leaving it to the library, which only fails when it checks a signature | About half of all typing mistakes give such a key. A gateway with one never opens, and nothing says why |
| D65 | 1 | A configuration in which two issuers have the same key is refused | Taking it, because every signature is right | It happens when somebody copies a key file. Then one stolen key lifts the stops of both issuers, and L3 of the spec promises that the other one's stops stay. The spec says it now |
| D79 | all | Findings that a reviewer grades as "nice to have" are fixed and tested without a new review. "Must fix" and "should fix" still start a new full round | A new round after every finding, as I had it in the beginning | Phases 0 and 1 went through eleven rounds, and the later ones only found small things. The reviewer sets the grade, not the one who built it |
