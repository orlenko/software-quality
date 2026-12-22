# Mechanical checks for the review process

Proposed 2026-12-22 against source baseline `19e215d`. It adds a check that reads a pull request's record, a scheduled report, and continuous integration for this repository. It needs the owner's approval before merge, because it also changes [the process text](../process.md).

## Problem

[Process v0.3](../process.md) works where someone remembers it. The check planned for 2026-11-27 did not run, because nothing started it. It ran on 2026-12-22 instead, on every pull request merged in the public repositories in the 30 days before v0.3 and since:

| Repository | Merged since v0.3 | Mean Codex rounds per change, before → after | No tier recorded | Tier B with no smoke line |
| --- | --- | --- | --- | --- |
| aiq | 87 | 4.0 → 1.8 | 18 | 28 of 39 |
| holos | 39 | 3.1 → 0.4 | 17 | 5 of 11 |
| sprava | 193 | 2.3 → 1.5 | 127 | 21 of 44 |
| skills | 9 | 0.5 → 0.9 | 3 | 3 of 6 |

- Review rounds fell in the three repositories that had many. Median time from first commit to merge did not fall in all of them: aiq 0.6 h → 1.0 h, holos 1.0 h → 0.3 h, sprava 1.1 h → 0.9 h.
- Changes that touch a sensitive path were merged as tier C or with no tier, without the second review that tier B asks for.
- Version-only changes were recorded as C, so the release smoke check was never asked for.
- `Escape:` lines are almost absent. sprava has none, while its pull request descriptions show about eleven fixes for defects found in use. The number this process is judged by is not being collected.

Every one of these is a rule that exists and was not followed. More text will not fix that.

## Decision

1. **A record check**, `actions/pr-record`, a composite action that each repository calls from a short workflow. It reads the pull request's description and changed files and the repository's path list, and fails when the record is missing or claims a lower tier than the files require. It is one Python file with no dependencies, and also runs by hand: `python3 -I actions/pr-record/pr_record.py --repo OWNER/NAME --pr N`.
2. **One path list per repository**, `.github/tiers.txt`, one glob a line. `AGENTS.md` points to it and no longer carries its own copy. The check reads the list from the base branch, so a change cannot loosen the rule it is judged by.
3. **The record lives in the pull request's description**, where the check can read it and an edit starts the check again. `Escape:` becomes a required line whose usual value is `none`.
4. **A monthly report**, `tools/process_report.py`, run by a scheduled workflow here. It repeats the table above for the public repositories and writes it to one issue. No private repository is read.
5. **Continuous integration here.** This repository has 190 tests and nothing ran them.

What the check does not do: judge whether a review was good, read the review, run tests, or decide anything about code. It checks that the required steps were claimed for the right tier. A false claim is still possible; a forgotten step is not.

## Alternatives not taken

- **Extend the runner in this repository.** It is about 5,700 lines, returns "incomplete" for every consumer, and no session has used it. The need is 200 lines.
- **Local hooks.** sprava has good ones, and changes still merged without a record. A hook runs only in a clone that installed it.
- **Work out the tier and write the record automatically.** The tier floor can be computed, but triggers, the reviewer and the smoke result cannot.
- **A bot that comments or labels.** It needs write access and produces noise. A failed check with a clear message does the same.

## Failure behavior

A missing or malformed path list, an API error, or more changed files than the API returns is a failed check with the reason in the log, never a pass. The action has read-only permissions, checks out no code, and treats the description, the file names and the list as data.

## Rollout

Each repository gets one change: `.github/tiers.txt`, the caller workflow pinned to a commit of this repository, and the shortened block in `AGENTS.md`. After it has passed on a few changes, the owner makes it a required check. Until then it reports and blocks nothing.
