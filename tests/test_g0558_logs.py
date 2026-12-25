"""G-0558: five gaps of Modal run e2e19. Q-1254 the panel line names the project's own panel platforms. Q-1255 a merged pull request closes
the rows it names (a full stop, a list dash, bold marks, CRLF; git merge commits when gh gives nothing). Q-1256, Q-1257 a refused plan names
the agent, the platform and the cause, with the redacted head of the reply in a private record. Q-1259 a route reply with token counts is
measured, and the Spent line names who holds the unknown part. Real code in temp roots; fake runner output only."""
from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, panelstep, rootstate
from umwayi import budget, logbook, queuedecide, refusalnote, roundloop, taskqueue, units

DAY = "2026-12-24"


def agent(name, platform):
    return types.SimpleNamespace(name=name, platform=platform, aliases=())


class PanelPlatformTests(unittest.TestCase):
    PANEL = ["u-guide", "u-opencode", "u-copilot", "u-droid", "u-bedrock-qwen", "u-bedrock-nova"]
    LOADED = [agent("u-guide", "claude-code"), agent("u-opencode", "opencode"), agent("u-copilot", "copilot"), agent("u-droid", "droid"),
              agent("u-bedrock-qwen", "bedrock"), agent("u-bedrock-nova", "bedrock")]

    def test_the_helpers_are_the_platforms_of_the_panel_names(self):
        project = types.SimpleNamespace(panel=tuple(self.PANEL), home="/nonexistent")
        self.assertEqual(container.panel_helpers_of(project, load=lambda: self.LOADED), ("claude", "opencode", "copilot", "droid"))

    def test_an_unreadable_file_or_no_panel_gives_the_default(self):
        project = types.SimpleNamespace(panel=tuple(self.PANEL), home="/nonexistent")
        self.assertEqual(container.panel_helpers_of(project), container.PANEL_HELPERS)
        self.assertEqual(container.panel_helpers_of(types.SimpleNamespace(panel=(), home="/x")), container.PANEL_HELPERS)

    def test_the_line_names_the_real_platforms_and_not_muse(self):
        line = container.panel_short_line("self", 2, 0, ("claude", "opencode", "copilot", "droid"))
        self.assertIn("2 of 4 panel platforms signed in", line)
        self.assertIn("one helper each of claude, opencode, copilot and droid", line)
        self.assertNotIn("muse", line)
        self.assertIn("1 not checkable", container.panel_short_line("self", 2, 1, ("claude", "opencode")))

    def test_the_default_line_is_as_before(self):
        self.assertIn("one helper each of bedrock-gptoss, bedrock-qwen and bedrock-nova", container.panel_short_line("p", 1))  # G-0632: the Bedrock model families


class CloseByMergeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.a = taskqueue.add(self.root, "decision", "Choose the colour", "blue", DAY).id
        self.b = taskqueue.add(self.root, "decision", "Another", "red", DAY).id

    def status(self, rid):
        return next(r.status for r in taskqueue.list_rows(self.root) if r.id == rid)

    def test_the_body_shapes_a_guide_writes_by_hand(self):
        for body in (f"Closes queue rows: {self.a}, {self.b}.", f"- **Closes queue rows:** {self.a}, {self.b}",
                     f"x\r\nCloses queue rows: {self.a} and {self.b}\r\n", f"> Closes queue rows: ({self.a}, {self.b})"):
            self.assertEqual(queuedecide.named_rows(body), [self.a, self.b], body)

    def test_prose_and_other_ids_are_not_rows(self):
        self.assertEqual(queuedecide.named_rows(f"I said Closes queue rows: {self.a}"), [])
        self.assertEqual(queuedecide.named_rows("Closes queue rows: XQ-0001, Q-0002x, Q-12"), [])

    def test_a_full_stop_no_longer_hides_the_last_row(self):
        got = panelstep.close_by_merge(self.root, DAY, lambda line: None, pulls=[(553, f"Closes queue rows: {self.a}, {self.b}.")])
        self.assertEqual(got, [self.a, self.b])
        self.assertEqual((self.status(self.a), self.status(self.b)), ("closed", "closed"))

    def test_git_merge_commits_stand_in_when_gh_gives_nothing(self):
        repo = Path(tempfile.mkdtemp())
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
               "GIT_CONFIG_GLOBAL": os.devnull}

        def git(*a):
            subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True, env=env)
        git("init", "-q", "-b", "main")
        (repo / "f").write_text("1")
        git("add", "f")
        git("commit", "-q", "-m", "one")
        git("checkout", "-q", "-b", "side")
        (repo / "g").write_text("2")
        git("add", "g")
        git("commit", "-q", "-m", "two")
        git("checkout", "-q", "main")
        env.update({"GIT_COMMITTER_NAME": "GitHub", "GIT_COMMITTER_EMAIL": "noreply@github.com"})  # G-0567: only the merge identity counts
        git("merge", "-q", "--no-ff", "side", "-m", f"Merge pull request #553 from owner/side\n\nCloses queue rows: {self.a}.")
        real = subprocess.run

        def run(argv, **kw):
            if argv[0] == "gh":
                raise OSError("no gh")
            return real(argv, **kw)
        with mock.patch.object(panelstep.subprocess, "run", run):
            pulls = panelstep.merged_pulls(repo)
        self.assertEqual([n for n, _b in pulls], [553])
        self.assertEqual(queuedecide.named_rows(pulls[0][1]), [self.a])


class RefusalNoteTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_exit_code_2_is_told_in_the_words_of_the_route(self):
        bed = refusalnote.describe("u-bedrock-qwen", "bedrock", "builder", 2, "Budget: run settled")
        self.assertIn("agent u-bedrock-qwen, platform bedrock", bed)
        self.assertIn("exit code 2 (the Bedrock run was refused or stopped by umwayi: the credit stop", bed)
        self.assertIn("last line: Budget: run settled", bed)
        other = refusalnote.describe("u-grok", "opencode", "builder", 2, None)
        self.assertIn("exit code 2 (umwayi stopped the run: a budget or guard stop", other)
        self.assertNotIn("Bedrock", other)

    def test_a_context_refusal_names_the_detail(self):
        self.assertIn("cause: context: task 1, entry 2, private",
                      refusalnote.describe("u-grok", "grok", "context", detail="task 1, entry 2, private"))

    def test_the_line_is_one_redacted_line(self):
        line = refusalnote.describe("u-x", "muse", "builder", None, "mail me at a@b.com")
        self.assertNotIn("a@b.com", line)
        self.assertNotIn("\n", line)

    def test_the_head_is_300_characters_redacted_and_one_line(self):
        head = refusalnote.head_of("line one\nBearer abcdefghijklmnopqrstuvwxyz0123 mail a@b.com " + "x " * 400)
        self.assertLessEqual(len(head), 300)
        self.assertNotIn("\n", head)
        self.assertNotIn("a@b.com", head)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz0123", head)

    def test_the_record_is_private_bounded_and_rotated(self):
        for n in range(400):
            self.assertTrue(refusalnote.note(self.root, f"G-{n + 1:04d}", "u-a", "bedrock", "agent u-a, platform bedrock, cause: builder",
                                             "reply " * 100))
        path = self.root / refusalnote.FILE
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertLessEqual(path.stat().st_size, refusalnote.MAX_BYTES)
        self.assertIsNone(refusalnote.latest(self.root, "G-0001"))  # the oldest were dropped
        self.assertEqual(refusalnote.latest(self.root, "G-0400")["platform"], "bedrock")

    def test_the_report_shows_the_cause_and_not_the_head(self):
        refusalnote.note(self.root, "G-M0062", "u-bedrock-qwen", "bedrock", "agent u-bedrock-qwen, platform bedrock, cause: context",
                         "I could not plan")
        lines = refusalnote.report_line(self.root, "G-M0062")
        self.assertEqual(lines[0], "- Plan refusal: agent u-bedrock-qwen, platform bedrock, cause: context")
        self.assertEqual(len(lines), 1)  # the head of the reply is not in the report: it stays in the private record
        self.assertEqual(refusalnote.latest(self.root, "G-M0062")["head"], "I could not plan")
        self.assertEqual(refusalnote.report_line(self.root, "G-0001"), [])

    def test_the_free_line_carries_the_cause(self):
        line = roundloop.free_line("Q-M0085", 2, 6, "G-M0062", "u-bedrock-qwen", "context",
                                   "agent u-bedrock-qwen, platform bedrock, cause: context")
        self.assertIn("(reason context). Cause: agent u-bedrock-qwen, platform bedrock", line)
        self.assertTrue(roundloop.free_line("Q-1", 2, 6, "G-0001", "u-x", "context").endswith("(reason context)."))

    def test_the_plan_run_keeps_a_note_from_fake_runner_output(self):
        from umwayi import goalrun
        reader = types.SimpleNamespace(tagged_text=lambda: "Budget: stop\nplease see mail a@b.com", tail=["Budget: stop"])
        res = types.SimpleNamespace(reader=reader)
        run = types.SimpleNamespace(root=self.root, goal="G-0007", refused_exit=2, refused_last="Budget: stop")
        goalrun._PlanRun.note_refusal(run, res, "u-bedrock-nova", "bedrock", "builder")
        got = refusalnote.latest(self.root, "G-0007")
        self.assertIn("agent u-bedrock-nova, platform bedrock, cause: builder, exit code 2 (the Bedrock", got["cause"])
        self.assertNotIn("a@b.com", got["head"])


class SpendReadingTests(unittest.TestCase):
    RATES = "".join(f"    {t}:\n      value: {v}\n      date: 2026-12-23\n      source: https://aws.amazon.com/bedrock/pricing/\n"
                    for t, v in (("input", 1_000_000), ("output", 2_000_000)))
    BARE = "version: 1\npublic: true\nlimits:\n  per_run: 100\n"

    def units_of(self, text):
        root = Path(tempfile.mkdtemp())
        (root / "units.yaml").write_text(text, encoding="utf-8")
        return root, units.load(root, DAY)

    def report(self, model="m.one"):
        return {"tokens": {(model, "input"): 1000, (model, "output"): 10}, "by_type": {}, "models": [model], "requests": 1, "accepted": 1,
                "refused": {}, "invalid": None}

    def test_a_route_reply_with_a_rate_row_is_measured_even_with_no_platform_row(self):
        _root, u = self.units_of(self.BARE + "models:\n  m.one:\n" + self.RATES)
        r = units.reading(u, "bedrock", self.report(), True, 100_000_000)
        self.assertEqual((r.tag, r.micros), ("measured", 1000 + 20))

    def test_a_model_without_a_rate_row_is_unknown_and_named(self):
        _root, u = self.units_of(self.BARE)
        r = units.reading(u, "bedrock", self.report(), True, 100_000_000)  # before this fix: KeyError event_micros
        self.assertEqual(r.tag, "unknown")
        self.assertIn("no models rate for: m.one", r.why)

    def test_a_platform_with_no_row_says_so(self):
        _root, u = self.units_of(self.BARE)
        self.assertIn("no platforms.droid row", units.reading(u, "droid", None, True, 100_000_000).why)

    def test_the_spent_line_names_who_holds_the_unknown_part(self):
        root, _u = self.units_of(self.BARE)
        (root / "LOGBOOK.md").write_text("", encoding="utf-8")
        for run, who, plat, tag, micros in (("0000000000000001", "u-droid", "droid", "unknown", 300 * units.MICROS_PER_UU),
                                            ("0000000000000002", "u-copilot", "copilot", "unknown", 400 * units.MICROS_PER_UU),
                                            ("0000000000000003", "u-bedrock-x", "bedrock", "measured", 5 * units.MICROS_PER_UU)):
            logbook.append(root, budget.entry(DAY, budget.reserve_text(run, who, plat, 500 * units.MICROS_PER_UU), "x", "x"))
            reading = units.Reading(tag, micros, "x")
            logbook.append(root, budget.entry(DAY, budget.settle_text(run, who, plat, 500 * units.MICROS_PER_UU, reading, None), "x", "x"))
        text = rootstate.spent_breakdown(root, DAY)
        self.assertIn("unknown held by u-copilot (copilot) 400 UU, u-droid (droid) 300 UU", text)
        self.assertIn("no platforms row in units.yaml for: copilot (measured 0 UU, unknown 400 UU), droid (measured 0 UU, unknown 300 UU)", text)  # G-0567
        self.assertIn("the owner can add: platforms: copilot: reading: runs, run_micros: 1000000; platforms: droid: reading: runs, run_micros: 1000000", text)
        self.assertNotIn("u-bedrock-x", text)


if __name__ == "__main__":
    unittest.main()
