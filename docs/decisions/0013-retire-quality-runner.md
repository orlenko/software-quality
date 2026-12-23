# Retire the quality runner

Proposed 2026-12-23. It takes effect when the owner merges it.

## Problem

Decisions 0001 to 0009 built a runner that would check a change against a repository's configuration and report pass, fail or incomplete. Every consumer kept its checks turned off, so its only possible answer was "incomplete". A search on 2026-12-23 found no hook, workflow, script or agent session that called it, and no report it had written. It was about 5,700 lines of code and most of this repository's tests and documents.

## Decision

Remove the runner: its package, launchers, schemas, adapters, reviewer controller, fixtures, examples, builders, tests, contracts and evidence records, and this repository's own `.quality/` configuration.

These stay:

- [the review and test process](../process.md), the [review roles](../review-roles.md) and the retired v0.2 pages;
- [the review-record check and the monthly report](0012-mechanical-process-checks.md), with their tests;
- these decisions, as history. Links in them to removed files now point to a commit that has them;
- [the development standard](../development-standard.md), unchanged. It says it is frozen as runner policy 0.1. With no runner, nothing depends on its bytes, and the owner may drop or edit it in another change.

All of the runner can be read at [`19e215d`](https://github.com/orlenko/software-quality/tree/19e215dae26acd1bd14454825908fea60612cd94), the head of `main` before decision 0012. Repositories that pinned an earlier commit can still read it there.

## Alternatives not taken

- **Keep it unmaintained.** Each reader, human or agent, has to learn that it does nothing, and its tests cost time on every change.
- **Turn its checks on.** The review-record check covers the need that was found, in about 320 lines, and each repository's own CI and hooks run its tests.
