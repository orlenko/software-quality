"""Check that a pull request's description carries the review record its files require.

Runs as a GitHub Action and by hand:
    python3 -I pr_record.py --repo OWNER/NAME --pr N
Rules: docs/process.md. Reads only: the description, the changed files, the
names of all files, and the path list. All are data; nothing in them is executed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

LIST_PATH = ".github/tiers.txt"
MAX_FILES = 3000  # GitHub returns no more for one pull request.
ORDER = ["DOCS", "RELEASE", "C", "B", "A"]  # Release is only for version lines, so next to code it is C.
SHOW = {"DOCS": "Docs", "RELEASE": "Release"}
REQUIRED = {"A": ("Reviewed", "Smoke", "Escape"), "B": ("Reviewed", "Smoke", "Escape"), "C": ("Reviewed", "Escape")}
ESCAPE = (
    "write `not a fix`, or `found by review` or `found by tests`, or, for a defect found by using the product, "
    "the change that introduced it (`#123`, a commit, or `unknown`) and its tier"
)
# Fixed forms, so that nothing here has to guess what a sentence means. Notes go on lines of their own.
# Eight digits that start with 20 are a date, not a commit.
REVIEW = re.compile(
    r"(?!20\d{6} )(?P<commit>[0-9a-f]{7,40}) by (?P<who>[a-z][a-z0-9-]*), "
    r"(?:(?P<fixes>fixes only, )?(?P<result>no blockers|blockers fixed|blockers rejected|blockers open)|(?P<accepted>accepted))", re.I,
)
QUOTA = re.compile(r"(?P<who>[a-z][a-z0-9-]*) out of quota", re.I)
PENDING = re.compile(r"pending, due (?!<).*\d.*", re.I)  # a time or a date, not the unfilled form
SWITCHES = ("ships-on-merge", "two-reviewers-for-B")
# These instruct agents, gate merges or ship inside a product, so they are never only documentation.
NEVER_DOCS = re.compile(
    r"(^|/)(AGENTS|CLAUDE|GEMINI|SKILL|instructions)\.md$"
    r"|(^|/)(agents|commands|skills|prompts|hooks|\.github|\.claude|\.codex|\.agents)/"
    r"|(^|/)(Sources|src|Resources|templates|plugins)/(?!(.*/)?(README|CHANGELOG)\.md$)",
    re.I,
)
PLACEHOLDER = re.compile(r"(tbd|todo|pending|later|to follow|in progress)\b|\W*$", re.I)
NOT_AN_ESCAPE = re.compile(r"(not a fix|found by reviews?|found by tests?)\b", re.I)
CAUSE = re.compile(r"#\d+|\b[0-9a-f]{7,40}\b|\bunknown\b", re.I)
FIELD = re.compile(r"^[\s>*_`-]*(tier|reviewed|rejected|smoke|escape)\b[*_`]*\s*:[*_`]*\s*(.*)$", re.I)


class Problem(Exception):
    """The check cannot reach a verdict. Always a failure, never a pass."""


def expand(glob: str) -> list[str]:
    found = re.search(r"\{([^{}]*)\}", glob)
    if not found:
        return [glob]
    return [
        path
        for choice in found.group(1).split(",")
        for path in expand(glob[: found.start()] + choice + glob[found.end():])
    ]


def compile_glob(glob: str) -> re.Pattern[str]:
    """`*` stays inside one folder; `**` crosses folders."""
    out, index = "", 0
    while index < len(glob):
        if glob.startswith("**/", index):
            out, index = out + "(?:.*/)?", index + 3
        elif glob.startswith("**", index):
            out, index = out + ".*", index + 2
        else:
            out += "[^/]*" if glob[index] == "*" else re.escape(glob[index])
            index += 1
    return re.compile(out + r"\Z")


class Rules:
    """Lines: `B <glob>`, `skip <glob>`, `release <glob> <regex>`, `reviewer <name>`, or a switch.

    `skip` files never raise a change to B. A `release` file is version-only when
    every changed line matches the regex. `ships-on-merge`: a review may not be
    pending at merge. `two-reviewers-for-B`: tier B takes a whole review from
    two of the named reviewers.
    """

    def __init__(self, text: str, proposed: str = ""):
        """`proposed` is the change's own list: it can add `B` paths, nothing else."""
        self.entries: list[tuple[str, str, re.Pattern[str], re.Pattern[str] | None]] = []
        self.switches: set[str] = set()
        self.reviewers: set[str] = set()
        for source, wanted in ((text, True), (proposed, False)):
            for number, raw in enumerate(source.splitlines(), 1):
                line = raw.strip()
                if line and not line.startswith("#") and (wanted or line.startswith("B ")):
                    self._add(line, number)
        if not any(kind == "B" for kind, *_ in self.entries):
            raise Problem(f"{LIST_PATH} names no tier B path")
        if not self.reviewers:
            raise Problem(f"{LIST_PATH} names no reviewer")

    def _add(self, line: str, number: int) -> None:
        if line in SWITCHES:
            self.switches.add(line)
            return
        named = re.fullmatch(r"reviewer\s+([a-z][a-z0-9-]*)", line)
        if named and named.group(1) != "owner":
            self.reviewers.add(named.group(1))
            return
        parts = line.split(None, 2 if line.startswith("release") else 1)
        kind = parts[0]
        if kind not in ("B", "skip", "release") or len(parts) != (3 if kind == "release" else 2):
            raise Problem(f"{LIST_PATH} line {number} is not understood: {line!r}")
        try:
            pattern = re.compile(parts[2]) if kind == "release" else None
        except re.error as exc:
            raise Problem(f"{LIST_PATH} line {number}: bad pattern: {exc}") from exc
        self.entries += [(kind, glob, compile_glob(glob), pattern) for glob in expand(parts[1])]

    def _match(self, kind: str, path: str) -> bool:
        return any(k == kind and glob.match(path) for k, _, glob, _ in self.entries)

    def unmatched(self, paths: list[str]) -> list[str]:
        """Patterns that name no file: after a rename they protect nothing."""
        return sorted({
            text for kind, text, glob, _ in self.entries
            if kind != "skip" and not any(glob.match(path) for path in paths)
        })

    def tier(self, changed: dict) -> str:
        paths = [changed["filename"]] + [p for p in [changed.get("previous_filename")] if p]
        if self._version_only(changed):
            return "RELEASE"
        if any(self._match("B", path) and not self._match("skip", path) for path in paths):
            return "B"
        if all(path.lower().endswith(".md") and not NEVER_DOCS.search(path) for path in paths):
            return "DOCS"
        return "C"

    def _version_only(self, changed: dict) -> bool:
        patterns = [p for k, _, glob, p in self.entries if k == "release" and glob.match(changed["filename"])]
        if not patterns or changed.get("status") != "modified" or not changed.get("patch"):
            return False
        lines = [
            line[1:] for line in changed["patch"].split("\n")
            if line[:1] in "+-" and line[1:].strip()
        ]
        return bool(lines) and all(any(p.search(line) for p in patterns) for line in lines)


def floor(rules: Rules, files: list[dict]) -> tuple[str, list[str]]:
    """The lowest tier the files allow, and the files that set it."""
    tiers = {changed["filename"]: rules.tier(changed) for changed in files}
    if not tiers:
        raise Problem("the pull request changes no files")
    found = set(tiers.values())
    lowest = max(found, key=ORDER.index)
    return lowest, sorted(name for name, tier in tiers.items() if tier == lowest)


def record(body: str) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    for line in re.sub(r"<!--.*?-->", "", body, flags=re.S).splitlines():
        # The one-line form separates fields with "|".
        for part in re.split(r"\s\|\s", line):
            found = FIELD.match(part)
            if found:
                value = found.group(2).strip().strip("*_`").strip()
                if value and not value.startswith("<"):  # an unfilled template
                    fields.setdefault(found.group(1).capitalize(), []).append(value)
    return fields


def review_form(rules: Rules) -> str:
    names = " | ".join(sorted(rules.reviewers))
    return f"`Reviewed: <commit> by <{names}>, <no blockers | blockers fixed | blockers rejected | blockers open>`"


def reviewed(rules: Rules, tier: str, lines: list[str], rejected: bool = False) -> str | None:
    """What is wrong with the `Reviewed:` lines, if anything. `rejected`: the record has a `Rejected:` line."""
    form = review_form(rules)
    done, away, waits_from = [], set(), None
    for line in (re.sub(r"[`*]", "", line).strip().rstrip(".") for line in lines):
        if PENDING.fullmatch(line):
            waits_from = len(done)
            continue
        found, quota = REVIEW.fullmatch(line), QUOTA.fullmatch(line)
        who = (found or quota).group("who").lower() if found or quota else ""
        if quota and who in rules.reviewers:
            away.add(who)
        elif found and (who == "owner" if found["accepted"] else who in rules.reviewers):
            done.append(found)
        else:
            return f"this `Reviewed:` line is not in the form {form} (notes go on their own lines): {line[:100]!r}"

    def whole(reviews: list) -> set[str]:
        return {found["who"].lower() for found in reviews if found["result"] and not found["fixes"]}

    if waits_from is not None and not whole(done[waits_from:]):
        # Stop rule 11: only tier C, only where a merge does not ship, and only when nobody could review.
        if tier == "C" and "ships-on-merge" not in rules.switches and not done:
            return None
        return f"a review is still pending, and this change waits for it. When it is done, add its line below: {form}"
    if not done:
        return f"no finished review: {form}"
    results, last = {(found["result"] or "").lower() for found in done}, done[-1]
    if "blockers rejected" in results:
        if not rejected:
            return "a rejected blocker needs its reason: `Rejected: <finding>: <one-line reason>; reviewer marked it blocker`"
        if tier != "C" and not last["accepted"]:
            return "in this tier only the owner may reject a blocker, on the last line: `Reviewed: <commit> by owner, accepted`"
    if "blockers open" in results and not last["accepted"]:
        return (
            "an open blocker blocks the merge: fix it, or record that the owner accepted it, on the last line: "
            "`Reviewed: <commit> by owner, accepted`"
        )
    if "blockers fixed" in results and not last["accepted"]:
        if not last["fixes"] or last["result"].lower() == "blockers fixed":
            return (
                "a fix to a blocker needs a review of the fix, on the last line: "
                "`Reviewed: <commit> by <reviewer>, fixes only, no blockers`"
            )
    if not whole(done):
        return f"no review of the whole change: {form}"
    if tier == "B" and "two-reviewers-for-B" in rules.switches:
        available = rules.reviewers - (away - whole(done))
        if len(whole(done)) < min(2, len(available)):
            return (
                f"tier B takes two reviewers here, one line each: {form}. "
                "One is enough only when every other reviewer has a line `Reviewed: <reviewer> out of quota`"
            )
    return None


def check(rules: Rules, files: list[dict], body: str) -> tuple[str, list[str]]:
    lowest, because = floor(rules, files)
    if lowest == "DOCS":
        return lowest, []
    fields = record(body or "")
    named = ", ".join(because[:5]) + (f" and {len(because) - 5} more" if len(because) > 5 else "")
    line = fields.get("Tier", [""])[-1]
    stated = re.match(r"(release|docs|a|b|c)\b", line, re.I)
    if not stated:
        return lowest, [
            f"the description has no `Tier:` line; the changed files make it at least {SHOW.get(lowest, lowest)} ({named})"
        ]
    problems: list[str] = []
    tier = stated.group(1).upper()
    if ORDER.index(tier) < ORDER.index(lowest):
        problems.append(
            f"the description says tier {SHOW.get(tier, tier)}, but these files make it at least "
            f"{SHOW.get(lowest, lowest)}: {named}"
        )
        tier = lowest
    triggers = re.search(r"\btriggers?:\s*([^;|]*[^;|\s])", line, re.I)
    if not triggers or triggers.group(1).startswith("<"):
        problems.append("the `Tier:` line must say which triggers the change matches: `Tier: C; triggers: none`")
    elif tier in ("C", "RELEASE") and not re.match(r"(none|no|n/a)\b", triggers.group(1), re.I):
        problems.append(f"a change that matches a trigger is tier B, and this one names: {triggers.group(1)[:80]}")
    for name in REQUIRED.get(tier, ()):
        if name not in fields:
            how = {"Reviewed": review_form(rules), "Smoke": "the items run and their result, or why none", "Escape": ESCAPE}
            problems.append(f"tier {tier} needs a `{name}:` line: {how[name]}")
    if tier in REQUIRED and "Reviewed" in fields:
        problems += filter(None, [reviewed(rules, tier, fields["Reviewed"], "Rejected" in fields)])
    for name in set(REQUIRED.get(tier, ())) & {"Smoke", "Escape"} & set(fields):
        if PLACEHOLDER.match(fields[name][-1]):
            problems.append(f"`{name}:` is not filled in: {fields[name][-1][:80]!r}")
    escape = fields.get("Escape", [""])[-1]
    if tier in REQUIRED and escape and not PLACEHOLDER.match(escape):
        if not NOT_AN_ESCAPE.match(escape) and not CAUSE.search(escape):
            problems.append(f"`Escape:` has no such answer as {escape[:80]!r}: {ESCAPE}")
    return tier, problems


def api(path: str, *, raw: bool = False) -> object:
    command = ["gh", "api", path]
    if raw:
        command += ["-H", "Accept: application/vnd.github.raw+json"]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise Problem(f"GitHub did not answer {path}: {done.stderr.strip()[:300]}")
    return done.stdout if raw else json.loads(done.stdout)


def load(repo: str, number: int) -> tuple[Rules, list[dict], str]:
    pull = api(f"repos/{repo}/pulls/{number}")
    if pull["changed_files"] > MAX_FILES:
        raise Problem(f"more than {MAX_FILES} changed files; split the change")
    files: list[dict] = []
    for page in range(1, MAX_FILES // 100 + 1):
        batch = api(f"repos/{repo}/pulls/{number}/files?per_page=100&page={page}")
        files += batch
        if len(batch) < 100:
            break
    if len(files) != pull["changed_files"]:
        raise Problem(f"GitHub listed {len(files)} of {pull['changed_files']} changed files")
    head, default = pull["head"]["sha"], pull["base"]["repo"]["default_branch"]
    accepted, proposed = path_list(repo, default), path_list(repo, head)
    if accepted is None and proposed is None:
        raise Problem(f"there is no {LIST_PATH}")
    if proposed is not None:
        tree = api(f"repos/{repo}/git/trees/{head}?recursive=1")
        if tree.get("truncated"):
            raise Problem("GitHub did not list every file")
        gone = Rules(proposed).unmatched([item["path"] for item in tree["tree"]])
        if gone:
            raise Problem(f"{LIST_PATH} names files that do not exist (renamed or removed?): {', '.join(gone)}")
    rules = Rules(proposed) if accepted is None else Rules(accepted, proposed or "")
    return rules, files, pull["body"] or ""


def path_list(repo: str, ref: str) -> str | None:
    try:
        return str(api(f"repos/{repo}/contents/{LIST_PATH}?ref={ref}", raw=True))
    except Problem as exc:
        if "HTTP 404" in str(exc):
            return None
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--pr", type=int)
    args = parser.parse_args()
    number = args.pr
    if number is None and os.environ.get("GITHUB_EVENT_PATH"):
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
            number = json.load(stream).get("pull_request", {}).get("number")
    if not args.repo or not number:
        parser.error("name a pull request with --repo and --pr")
    try:
        tier, problems = check(*load(args.repo, number))
    except Problem as exc:
        tier, problems = "", [str(exc)]
    mark = "::error title=Review record::" if os.environ.get("GITHUB_ACTIONS") else "pr-record: "
    for problem in problems:
        print(mark + re.sub(r"[\r\n]+", " ", problem))  # a file name may hold a newline
    if problems:
        print("The record's form is in https://github.com/orlenko/software-quality/blob/main/docs/process.md#record")
        print("Editing the description runs this check again.")
        return 1
    print(f"pr-record: tier {SHOW.get(tier, tier)}, record complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
