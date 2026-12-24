"""The monthly process report. Every pull request here is invented."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import process_report as report  # noqa: E402

NOW = dt.datetime(2030, 2, 1, tzinfo=dt.timezone.utc)


def ran(name, conclusion, at, event="pull_request"):
    source = {"workflowRun": {"event": event, "workflow": {"name": "checks"}}}
    return {"__typename": "CheckRun", "name": name, "conclusion": conclusion, "startedAt": f"2030-01-20T{at}:00Z", "checkSuite": source}


def pull(number=1, body="", comments=(), checks=(), path="a.py", merged="2030-01-20T12:00:00Z"):
    return {
        "number": number, "title": f"Change {number}", "body": body, "createdAt": "2030-01-20T10:00:00Z",
        "mergedAt": merged, "updatedAt": merged, "files": {"nodes": [{"path": path}]},
        "commits": {"nodes": [{"commit": {"authoredDate": "2030-01-20T08:00:00Z"}}]},
        "head": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"nodes": list(checks)}}}}]},
        "reviews": {"nodes": [{"author": {"login": report.REVIEWER}, "commit": {"oid": "a" * 40}}]},
        "comments": {"nodes": [{"author": {"login": who}, "body": text} for who, text in comments]},
    }


def answers(visibility="PUBLIC", pulls=(), waiting=()):
    def run(command, **_):
        if command[1] == "pr":
            return subprocess.CompletedProcess(command, 0, json.dumps(list(waiting)), "")
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": list(pulls)}
        data = {"data": {"repository": {"visibility": visibility, "pullRequests": page}}}
        return subprocess.CompletedProcess(command, 0, json.dumps(data), "")
    return mock.patch.object(report.subprocess, "run", run)


class ReportTests(unittest.TestCase):
    def row(self, *pulls, rules=None):
        line, escapes = report.summary("o/r", list(pulls), rules)
        return [cell.strip() for cell in line.strip("|").split("|")], escapes

    def test_a_private_repository_is_refused(self):
        with answers("PRIVATE"), self.assertRaisesRegex(SystemExit, "not public"):
            report.merged("o/r", NOW)

    def test_only_the_window_is_counted(self):
        with answers(pulls=[pull(1), pull(2, merged="2029-12-01T00:00:00Z")]):
            self.assertEqual([row["number"] for row in report.merged("o/r", NOW - dt.timedelta(days=30))], [1])

    def test_the_numbers_of_a_row(self):
        rules = report.pr_record.Rules("reviewer astra\nB secret/**")
        cells, _ = self.row(pull(1, path="secret/a.py", checks=[ran("test", "FAILURE", "09:00")]), pull(2, comments=[(report.REVIEWER, "clean")]), rules=rules)
        self.assertEqual(cells, ["r", "2", "1.5", "4.0", "50%", "o/r#1", "none", "0"])

    def test_the_newest_run_of_a_check_counts(self):
        edited = [ran("pr-record", "FAILURE", "09:00"), ran("pr-record", "CANCELLED", "09:01"), ran("pr-record", "SUCCESS", "09:02")]
        broken = [ran("test", "SUCCESS", "09:00"), ran("test", "FAILURE", "09:05")]
        status = [{"__typename": "StatusContext", "context": "build", "state": "FAILURE", "createdAt": "2030-01-20T09:00:00Z"}]
        self.assertEqual([report.ran_red(pull(checks=runs)) for runs in (edited, broken, status, [])], [False, True, True, False])
        repaired = [ran("test", "FAILURE", "09:00"), ran("test", "SUCCESS", "13:00")]  # merged at 12:00
        edited_later = [ran("pr-record", "SUCCESS", "09:00"), ran("pr-record", "FAILURE", "13:00")]
        self.assertEqual([report.ran_red(pull(checks=runs)) for runs in (repaired, edited_later)], [True, False])

    def test_a_version_only_change_is_not_a_sensitive_one(self):
        rules = report.pr_record.Rules("reviewer astra\nB secret/**")
        cells, _ = self.row(pull(1, path="secret/plist", body="Tier: Release; triggers: none\nSmoke: opened"), rules=rules)
        self.assertEqual(cells[4], "0%")

    def test_only_a_named_cause_is_an_escape(self):
        plain = [pull(n, body=f"Escape: {text}") for n, text in enumerate(("not a fix", "found by review", "found by tests", "none"))]
        cells, escapes = self.row(*plain, pull(9, body="Escape: #4, tier C"), pull(8, body="Escape: found by use, introduced in #171"))
        self.assertEqual((cells[-1], len(escapes)), ("2", 2))
        self.assertIn("o/r#9", escapes[0])

    def test_a_release_may_give_its_smoke_result_in_a_comment(self):
        body = "Tier: Release; triggers: none"
        cells, _ = self.row(pull(1, body=body), pull(2, body=body, comments=[("owner", "Smoke: installed, opened")]))
        self.assertEqual(cells[6], "o/r#1")

    def test_forgotten_pull_requests(self):
        waiting = [
            {"number": 1, "title": "Old", "isDraft": False, "updatedAt": "2030-01-01T00:00:00Z"},
            {"number": 2, "title": "Draft", "isDraft": True, "updatedAt": "2030-01-01T00:00:00Z"},
            {"number": 3, "title": "New", "isDraft": False, "updatedAt": "2030-01-31T00:00:00Z"},
        ]
        with answers(waiting=waiting):
            text = report.report(["o/r"], 30, NOW)
        self.assertIn("o/r#1, Old (since 2030-01-01)", text)
        self.assertNotIn("Draft", text)
        self.assertNotIn("New", text)


if __name__ == "__main__":
    unittest.main()
