# Software Quality

The review and test process shared by several personal repositories, and the scripts that check it.

- [Review and test process v0.3](docs/process.md): a tier from the changed files, one review round, capped fix re-reviews, the full suite once on the final head, and a short record. A repository adopts it by pointing to it from its own `AGENTS.md`, which supplies the local parts.
- [Review roles](docs/review-roles.md): checklists for the general reviewer and the specialists.
- [Review-record check](actions/pr-record/action.yml): a GitHub action that fails a pull request whose record is missing or incomplete.
- [Monthly report](tools/process_report.py): how the process is going, written to an issue here by [a scheduled workflow](.github/workflows/process-report.yml).
- [Decisions](docs/decisions): why things are as they are. Decisions 0001 to 0009 are about a quality runner that was [removed](docs/decisions/0013-retire-quality-runner.md).
- [Development standard](docs/development-standard.md): an earlier candidate, kept unchanged. The process replaced its review, re-review, retest, record and adoption rules.

## Use the review-record check

Add `.github/tiers.txt`, the repository's list of sensitive paths ([this repository's](.github/tiers.txt) shows the form), and a workflow like [this one](.github/workflows/pr-record.yml) that calls `orlenko/software-quality/actions/pr-record@main`. To try it on any pull request:

The [review-record check](actions/pr-record/action.yml) enforces the parts of it that a
script can check. A repository adds `.github/tiers.txt` and a workflow like
[this one](.github/workflows/pr-record.yml), calling
`orlenko/software-quality/actions/pr-record@main`. To try it on any pull request:

```sh
python3 -I actions/pr-record/pr_record.py --repo OWNER/NAME --pr N
```

`python3 -I tools/process_report.py OWNER/NAME ...` prints how the process is going.

```sh
python3 -I actions/pr-record/pr_record.py --repo OWNER/NAME --pr N
```

It needs Python 3 and `gh` signed in, and only reads.

## Print the report

```sh
python3 -I tools/process_report.py --days 30 OWNER/NAME ...
```

It reads public repositories only, and prints Markdown.

## Test

```sh
python3 -I -S tools/test.py
python3 -I -S tools/test.py --match pr_record
```

Python 3.11 or newer, no packages. The tests use invented data and no network. CI runs them on Ubuntu and macOS.

Before changing anything, read [AGENTS.md](AGENTS.md) and [HANDOFF.md](HANDOFF.md).

Newly authored material is available under the [MIT license](LICENSE).
