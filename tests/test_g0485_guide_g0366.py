"""G-0485 (guide review G-0366 of pull request 544): the archive proof, role candidates, clock resets, the reply limit and the panel phase
seconds. All with fakes: a fake tree, a fake agents file, a fake clock. No helper CLI, no network.
The agents fixture has the shape of the owner's agents file (a reader agent and a writing agent for most helpers; names and platforms only)."""
import dataclasses
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, judgeprime, panelstep
from tests.goal.test_docs_parts import ArchiveTests, snapshot
from tests.test_g0476_panel_order import OrderTests
from umwayi import clisession, goaldocs, limitwindows as lw, modelturn, roleseats, rolerotation

ROW = re.compile(r"Row [a-z]\d+\.")
FAKE_GHP = "ghp_" + "A1b2C3d4" * 5
FAKE_SK = "sk-" + "Zy9x8w7v" * 4
FAKE_BEARER = "Bearer " + "q1w2e3r4t5" * 3


class ArchiveProofTests(unittest.TestCase):
    ARCHIVE = ArchiveTests.ARCHIVE
    setUp = ArchiveTests.setUp
    fill = ArchiveTests.fill
    lines = ArchiveTests.lines
    parts = ArchiveTests.parts

    def rows(self, rel):
        path = self.root / rel
        return ROW.findall(path.read_text()) if path.exists() else []

    def counts(self):
        """The log as the parts build it before any archive run (the file on disk may be stale), the archive file, the part files."""
        return ROW.findall(goaldocs.plan(self.root).status), self.rows(self.ARCHIVE), len(self.parts())

    def test_the_archive_grows_by_n_and_the_log_loses_n_with_no_row_lost_or_doubled(self):
        self.fill(self.root, 592)
        goaldocs.build(self.root)  # a first archive, so the second run adds to rows that are there
        self.fill(self.root, 592, first=200, prefix="q")
        log0, arch0, parts0 = self.counts()
        r = goaldocs.build(self.root)
        self.assertEqual(r.code, 0, r.lines)
        log1, arch1, parts1 = self.counts()
        n = len(arch1) - len(arch0)
        self.assertGreater(n, 0)
        self.assertEqual(len(log0) - len(log1), n)
        self.assertEqual(parts0 - parts1, n)
        self.assertEqual(sorted(log0 + arch0), sorted(log1 + arch1), "no row is lost")
        self.assertEqual(len(set(log1 + arch1)), len(log1 + arch1), "no row is doubled")
        self.assertEqual(set(log1) & set(arch1), set(), "a row is in the log or the archive, never both")

    def test_a_failed_archive_write_deletes_no_part_file(self):
        self.fill(self.root, 592)
        before = snapshot(self.root)
        real = goaldocs.fsutil.atomic_write

        def fail_on_archive(path, data, *a, **k):
            if str(path).endswith("status-log-archive.md"):
                raise OSError(28, "No space left on device")
            return real(path, data, *a, **k)
        with mock.patch.object(goaldocs.fsutil, "atomic_write", fail_on_archive):
            with self.assertRaises(OSError):
                goaldocs.build(self.root)
        self.assertEqual(snapshot(self.root), before, "nothing changed: the archive is written first and nothing is deleted")
        r = goaldocs.build(self.root)  # the next build works and counts are right
        self.assertEqual(r.code, 0, r.lines)
        self.assertEqual(len(self.rows(self.ARCHIVE)), 12)

    def fault_at_delete(self, fail_at):
        """A build whose `fail_at`th delete of a part file raises. The build raises; the archive is already written."""
        calls = []
        real = goaldocs.os.unlink

        def unlink(path, *a, **k):
            calls.append(path)
            if len(calls) == fail_at:
                raise OSError(5, "I/O error")
            return real(path, *a, **k)
        with mock.patch.object(goaldocs.os, "unlink", unlink):
            with self.assertRaises(OSError):
                goaldocs.build(self.root)

    def test_a_fault_after_the_archive_write_and_before_the_deletes_loses_nothing(self):
        for fail_at in (1, 2):  # the first delete fails; then one part is gone and the second delete fails
            self.setUp()
            self.fill(self.root, 592)
            log0, _, parts0 = self.counts()
            self.fault_at_delete(fail_at)
            self.assertEqual(len(self.rows(self.ARCHIVE)), 12, "the archive was written first")
            self.assertEqual(len(self.parts()), parts0 - (fail_at - 1), "only the parts deleted before the fault are gone")
            r = goaldocs.build(self.root)
            self.assertEqual(r.code, 0, r.lines)
            arch, log = self.rows(self.ARCHIVE), self.rows("docs/status-log.md")
            self.assertEqual(len(arch), 12, "no row is put there twice")
            self.assertEqual(sorted(arch + log), sorted(log0), "no row is lost or doubled")
            self.assertEqual(self.lines(), 580)


class RoleCandidateTests(unittest.TestCase):
    HELPERS = ("claude-code", "opencode", "muse", "copilot", "codex", "droid", "vibe", "antigravity", "cursor", "grok", "kiro")

    COMMAND = {"claude-code": "claude", "kiro": "kiro-cli", "antigravity": "agy", "cursor": "agent"}

    def agents_file(self, work, with_hermes_amp=True, helpers=HELPERS):
        out = ["agents:"]
        for n, platform in enumerate(helpers):
            for suffix, writes in (("", False), ("-build", True)):
                out += [f"  - name: u-{platform}{suffix}", f"    platform: {platform}", f"    command: {self.COMMAND.get(platform, platform)}", f"    workdir: {work}"]
                if platform == "opencode":
                    out += ["    provider: opencode", "    model: opencode/deepseek-v4.1-flash-free"]
                if platform == "muse":
                    out += ["    model: muse-spark-1.3"]
                if writes and platform in ("muse", "copilot", "codex", "droid", "vibe", "antigravity", "cursor", "grok"):
                    out += ["    writes: true"]
        if with_hermes_amp:
            for platform, command in (("hermes", "hermes"), ("amp", "amp")):
                out += [f"  - name: u-{platform}-build", f"    platform: {platform}", f"    command: {command}", f"    workdir: {work}", "    writes: true"]
        return "\n".join(out) + "\n"

    def load(self, **kw):
        from umwayi import agents
        root, work = (Path(tempfile.mkdtemp()).resolve() for _ in range(2))
        text = self.agents_file(work, **kw)
        found, problems = agents.check_text(text, root)
        self.assertFalse(problems, problems)
        return found

    def test_hermes_and_amp_count_for_builder_only(self):
        counts = rolerotation.role_candidates(self.load())
        base = rolerotation.role_candidates(self.load(with_hermes_amp=False))
        self.assertEqual(counts["builder"], base["builder"] + 2)
        for role in ("tester", "guide", "judge"):
            self.assertEqual(counts[role], base[role])
        self.assertTrue(all(counts[r] >= 3 for r in counts), counts)
        self.assertEqual(rolerotation.thin_roles(counts), [])

    def test_a_read_only_muse_agent_counts_for_judge_and_guide_only(self):
        """G-0487: started read only, a Muse agent runs no test."""
        from types import SimpleNamespace as N
        self.assertEqual(rolerotation._can(N(platform="muse", writes=False)), ("judge", "guide"))
        self.assertEqual(rolerotation._can(N(platform="muse", writes=True)), ("builder",))

    def test_the_line_has_the_fixed_words(self):
        counts = rolerotation.role_candidates(self.load())
        self.assertEqual(rolerotation.candidates_line(counts),
                         "Role candidates: builder %d, tester %d, guide %d, judge %d" % tuple(counts[r] for r in ("builder", "tester", "guide", "judge")))

    def test_fewer_than_three_in_a_role_gives_the_warning_line_once(self):
        counts = rolerotation.role_candidates(self.load(helpers=("claude-code",)))
        self.assertIn("judge", rolerotation.thin_roles(counts))
        self.assertNotIn("builder", rolerotation.thin_roles(counts))

    def test_the_slice_start_prints_the_line_and_the_warning(self):
        for helpers, warned in ((self.HELPERS, False), (("claude-code",), True)):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            root = Path(tmp.name).resolve() / "root"
            work = Path(tmp.name).resolve() / "work"
            root.mkdir(), work.mkdir()
            (root / "agents.yaml").write_text(self.agents_file(work, helpers=helpers), encoding="utf-8")
            out = []
            d = driver.Driver.__new__(driver.Driver)
            d.root, d.out = root, out.append
            d.print_role_candidates()
            self.assertTrue(out and out[0].startswith("Role candidates: builder "), out)
            self.assertEqual(rolerotation.LINE_FEW in out, warned, out)


class ClockResetTests(unittest.TestCase):
    T0 = 1_800_000_000

    def test_a_bare_clock_time_never_gives_a_wait_above_24_hours(self):
        for hour in range(0, 24):
            for text in (f"resets {hour}:00", f"resets {hour}:59", f"resets at {hour}:30 UTC"):
                for now in (self.T0, self.T0 + 3599, self.T0 + 40000):
                    got = lw.parse_reset(text, now)
                    self.assertTrue(got is None or got - now <= lw.MAX_WAIT_S, (text, now, got))
        for hour in range(1, 13):
            for half in ("am", "pm"):
                got = lw.parse_reset(f"You've hit your limit · resets {hour}{half}", self.T0)
                self.assertTrue(got is None or got - self.T0 <= 86400, (hour, half, got))

    def test_a_wrong_or_unknown_zone_gives_none_not_a_day(self):
        for text in ("resets 8pm (Nope/Zone)", "resets 3pm (Europe/Berlinn)", "resets 4:30pm (Mars/Olympus_Mons)", "resets 3pm (ZZ)"):
            self.assertIsNone(lw.parse_reset(text, self.T0), text)

    def test_the_raw_text_of_a_parsed_clock_time_is_still_logged_first_seen(self):
        root = tempfile.mkdtemp()
        text = "You've hit your limit · resets 3pm"
        self.assertIsNotNone(lw.parse_reset(text, self.T0))
        self.assertTrue(roleseats.log_limit_text(root, "u-claude", text, self.T0))
        self.assertFalse(roleseats.log_limit_text(root, "u-claude", text, self.T0 + 60))
        log = (Path(root) / roleseats.TEXT_LOG).read_text(encoding="utf-8")
        self.assertIn("resets 3pm", log)

    def test_the_mark_of_a_usage_limit_logs_the_raw_text_and_keeps_the_cap(self):
        root = tempfile.mkdtemp()
        self.assertTrue(modelturn.note_usage_limit(root, "u-claude", "2026-12-22", "claude-code", "You've hit your limit · resets 3pm", now=self.T0))
        log = (Path(root) / roleseats.TEXT_LOG).read_text(encoding="utf-8")
        self.assertIn("resets 3pm", log)
        self.assertLessEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names")["u-claude"] - self.T0, 86400)


class ReplyLimitTests(unittest.TestCase):
    def reply(self, filler="chatter "):
        head = f"The change looks fine. token {FAKE_GHP} and key {FAKE_SK} and header {FAKE_BEARER} end. "
        return (head + filler * (1024 * 1024 // len(filler)))[:1024 * 1024]

    def note(self, **kw):
        root = tempfile.mkdtemp()
        reply = kw.pop("reply", self.reply())
        self.assertTrue(judgeprime.keep_why(root, "u-droid", 0, 1.5, "no_tag", "no verdict tag here", reply=reply, **kw))
        return (Path(root) / judgeprime.WHY_FILE).read_text(encoding="utf-8")

    def test_the_reply_is_one_megabyte_and_the_limit_is_the_documented_one(self):
        self.assertEqual(len(self.reply()), clisession.ANSWER_MAX)

    def test_a_one_megabyte_reply_with_fake_tokens_is_scrubbed_before_the_note(self):
        body = self.note()
        for bad in (FAKE_GHP, FAKE_SK, FAKE_BEARER, "q1w2e3r4t5"):
            self.assertNotIn(bad, body)
        self.assertIn("shape: 1048576 chars", body)
        self.assertLess(len(body), 5000, "the note holds a short shape line, never the reply")

    def test_the_shape_line_is_cut_after_scrubbing_not_before(self):
        reply = FAKE_GHP + " " + "word " * 100
        shape = judgeprime.reply_shape(reply)
        head = shape.split("head: ", 1)[1]
        self.assertNotIn(FAKE_GHP, head)
        self.assertEqual(len(head), judgeprime.SHAPE_HEAD, "cut to 200 characters after the token was replaced")
        self.assertGreater(head.count("word"), 35, "a cut before scrubbing would leave about 32 words or fewer")

    def test_a_token_that_straddles_the_200th_character_does_not_leak_a_prefix(self):
        reply = "x" * 190 + " " + FAKE_GHP + " " + FAKE_SK
        head = judgeprime.reply_shape(reply).split("head: ", 1)[1]
        self.assertNotIn("ghp_A1b2", head)
        self.assertNotIn("sk-Zy9x", head)


class PanelPhaseTests(OrderTests):
    def test_the_phase_seconds_and_the_answer_turns_are_counted_on_the_fake_clock(self):
        self.d._phase_s, self.d._answer_turns = {}, (0, 0)
        self.run_phase()
        s = self.d._phase_s
        self.assertEqual(s["answers"], 4 * 2 * 20)  # four answers, 2 asks each, 20 s each
        self.assertEqual(s["plans"], 8 * 20)
        self.assertGreater(s["queue"], 0)
        self.assertEqual(self.d._answer_turns, (4, 4))
        line = self.d.phases_line()
        self.assertRegex(line, r"^Panel phases: answers 160 s, pull requests 0 s, plans 160 s, queue \d+ s, late 0 s$")

    def test_answers_that_wait_are_counted_as_not_given_a_turn(self):
        self.d._phase_s, self.d._answer_turns = {}, (0, 0)
        with mock.patch.object(self.d, "vote_time_ok", side_effect=[True, True, False] + [True] * 20):  # G-0698: three asks collected, then the vote pool asks ok before each job
            self.run_phase()
        self.assertEqual(self.d._answer_turns, (2, 4))

    def test_the_slice_end_prints_both_lines(self):
        self.d._phase_s, self.d._answer_turns = {}, (3, 5)
        self.d.out(self.d.phases_line())
        self.d.out(f"Panel turns: answers {self.d._answer_turns[0]} of {self.d._answer_turns[1]}")
        self.assertIn("Panel turns: answers 3 of 5", self.out)


for _name in dir(OrderTests):  # the inherited tests of the order file run in their own module
    if _name.startswith("test_") and _name not in PanelPhaseTests.__dict__:
        setattr(PanelPhaseTests, _name, None)


if __name__ == "__main__":
    unittest.main()
