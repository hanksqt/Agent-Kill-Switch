# Phases

The project is built in 14 phases, and `PROJECT_SPEC.md` describes each of them in Section 6. This page says how far it is. Every phase has a document of its own with its files, the output of its check, its decisions and its problems.

A phase is done when one full round of these four steps has passed:

1. **Check:** `make check-pN` prints what the spec shows, and `make check-all` passes.
2. **Review:** a reviewer who has not seen the work compares it with the phase text, file by file, and tries it with bad input.
3. **CI:** the commit is on `main` and GitHub Actions is green for it.
4. **Fresh clone:** the same check passes in a new clone from GitHub, so nothing works only because of files on my laptop.

The reviewer grades every finding. After a "must fix" or a "should fix" the whole round starts again, with a new reviewer. A "nice to have" gets its fix and its test too, and then the check, CI and the fresh clone run again, but nobody reviews it a second time (decision D79).

| Phase | Document | Commit | Check | Review | CI | Fresh clone |
|---|---|---|---|---|---|---|
| 0 Preflight, repo, tools | [phase-00](phase-00.md) | `2603ad8` | passed | passed | passed | passed |
| 1 Project, layers, CI, keys, certificates | [phase-01](phase-01.md) | `2603ad8` | passed | passed | passed | passed |

## Open

What needs me. Nothing in the repo depends on these.

1. Section 0.2 of the spec asks for a look at the Claude Code setup of this laptop before the first push. Claude Code's own permission check refused to start the scanner, so I have to do it myself, and `main` is already public without it:
   ```
   npx --yes ecc-agentshield@1.6.0 scan
   ```
   It only reads `~/.claude` and prints a report. It is about my laptop, and none of those files are in this repo.
