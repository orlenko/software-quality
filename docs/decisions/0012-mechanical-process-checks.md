# Mechanical checks for the review process

Proposed 2026-12-22 against source baseline `19e215d`. It adds a check that reads a pull request's record, a scheduled report, and continuous integration for this repository. It needs the owner's approval before merge, because it also changes [the process text](../process.md).

## Problem

[Process v0.3](../process.md) works where someone remembers it. The check planned for 2026-11-27 did not run, because nothing started it. It ran on 2026-12-22 instead, on every pull request merged in the public repositories in the 30 days before v0.3 and since:

| Repository | Merged since v0.3 | Mean Codex rounds per change, before → after | No tier named | Touch a sensitive path | Of those, not named as B | Of those, no mention of smoke |
| --- | --- | --- | --- | --- | --- | --- |
| aiq | 87 | 4.0 → 1.8 | 8 | 21 | 0 | 7 |
| holos | 39 | 3.1 → 0.4 | 12 | 11 | 0 | 5 |
| sprava | 193 | 2.3 → 1.5 | 122 | 102 | 66 | 76 |
| skills | 9 | 0.5 → 0.9 | 1 | 7 | 0 | 3 |

A tier counts as named when "tier B" or the like appears anywhere in the description, comments or commit messages. "Touch a sensitive path" applies each repository's own path list to the changed files.

- Review rounds fell in the three repositories that had many. Median time from first commit to merge did not fall in all of them: aiq 0.6 h → 1.0 h, holos 1.0 h → 0.3 h, sprava 1.1 h → 0.9 h.
- In sprava, two thirds of the changes to sensitive paths name no tier, so nobody can tell whether they got the second review that tier B asks for.
- Some version-only changes were recorded as C, so the release smoke check was never asked for.
- `Escape:` lines are almost absent: 8 in these 328 changes, none in sprava, where several descriptions report fixing something found in use. The number this process is judged by is not being collected.

Every one of these is a rule that exists and was not followed. More text will not fix that.

## Decision

1. **A review-record check**, `actions/pr-record`: a composite action that each repository calls from a short workflow, and one Python file with no dependencies that also runs by hand (`python3 -I actions/pr-record/pr_record.py --repo OWNER/NAME --pr N`). It reads the pull request's description and changed files and the repository's path list. [The process text](../process.md#checks) lists what it fails on.
2. **One path list per repository**, `.github/tiers.txt`, one glob a line. `AGENTS.md` points to it and carries no copy. The list on the default branch applies; a change can add paths to it and cannot loosen it. An entry that matches no file fails, so a rename cannot drop a file from the list unnoticed.
3. **The record lives in the pull request's description**, where an edit starts the check again.
4. **`Escape:` takes one of a few answers**, and a bare "none" is refused.
5. **A monthly report**, `tools/process_report.py`, run by a scheduled workflow that writes to one issue. It refuses a repository that is not public.
6. **Continuous integration here.** This repository has about 200 tests and nothing ran them.

## Alternatives not taken

- **Extend the runner in this repository.** It is about 5,700 lines, returns "incomplete" for every consumer, and no session has used it. The need is under 300 lines.
- **Local hooks.** sprava has good ones, and changes still merged without a record. A hook runs only in a clone that installed it.
- **Work out the tier and write the record automatically.** The tier floor can be computed, but triggers, the reviewer and the smoke result cannot.
- **A bot that comments or labels.** It needs write access and produces noise. A failed check with a clear message does the same.

## Failure behavior

A missing or malformed path list, an API error, or an incomplete answer from GitHub is a failed check with the reason in the log, never a pass. The action has read-only permissions, checks out no code from the change, and treats the description, file names and list as data. The workflow file itself comes from the change, so someone who edits it can get past the check; that edit is visible in the diff.

The callers follow this repository's `main` and are not pinned to a commit. The action holds a read-only token and no code, so the worst a bad change here can do is a wrong pass or a wrong failure, and one fix reaches every repository without a pull request in each. That is why `actions/**` is tier B here and CI is required on it.

## Critique

One independent critique was made before the code was finished, against the consumers' scripts and recent changes. Taken from it:

- Release needs only its tier line before merge, because the artifact does not exist yet. The website repository is left out: its publisher opens and merges its own pull request within seconds, and a check would stop a release half way.
- Version-only changes are decided before the path list, or every sprava version bump would be B.
- The `Full suite:` line is not checked. Where CI runs the suite, the suite itself is required.
- `Reviewed:` needs a commit and a named reviewer. Repositories that name two reviewers for B need two.
- Additions to the list in the change under review count. Entries that match nothing fail.
- No rule for flags. The one group of paths that uses it stays a reviewer's question.
- No trial period in which the check reports and blocks nothing: a check nobody has to pass is the problem being fixed.

Not taken: asking for `Escape:` only when the title says "fix". Titles of fixes in sprava read "Let weekly cleanup leave cloud-only backup data in place"; most would be missed. The line is always asked for and has no default answer.

## Review

Round 1 found six blockers, among them that stating Release skipped the review. The review of the fixes found two more, both in code that tried to understand free text on `Reviewed:` lines ("no blockers but the hosted review is still running"). The design changed instead of gaining another case: the line has a fixed form and the names of reviewers are declared, so there was no sentence to interpret.

Two more rounds then found blockers in the rules for that form: which result may follow which, in what order, and when the owner's line settles one. On 2026-12-23 the owner chose to stop there. The check now asks only that a line names a commit and a declared reviewer, and leaves the result to people. The cost is that it no longer notices an open blocker or a fix that nobody reviewed.

## Rollout

Each repository gets one change: `.github/tiers.txt`, the caller workflow, and the shorter block in `AGENTS.md`. The owner then makes the check required. Order: sprava, where most of the gap is, then aiq, holos and skills.
