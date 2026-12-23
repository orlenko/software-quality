# Maintainer handoff

What this repository holds and what a new maintainer session needs to know. The rules are in [AGENTS.md](AGENTS.md).

## What is here

- `docs/process.md` is the [review and test process v0.3](docs/process.md). Other repositories link to it on `main`, so a merge here changes their rules at once. The owner approves each change to it.
- `actions/pr-record` checks a pull request's record. Other repositories call it at `@main`, so a merge here changes their check at once. That is why it is tier B.
- `tools/process_report.py` measures the process each month and writes to the "Process report" issue. It refuses a repository that is not public.
- `tests/` covers both scripts. `python3 -I -S tools/test.py` runs them.
- `docs/decisions/` is history. Add a decision; do not rewrite an old one.

## What was here

A quality runner with configuration in each consumer's `.quality/` folder. Nothing used it, and [decision 0013](docs/decisions/0013-retire-quality-runner.md) removed it. That decision links the last commit that had it.

## Scope

Personal projects only. Keep employer and client references, private repositories' names and private material out of files, commits, issues and reviews.
