# Security

This is a lab project. I built it to learn, and to show that a stop can be proven. Nobody has audited it, it runs on one laptop, and you should not put it in front of anything real.

## Reporting a problem

Open an issue at https://github.com/hanksqt/Agent-Kill-Switch/issues. Nobody runs this in production, so a public issue does no harm. A failing test helps me most.

## What it does not solve

Section 3.23 of [PROJECT_SPEC.md](PROJECT_SPEC.md) lists the attacks and what prevents each of them. These limits stay:

| ID | Limit |
|---|---|
| L1 | A call that has begun is cut, not undone. Whether a tool stops in the middle is up to the tool |
| L2 | If all issuers go back to old disks at the same time, stops can be lost that were already complete. Never restore all issuers from backups of the same moment. With a single issuer, or with the other one marked as down, one old disk is enough |
| L3 | Whoever has an issuer's signing key can stop everybody, lift that issuer's stops and enroll gateways. The other issuer's stops stay |
| L4 | A tool that answers and then goes on working (MCP's tasks extension, background jobs) is not stopped by closing its connection |
| L5 | The promise does not hold for a tool server without the guard, for a gateway that an attacker runs, or for a copy of a gateway with the same key and certificate |
| L6 | HELLO compares only the clocks of neighbors. Small differences that add up to more than the margin over several hops may go unnoticed |
| L7 | Failing closed is a way to attack: whoever can cut a site off for 10 s stops its agents |

## Keys

1. Private keys are created with mode 600, and `arlp key new` never overwrites a file.
2. Git ignores the folders where keys end up, and `tests/unit/test_hygiene.py` fails if a private key is ever tracked.
3. Logging TLS keys and the `lab` section of a configuration need `ARLP_LAB=1` in the environment.
