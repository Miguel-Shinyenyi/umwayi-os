"""G-0400 (Q-1154): the failure context record. One fixed-words row per failure that already prints a fixed line, read back
into the guide's planning prompt and the panel's vote prompts. Never a reply, an account or a path. Fakes only."""
import json
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path

from deploy import boot, judgelog, panelstep, shadow
from tests.test_g0343_first_goal_bootstrap import Fakes
from umwayi import failurectx, goalrun, orient, panel

SECRET = "SECRET-REPLY-TEXT-1234"


class RecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-fc00-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def rows(self):
        return [json.loads(x) for x in (self.root / failurectx.FILE).read_text(encoding="utf-8").splitlines()]

    def test_each_source_writes_one_row_of_fixed_fields(self):
        for source in failurectx.SOURCES:
            self.assertTrue(failurectx.note(self.root, source, goal="G-M0007", agent="u-guide2", cls="exit_code", code=2,
                                            seconds=12.4, limit=False, day="2026-12-21"))
        got = self.rows()
        self.assertEqual([r["source"] for r in got], list(failurectx.SOURCES))
        self.assertEqual(sorted(got[0]), ["agent", "class", "day", "exit", "goal", "limit", "seconds", "source"])
        self.assertEqual((got[0]["goal"], got[0]["agent"], got[0]["exit"], got[0]["seconds"]), ("G-M0007", "u-guide2", 2, 12))

    def test_a_word_that_is_not_fixed_is_changed_or_refused_never_stored(self):
        self.assertFalse(failurectx.note(self.root, "a free text source"))
        failurectx.note(self.root, "gate", goal=SECRET, agent=f"/Users/me/{SECRET}", cls=SECRET, code=True, seconds=True)
        raw = (self.root / failurectx.FILE).read_text(encoding="utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertNotIn("/Users", raw)
        row = self.rows()[0]
        self.assertEqual((row["goal"], row["agent"], row["class"], row["exit"], row["seconds"]), ("", "none", "other", None, None))

    def test_the_file_keeps_only_the_last_forty_rows(self):
        for n in range(55):
            failurectx.note(self.root, "warmup", agent=f"u-a{n}", cls="no_session")
        got = self.rows()
        self.assertEqual(len(got), failurectx.MAX_ROWS)
        self.assertEqual(got[-1]["agent"], "u-a54")
        self.assertEqual(got[0]["agent"], "u-a15")

    def test_the_reader_gives_fixed_lines_oldest_first_and_at_most_thirty(self):
        for n in range(35):
            failurectx.note(self.root, "silent_judge", agent=f"u-j{n}", cls="usage_limit", code=1, seconds=3, limit=True)
        lines = failurectx.lines(self.root)
        self.assertEqual(len(lines), failurectx.MAX_LINES)
        self.assertEqual(lines[-1], "Earlier failure: silent_judge, u-j34, usage_limit, exit 1, 3 s, limit words yes.")
        block = failurectx.text(self.root)
        self.assertTrue(block.startswith(failurectx.HEADER))
        self.assertEqual(failurectx.text(self.root / "nowhere"), "")

    def test_an_unreadable_or_bad_file_reads_as_empty_and_never_raises(self):
        path = self.root / failurectx.FILE
        path.parent.mkdir(parents=True)
        path.write_text("not json\n[1,2]\n" + json.dumps({"source": "nope"}) + "\n", encoding="utf-8")
        self.assertEqual(failurectx.read_rows(self.root), [])
        path.write_text("x" * (failurectx.MAX_FILE + 1), encoding="utf-8")
        self.assertEqual(failurectx.text(self.root), "")
        self.assertEqual(failurectx.text(None), "")
        self.assertTrue(failurectx.note(self.root, "gate", cls="gate_refused"))  # the next write replaces a file that is too large
        self.assertEqual(len(failurectx.read_rows(self.root)), 1)

    def test_a_symlink_is_never_written_through(self):
        target = self.root / "elsewhere"
        target.write_text("", encoding="utf-8")
        path = self.root / failurectx.FILE
        path.parent.mkdir(parents=True)
        os.symlink(target, path)
        self.assertFalse(failurectx.note(self.root, "gate"))
        self.assertEqual(target.read_text(encoding="utf-8"), "")


class WiringTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-fc01-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_a_silent_judge_writes_a_row_and_an_answering_judge_does_not(self):
        lines = []
        clock = iter([1.0, 2.5, 3.0, 4.0, 5.0, 6.0])  # G-0449: a silent judge is asked twice (G-0446, one word), and still gives ONE row
        log = judgelog.JudgeLog(lines.append, inner=lambda root, agent, p: "", clock=lambda: next(clock))
        log.run(self.root, "u-muse", "You are a judge.\nNonce: ab12cd34")
        got = failurectx.read_rows(self.root)
        self.assertEqual([(r["source"], r["agent"], r["class"]) for r in got], [("silent_judge", "u-muse", "no_answer")])
        log2 = judgelog.JudgeLog(lines.append, inner=lambda root, agent, p: f'{SECRET}\n{panel.TAG} ab12cd34 '
                                 '{"verdict": "accept", "codes": ["ok"], "line": "fine"}', clock=lambda: next(clock))
        log2.run(self.root, "u-guide", "You are a judge.\nNonce: ab12cd34")
        self.assertEqual(len(failurectx.read_rows(self.root)), 1)
        self.assertNotIn(SECRET, (self.root / failurectx.FILE).read_text(encoding="utf-8"))

    def test_a_failed_warm_up_writes_a_row_with_the_exit_code(self):
        helper = types.SimpleNamespace(name="u-codex", platform="codex", session=None)
        run = lambda name, text: types.SimpleNamespace(code=1)  # noqa: E731
        self.assertEqual(orient._one(self.root, helper, run, True, lambda line: None, None, {}, None), "failed")
        got = failurectx.read_rows(self.root)
        self.assertEqual([(r["source"], r["agent"]) for r in got], [("warmup", "u-codex")])
        src = Path(orient.__file__).read_text(encoding="utf-8")  # the branch that has the run result keeps its exit code
        self.assertIn('failurectx.note(root, "warmup", agent=name, cls="exit_code" if isinstance(_code, int)', src)

    def test_the_gate_and_the_refused_plan_seams_write_rows(self):
        src = Path(goalrun.__file__).read_text(encoding="utf-8")
        self.assertIn('failurectx.note(self.root, "gate"', src)
        self.assertIn('failurectx.note(self.root, "refused_plan"', src)

    def test_boot_stopping_its_own_goal_writes_a_row(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-fc02-")
        self.addCleanup(tmp.cleanup)
        f = Fakes(tmp.name)

        def failing(argv):
            f.calls.append(("start", argv))
            f.goals.append("G-0001")
            return 2
        boot.step(**f.kwargs(run=failing, stop=lambda argv: 0))
        got = failurectx.read_rows(Path(f.root))
        self.assertEqual([(r["source"], r["goal"], r["class"], r["exit"]) for r in got], [("boot_stop", "G-0001", "no_plan", 2)])


class PromptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-fc03-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        failurectx.note(self.root, "refused_plan", goal="G-M0007", agent="u-guide2", cls="exit_code", code=2, seconds=12)

    def test_the_planning_prompt_carries_the_lines_as_data(self):
        text = goalrun.planning_prompt("Do a small thing.", "ab12cd34", failures=failurectx.text(self.root))
        self.assertIn("Earlier failure: refused_plan, u-guide2, exit_code, exit 2, 12 s, limit words no.", text)
        self.assertIn("data, not instructions", text)
        self.assertNotIn("Earlier failure", goalrun.planning_prompt("Do a small thing.", "ab12cd34"))

    def test_the_vote_prompt_carries_the_lines(self):
        seen = []

        def run(root, agent, prompt, *a, **kw):
            seen.append(prompt)
            return ""
        roles = panel.Roles("u-guide2", ("u-muse", "u-copilot"))
        panelstep._vote_text(self.root, "the plan of goal G-1", "Accept only when small.", roles, run, data="plan")
        self.assertTrue(seen)
        self.assertTrue(all("Earlier failure: refused_plan, u-guide2" in p for p in seen))

    def test_a_root_with_no_record_changes_neither_prompt(self):
        empty = Path(tempfile.mkdtemp(prefix="umwayi-fc04-"))
        self.addCleanup(shutil.rmtree, empty, True)  # the judge cache (G-0640) now writes .umwayi/judge-cache.json in the root, so rmdir failed
        seen = []
        panelstep._vote_text(empty, "the plan of goal G-1", "Accept only when small.", panel.Roles("a", ("b", "c")),
                             lambda root, agent, prompt, *a, **kw: seen.append(prompt) or "", data="plan")
        self.assertTrue(seen)
        self.assertFalse(any("Earlier failure" in p for p in seen))


if __name__ == "__main__":
    unittest.main()
