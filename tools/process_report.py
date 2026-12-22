"""How the review process is going, from merged pull requests in public repositories.

    python3 -I tools/process_report.py --days 30 orlenko/aiq orlenko/holos ...
Prints Markdown. Reads pull requests through `gh`; writes nothing.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import importlib.util
import json
from pathlib import Path
import statistics
import re
import subprocess
import sys

_PATH = Path(__file__).resolve().parents[1] / "actions" / "pr-record" / "pr_record.py"
_SPEC = importlib.util.spec_from_file_location("pr_record", _PATH)
pr_record = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pr_record)

REVIEWER = "chatgpt-codex-connector"
QUERY = """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){visibility
 pullRequests(states:MERGED,first:25,after:$after,orderBy:{field:UPDATED_AT,direction:DESC}){pageInfo{hasNextPage endCursor}
 nodes{number title body createdAt mergedAt updatedAt files(first:100){nodes{path}}
 commits(first:100){nodes{commit{authoredDate}}} head:commits(last:1){nodes{commit{statusCheckRollup{contexts(first:100){nodes{__typename
  ... on CheckRun{name conclusion startedAt checkSuite{workflowRun{event workflow{name}}}} ... on StatusContext{context state createdAt}}}}}}}
 reviews(first:100){nodes{author{login} commit{oid}}} comments(first:100){nodes{author{login} body}}}}}}"""


def moment(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def merged(repo: str, since: dt.datetime) -> list[dict]:
    owner, name = repo.split("/")
    rows: list[dict] = []
    after = None
    while True:
        command = ["gh", "api", "graphql", "-f", f"query={QUERY}", "-F", f"owner={owner}", "-F", f"name={name}"]
        if after:
            command += ["-F", f"after={after}"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise SystemExit(f"{repo}: {done.stderr.strip()[:300]}")
        found = json.loads(done.stdout)["data"]["repository"]
        if found["visibility"] != "PUBLIC":
            raise SystemExit(f"{repo} is not public; this report is")
        page = found["pullRequests"]
        rows += [row for row in page["nodes"] if moment(row["mergedAt"]) >= since]
        if not page["pageInfo"]["hasNextPage"] or not page["nodes"] or moment(page["nodes"][-1]["updatedAt"]) < since:
            return rows
        after = page["pageInfo"]["endCursor"]


def forgotten(repo: str, before: dt.datetime) -> list[str]:
    """Open pull requests, drafts aside, that nobody has touched since `before`."""
    done = subprocess.run(
        ["gh", "pr", "list", "-R", repo, "--state", "open", "--limit", "200", "--json", "number,title,isDraft,updatedAt"],
        capture_output=True, text=True, timeout=120,
    )
    if done.returncode:
        raise SystemExit(f"{repo}: {done.stderr.strip()[:300]}")
    return [
        f"{repo}#{row['number']}, {row['title'][:80]} (since {row['updatedAt'][:10]})"
        for row in json.loads(done.stdout) if not row["isDraft"] and moment(row["updatedAt"]) < before
    ]


def rounds(row: dict) -> int:
    """Hosted review rounds: heads with findings, plus clean results, which arrive as comments."""
    def by_reviewer(item: dict) -> bool:
        return ((item.get("author") or {}).get("login") or "").startswith(REVIEWER)
    heads = {item["commit"]["oid"] for item in row["reviews"]["nodes"] if by_reviewer(item) and item.get("commit")}
    return len(heads) + sum(by_reviewer(item) for item in row["comments"]["nodes"])


def hours(row: dict) -> float:
    started = [moment(item["commit"]["authoredDate"]) for item in row["commits"]["nodes"]] + [moment(row["createdAt"])]
    return (moment(row["mergedAt"]) - min(started)).total_seconds() / 3600


def path_list(repo: str) -> "pr_record.Rules | None":
    try:
        return pr_record.Rules(pr_record.api(f"repos/{repo}/contents/{pr_record.LIST_PATH}", raw=True))
    except pr_record.Problem:
        return None


def ran_red(row: dict) -> bool:
    """Whether the newest run of some check on the merged head failed. Editing a description runs one again."""
    newest: dict[tuple, tuple[str, str]] = {}
    for item in row["head"]["nodes"]:
        for run in ((item["commit"]["statusCheckRollup"] or {}).get("contexts") or {}).get("nodes") or []:
            if run["__typename"] == "CheckRun":
                source = (run["checkSuite"] or {}).get("workflowRun") or {}
                key = (run["name"], (source.get("workflow") or {}).get("name"), source.get("event"))
                when, result = run["startedAt"] or "", run["conclusion"] or ""
            else:
                key, when, result = (run["context"],), run["createdAt"], run["state"]
            if when and moment(when) <= moment(row["mergedAt"]):
                newest[key] = max(newest.get(key, ("", "")), (when, result))
    return any(result in ("FAILURE", "ERROR", "TIMED_OUT") for _, result in newest.values())


def summary(repo: str, rows: list[dict], rules: "pr_record.Rules | None") -> tuple[str, list[str]]:
    name = repo.split("/")[1]
    if not rows:
        return f"| {name} | 0 | | | | | | |", []
    escapes, sensitive, red, unsmoked = [], 0, [], []
    for row in rows:
        fields = pr_record.record(row["body"] or "")
        cause, tier = fields.get("Escape", [""])[-1], fields.get("Tier", [""])[-1]
        # Records from before the check also say "none".
        if cause and not pr_record.NOT_AN_ESCAPE.match(cause) and not re.match(r"(none|no|n/a)\b", cause, re.I):
            escapes.append(f"{repo}#{row['number']}, {row['title'][:80]}: {cause[:160]}")
        if ran_red(row):
            red.append(f"{repo}#{row['number']}")
        everything = "\n".join([row["body"] or "", *(item["body"] for item in row["comments"]["nodes"])])
        if tier.lower().startswith("release") and "Smoke" not in pr_record.record(everything):
            unsmoked.append(f"{repo}#{row['number']}")
        # The record check only lets a version-only change call itself Release; the patch is not read here.
        if rules and row["files"]["nodes"] and not tier.lower().startswith("release"):
            sensitive += pr_record.floor(rules, [{"filename": item["path"]} for item in row["files"]["nodes"]])[0] == "B"
    share = f"{round(100 * sensitive / len(rows))}%" if rules else "no list"
    return (
        f"| {name} | {len(rows)} | {statistics.mean(map(rounds, rows)):.1f} | {statistics.median(map(hours, rows)):.1f} "
        f"| {share} | {' '.join(red) or 'none'} | {' '.join(unsmoked) or 'none'} | {len(escapes)} |"
    ), escapes


def report(repos: list[str], days: int, today: dt.datetime) -> str:
    since = today - dt.timedelta(days=days)
    with ThreadPoolExecutor(4) as pool:
        data = list(pool.map(lambda repo: (repo, merged(repo, since), path_list(repo)), repos))
        waiting = list(pool.map(lambda repo: forgotten(repo, today - dt.timedelta(days=14)), repos))
    lines, escapes = [], []
    for repo, rows, rules in data:
        line, found = summary(repo, rows, rules)
        lines.append(line)
        escapes += found
    return "\n".join([
        f"Merged {since:%Y-%m-%d} to {today:%Y-%m-%d}.", "",
        "| Repository | Merged | Hosted review rounds, mean | First commit to merge, median h | Touch a sensitive path | Merged with a failed check | Release without a smoke result | Escapes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |", *lines, "",
        "**Escapes** (defects found by use, from the records):", "",
        *([f"- {item}" for item in escapes] or ["- none recorded"]), "",
        "**Open and untouched for 14 days**:", "",
        *([f"- {item}" for items in waiting for item in items] or ["- none"]), "",
        "What to act on:", "",
        "- Open and untouched: merge it or close it.",
        "- Merged with a failed check: the check is not required there, or was bypassed.",
        "- More than half of the changes on sensitive paths: the list has grown too wide; propose a trim.",
        "- Two escapes from one area: propose it as a sensitive path or a round-1 question.",
        "- No escapes at all in a busy month is more likely missing data than good news.", "",
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repos", nargs="+", metavar="OWNER/NAME")
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    print(report(args.repos, args.days, dt.datetime.now(dt.timezone.utc)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
