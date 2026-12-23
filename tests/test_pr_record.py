"""The review-record check: invented lists, files and descriptions; no network."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest import mock

_PATH = Path(__file__).resolve().parents[1] / "actions" / "pr-record" / "pr_record.py"
_SPEC = importlib.util.spec_from_file_location("pr_record", _PATH)
pr_record = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pr_record)

LIST = r"""
reviewer astra
reviewer codex
# comment
skip **/*_test.go
skip **/README.md
B internal/{redact,overlay}/**
B cmd/app/{run,launch*}.go
B Resources/*.entitlements
B Resources/Info.plist
release internal/version.go ^const Version = "[0-9.]+"$
release Resources/Info.plist ^\s*<string>[0-9.]+</string>$
"""
FULL = "Reviewed: abc1234 by astra, no blockers\nEscape: not a fix\n"


def changed(name, patch="@@ -1 +1 @@\n-a\n+b", status="modified", previous=None):
    row = {"filename": name, "patch": patch, "status": status}
    if previous:
        row["previous_filename"] = previous
    return row


class TierTests(unittest.TestCase):
    def setUp(self):
        self.rules = pr_record.Rules(LIST)

    def tier(self, *files):
        return pr_record.floor(self.rules, list(files))[0]

    def test_tier_of_each_kind_of_file(self):
        version = '@@ -3 +3 @@\n-const Version = "1.2.3"\n+const Version = "1.2.4"'
        plist = "@@ -9 +9 @@ context\n \t<key>v</key>\n-\t<string>1.2.3</string>\n+\t<string>1.2.4</string>"
        for expected, *files in [
            ("B", changed("internal/redact/deep/rules.go")),
            ("B", changed("cmd/app/launcher.go")),
            ("C", changed("cmd/app/sub/run.go")),
            ("C", changed("internal/redact/rules_test.go")),
            ("C", changed("internal/other.go")),
            ("DOCS", changed("docs/guide.md")),
            ("DOCS", changed("internal/redact/README.md")),
            ("C", changed("AGENTS.md")),
            ("C", changed("plugins/x/skills/x/SKILL.md")),
            ("C", changed(".github/workflows/ci.yml")),
            ("C", changed("docs/guide.md"), changed("internal/other.go")),
            ("B", changed("docs/guide.md"), changed("internal/redact/rules.go")),
            ("RELEASE", changed("internal/version.go", version)),
            ("RELEASE", changed("internal/version.go", version), changed("docs/notes.md")),
            ("C", changed("internal/version.go", version), changed("internal/other.go")),
            ("B", changed("internal/version.go", version), changed("internal/redact/rules.go")),
            ("C", changed("internal/version.go", version + "\n+func init() {}")),
            ("C", changed("internal/version.go", None)),
            ("RELEASE", changed("Resources/Info.plist", plist)),
            ("B", changed("Resources/Info.plist", plist + "\n+\t<true/>")),
            ("B", changed("new/place.go", previous="internal/redact/rules.go", status="renamed")),
        ]:
            with self.subTest(files=[f["filename"] for f in files]):
                self.assertEqual(self.tier(*files), expected)

    def test_a_change_can_add_a_path_but_not_loosen_the_list(self):
        rules = pr_record.Rules(LIST, "B new/**\nskip internal/redact/**\nrelease internal/other.go .\nships-on-merge")
        self.assertEqual(rules.switches, set())
        for name, expected in (("new/a.go", "B"), ("internal/redact/rules.go", "B"), ("internal/other.go", "C")):
            self.assertEqual(rules.tier(changed(name)), expected)

    def test_patterns_that_match_nothing_are_named(self):
        paths = ["internal/redact/a.go", "cmd/app/run.go", "cmd/app/launch.go", "Resources/Info.plist", "internal/version.go"]
        self.assertEqual(self.rules.unmatched(paths), ["Resources/*.entitlements", "internal/overlay/**"])

    def test_a_list_that_cannot_be_read_is_refused(self):
        for text in ("B x", "reviewer astra", "B x\nreviewer owner", "B x\nreviewer two words", "", "B", "B a\nwhat x", "blocked x/**", "B x\nrelease x.go", "B x\nrelease x.go (", "skip a", "B x\nflag y"):
            with self.subTest(text=text), self.assertRaises(pr_record.Problem):
                pr_record.Rules(text)


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.rules = pr_record.Rules(LIST)
        self.sensitive = [changed("internal/redact/rules.go")]
        self.plain = [changed("internal/other.go")]

    def problems(self, files, body):
        return pr_record.check(self.rules, files, body)[1]

    def test_forms_people_write(self):
        for tier in ("Tier: C; triggers: none", "**Tier:** C; triggers: none.", "**Tier**: C, trigger: no", "- tier: c triggers: n/a", "> `Tier:` C; triggers: none"):
            with self.subTest(tier=tier):
                self.assertEqual(self.problems(self.plain, f"Words.\n\n{tier}\n{FULL}"), [])
        one_line = "Tier: C; triggers: none | Reviewed: abc1234 by astra, no blockers | Escape: found by review"
        self.assertEqual(self.problems(self.plain, one_line), [])

    def test_what_does_not_count_as_a_tier(self):
        for body in ("", None, "This is a tier C change.", "<!--\nTier: C; triggers: none\n-->\n" + FULL, "Tier: <C | B>\n" + FULL, "Tier: D\n" + FULL):
            with self.subTest(body=body):
                found = self.problems(self.plain, body)
                self.assertEqual(len(found), 1)
                self.assertIn("no `Tier:` line", found[0])

    def test_a_lower_tier_than_the_files_require_fails_and_names_them(self):
        found = self.problems(self.sensitive, "Tier: C; triggers: none\n" + FULL)
        self.assertEqual(len(found), 2)
        self.assertIn("internal/redact/rules.go", found[0])
        self.assertIn("`Smoke:`", found[1])
        self.assertEqual(self.problems(self.plain, "Tier: B; triggers: 1\nSmoke: none yet\n" + FULL), [])

    def test_triggers_are_stated_and_raise_the_tier(self):
        self.assertIn("triggers", self.problems(self.plain, "Tier: C\n" + FULL)[0])
        self.assertIn("triggers", self.problems(self.plain, "Tier: B; triggers: <none | which>\nSmoke: ran\n" + FULL)[0])
        self.assertIn("is tier B", self.problems(self.plain, "Tier: C; triggers: (2) opt-out keys\n" + FULL)[0])

    def test_the_review_line_has_one_form(self):
        for line, good in [
            ("abc1234 by astra, no blockers", True),
            ("`abc1234` by **astra**, no blockers.", True),
            ("ABC1234 by Astra, No blockers", True),
            ("abc1234 by astra", False),
            ("abc1234 by astra, no blockers \u2014 fix re-review in progress", False),
            ("abc1234 by astra, no blockers but the hosted review is still running", False),
            ("abc1234 by astra, clean. No hosted review was pending", False),
            ("abc1234 by local astra, no blockers", False),
            ("abc1234 by somebody, no blockers", False),
            ("abc1234 by <reviewer>, no blockers", False),
            ("abc1234 by owner, no blockers", False),
            ("abc1234 by astra, accepted", False),
            ("20301222 by astra, no blockers", False),
            ("by astra, no blockers", False),
            ("pending", False),
            ("astra out of quota", False),
            ("pending, due 18:00", True),
            ("pending, due <time>", False),
            ("pending, due soon", False),
        ]:
            body = f"Tier: C; triggers: none\nReviewed: {line}\nEscape: not a fix\n"
            with self.subTest(line=line):
                self.assertEqual(self.problems(self.plain, body) == [], good)
        self.assertIn("<astra | codex>", self.problems(self.plain, "Tier: C; triggers: none\nReviewed: x\nEscape: not a fix")[0])

    def reviews(self, *lines, tier="C", rules=None):
        files = self.plain if tier == "C" else self.sensitive
        body = f"Tier: {tier}; triggers: none\nSmoke: ran\nEscape: not a fix\n"
        body += "".join(line + "\n" if line.startswith("Rejected:") else f"Reviewed: {line}\n" for line in lines)
        return pr_record.check(rules or self.rules, files, body)[1]

    def test_a_review_may_be_pending_only_in_tier_c_where_a_merge_does_not_ship(self):
        ships = pr_record.Rules(LIST + "ships-on-merge\n")
        self.assertEqual(self.reviews("pending, due 18:00"), [])
        self.assertEqual(len(self.reviews("pending, due 18:00", rules=ships)), 1)
        self.assertEqual(len(self.reviews("pending, due 18:00", tier="B")), 1)

    def test_pending_beside_other_lines(self):
        """Stop rule 11: the review is added below the pending line when it is done."""
        ships = pr_record.Rules(LIST + "ships-on-merge\n")
        wait, first, second = "pending, due 18:00", "abc1234 by astra, no blockers", "abc1234 by codex, no blockers"
        fixed, fix = "abc1234 by astra, blockers fixed", "def5678 by codex, fixes only, no blockers"
        out = ("astra out of quota", "codex out of quota")
        for lines, plain, elsewhere in [  # elsewhere: tier B, or a merge that ships
            ((wait, first), True, True),
            ((wait, fixed, fix), True, True),
            ((*out, wait, first), True, True),
            ((first, wait, second), True, True),
            ((*out, wait), True, False),
            ((wait, *out), True, False),
            ((out[0], wait), True, False),
            ((first, wait), False, False),
            ((fixed, fix, wait), False, False),
            ((fixed, wait, fix), False, False),
            ((wait, fixed), False, False),
            ((wait, fix), False, False),
            (out, False, False),
        ]:
            with self.subTest(lines=lines):
                self.assertEqual(self.reviews(*lines) == [], plain)
                self.assertEqual(self.reviews(*lines, tier="B") == [], elsewhere)
                self.assertEqual(self.reviews(*lines, rules=ships) == [], elsewhere)

    def test_a_rejected_or_open_blocker_is_recorded_as_one(self):
        why, first, owner = "Rejected: leak: the file is invented; reviewer marked it blocker", "abc1234 by astra, blockers rejected", "abc1234 by owner, accepted"
        fixed, fix = "abc1234 by codex, blockers fixed", "def5678 by codex, fixes only, no blockers"
        for lines, in_c, in_b in [
            ((first,), False, False),
            ((first, why), True, False),
            ((first, why, owner), True, True),
            ((first, owner), False, False),
            ((fixed, first, why), False, False),
            ((fixed, "def5678 by codex, fixes only, blockers rejected", why), True, False),
            ((fixed, "def5678 by codex, fixes only, blockers rejected", why, owner), True, True),
            ((first, fixed, fix, why), True, False),
            (("abc1234 by astra, blockers open",), False, False),
            (("abc1234 by astra, blockers open", owner), True, True),
            ((fixed, "def5678 by codex, fixes only, blockers open"), False, False),
            ((fixed, "def5678 by codex, fixes only, blockers open", owner), True, True),
        ]:
            with self.subTest(lines=lines):
                self.assertEqual(self.reviews(*lines) == [], in_c)
                self.assertEqual(self.reviews(*lines, tier="B") == [], in_b)

    def test_a_fixed_blocker_needs_a_review_of_the_fix(self):
        first, fix = "abc1234 by astra, blockers fixed", "def5678 by codex, fixes only, no blockers"
        for lines, good in [
            ((first,), False),
            ((first, "abc1234 by codex, no blockers"), False),
            ((first, "def5678 by codex, fixes only, blockers fixed"), False),
            ((first, fix), True),
            ((first, "def5678 by codex, fixes only, blockers fixed", "0123456 by owner, accepted"), True),
            ((fix,), False),
            (("0123456 by owner, accepted",), False),
        ]:
            with self.subTest(lines=lines):
                self.assertEqual(self.reviews(*lines) == [], good)

    def test_release_is_only_for_version_lines(self):
        for body in ("Tier: Release; triggers: none", "Tier: Release; triggers: none\n" + FULL):
            with self.subTest(body=body):
                self.assertIn("at least C: internal/other.go", self.problems([changed("internal/other.go")], body)[0])
        version = [changed("internal/version.go", '-const Version = "1"\n+const Version = "2"')]
        self.assertEqual(self.problems(version, "Tier: Release; triggers: none"), [])
        self.assertIn("is tier B", self.problems(version, "Tier: Release; triggers: (2) keychain")[0])
        hidden = [changed("internal/version.go", '-const Version = "1"\n+const Version = "2"\n+\rleak()')]
        self.assertEqual(pr_record.floor(self.rules, hidden)[0], "C")

    def test_instructions_shipped_in_a_product_are_not_documentation(self):
        for name, expected in (("Sources/Store/Templates/tax/instructions.md", "C"), ("Sources/Store/README.md", "DOCS"), ("plugins/x/skills/y/SKILL.md", "C"), ("docs/guide.md", "DOCS")):
            with self.subTest(name=name):
                self.assertEqual(pr_record.floor(self.rules, [changed(name)])[0], expected)

    def test_placeholders_are_not_answers(self):
        body = "Tier: B; triggers: none\nReviewed: abc1234 by astra, no blockers\nSmoke: pending\nEscape: TBD\n"
        self.assertEqual(len(self.problems(self.sensitive, body)), 2)

    def test_two_reviewers_where_the_repository_asks_for_them(self):
        rules = pr_record.Rules(LIST + "two-reviewers-for-B\n")
        astra = "abc1234 by astra, no blockers"
        for more, good in [
            ((), False),
            (("def5678 by astra, no blockers",), False),
            (("def5678 by codex, fixes only, no blockers",), False),
            (("abc1234 by codex, no blockers",), True),
            (("codex out of quota",), True),
            (("somebody out of quota",), False),
            (("pending, due 18:00",), False),
        ]:
            with self.subTest(more=more):
                self.assertEqual(self.reviews(astra, *more, tier="B", rules=rules) == [], good)
        self.assertEqual(self.reviews(astra, rules=rules), [])

    def test_a_second_reviewer_is_asked_for_while_one_is_available(self):
        rules = pr_record.Rules(LIST + "reviewer hostile-eyes\ntwo-reviewers-for-B\n")
        one, two = "abc1234 by astra, no blockers", "abc1234 by hostile-eyes, no blockers"
        no_codex, no_eyes = "codex out of quota", "hostile-eyes out of quota"
        for lines, good in [
            ((one, no_codex), False),
            ((one, no_codex, no_eyes), True),
            ((one, "astra out of quota", no_codex), False),
            ((one, two), True),
            ((no_codex, one, two), True),
            ((no_codex, no_eyes, "astra out of quota"), False),
        ]:
            with self.subTest(lines=lines):
                self.assertEqual(self.reviews(*lines, tier="B", rules=rules) == [], good)

    def test_a_missing_line_is_named_with_its_form(self):
        found = self.problems(self.sensitive, "Tier: B; triggers: none")
        for problem, form in zip(found, ("<commit> by <astra | codex>", "items run", "`not a fix`"), strict=True):
            self.assertIn(form, problem)

    def test_escape_takes_a_real_answer(self):
        for answer, good in (("none", False), ("no", False), ("not a fix", True), ("found by review", True), ("found by tests.", True), ("#171, tier C", True), ("found by use, from 0a1b2c3, tier B", True), ("unknown, tier unknown", True), ("found by the owner", False), ("not applicable", False)):
            body = f"Tier: C; triggers: none\nReviewed: abc1234 by astra, no blockers\nEscape: {answer}\n"
            with self.subTest(answer=answer):
                self.assertEqual(self.problems(self.plain, body) == [], good)

    def test_required_lines_by_tier(self):
        lines = {"Reviewed": "abc1234 by astra, no blockers", "Smoke": "ran", "Escape": "not a fix"}
        version = [changed("internal/version.go", '-const Version = "1"\n+const Version = "2"')]
        for tier, files, needed in [
            ("B", self.sensitive, {"Reviewed", "Smoke", "Escape"}),
            ("C", self.plain, {"Reviewed", "Escape"}),
            ("Release", version, set()),
        ]:
            for left_out in lines:
                body = f"Tier: {tier}; triggers: none\n" + "".join(f"{k}: {v}\n" for k, v in lines.items() if k != left_out)
                with self.subTest(tier=tier, left_out=left_out):
                    self.assertEqual(len(self.problems(files, body)), int(left_out in needed))
        self.assertEqual(self.problems([changed("docs/a.md")], ""), [])


class LoadTests(unittest.TestCase):
    def answers(self, count=1, listed=1, default=LIST, head=None, tree=("internal/redact/a", "internal/overlay/a", "cmd/app/run.go", "cmd/app/launch.go", "Resources/a.entitlements", "Resources/Info.plist", "internal/version.go")):
        def api(path, raw=False):
            if raw:
                text = default if path.endswith("ref=main") else head
                if text is None:
                    raise pr_record.Problem("GitHub did not answer: HTTP 404")
                return text
            if "/git/trees/" in path:
                return {"truncated": False, "tree": [{"path": item} for item in tree]}
            if "/files" in path:
                page = int(path.rsplit("=", 1)[1])
                return [changed(f"f{n}.go") for n in range((page - 1) * 100, min(page * 100, listed))]
            return {"changed_files": count, "head": {"sha": "headsha"}, "base": {"repo": {"default_branch": "main"}}, "body": None}
        return mock.patch.object(pr_record, "api", api)

    def test_which_list_applies(self):
        with self.answers():  # an old branch without the list is judged by the default branch's
            self.assertEqual(pr_record.load("o/r", 1)[0].tier(changed("internal/redact/a")), "B")
        with self.answers(default=None, head=LIST):  # the change that introduces the list
            self.assertEqual(pr_record.load("o/r", 1)[0].tier(changed("internal/redact/a")), "B")
        with self.answers(head="reviewer astra\nB f*.go\n", tree=["f1.go"]):  # dropping a path does not help; adding one counts
            rules = pr_record.load("o/r", 1)[0]
            self.assertEqual([rules.tier(changed(name)) for name in ("internal/redact/a", "f1.go")], ["B", "B"])
        with self.answers(default=None), self.assertRaises(pr_record.Problem):
            pr_record.load("o/r", 1)

    def test_a_list_entry_left_behind_by_a_rename_fails(self):
        with self.answers(head=LIST, tree=["internal/redact/a"]), self.assertRaisesRegex(pr_record.Problem, "cmd/app/run.go"):
            pr_record.load("o/r", 1)

    def test_every_page_of_files_is_read(self):
        with self.answers(250, 250):
            self.assertEqual(len(pr_record.load("o/r", 1)[1]), 250)

    def test_a_partial_answer_is_a_failure_and_not_a_pass(self):
        for count, listed in ((250, 249), (3001, 3000)):
            with self.subTest(count=count), self.answers(count, listed), self.assertRaises(pr_record.Problem):
                pr_record.load("o/r", 1)

    def test_an_unreachable_github_fails_the_check(self):
        broken = mock.Mock(returncode=1, stderr="HTTP 502")
        with mock.patch.object(pr_record.subprocess, "run", return_value=broken), \
                mock.patch.object(pr_record.sys, "argv", ["x", "--repo", "o/r", "--pr", "1"]), mock.patch("builtins.print"):
            self.assertEqual(pr_record.main(), 1)


if __name__ == "__main__":
    unittest.main()
