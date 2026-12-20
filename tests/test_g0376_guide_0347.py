"""G-0376 (guide G-0347 points 1 to 4, queue rows Q-1054 to Q-1057): the seed switches are off unless 1 and every owner sentence
says so; Agy plan mode is not called read only; the docs list which names each child gets and a test keeps every other secret
name out of the child environments; the slice prints the MEASURED request count of each switch.

Everything runs on temporary folders with fakes. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, seedgoal, seedqueue
from umwayi import clisession, modelrows, sessionprobe, switches

REPO = Path(__file__).resolve().parent.parent
NOW = 1_800_000_000.0


def secret_names():
    """Names that look like secrets, built by concatenation: no key shaped literal sits in this file."""
    return ("FOO_" + "API_" + "KEY", "AWS_" + "SECRET_" + "ACCESS_" + "KEY", "OPENAI_" + "API_" + "KEY", "SLACK_BOT_" + "TOKEN",
            "UMWAYI_SIGNIN_" + "PASSWORD", "MODAL_TOKEN_" + "SECRET", "DB_" + "PASSWORD", "NPM_" + "TOKEN")


class DefaultOffWordingTests(unittest.TestCase):
    def test_the_old_session_probe_word_is_off_unless_one(self):
        self.assertFalse(sessionprobe.on({}))
        self.assertFalse(sessionprobe.on({"MODAL_IS_REMOTE": "1"}), "inside Modal an unset word used to mean on")
        self.assertTrue(sessionprobe.on({sessionprobe.ENV: "1"}))
        self.assertFalse(sessionprobe.on({sessionprobe.ENV: "0"}))

    def test_the_seed_steps_do_nothing_without_the_word(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main-goal.md").write_text("Make a toy.\n", encoding="utf-8")
            seedgoal.mark(root)
            self.assertEqual(seedgoal.step(root, out=lambda t: None, environ={}), "none")
            seedqueue.mark(root, "2026-12-20")
            self.assertEqual(seedqueue.step(root, out=lambda t: None, run=None, guide_of=None, cap_uu=0, spent_uu=0, environ={}), "off")

    def test_no_doc_says_a_seed_or_probe_step_is_on_by_default(self):
        seed_doc = (REPO / "docs/modal-seed-and-sync.md").read_text(encoding="utf-8")
        self.assertNotIn("`UMWAYI_SEED_GOAL=0` turns it off", seed_doc)
        self.assertNotIn("`UMWAYI_SEED_QUEUE=0` turns it off", seed_doc)
        self.assertIn("off until the owner turns it on", seed_doc)
        self.assertIn("switch self seed_goal on", seed_doc)
        self.assertIn("switch self seed_queue on", seed_doc)
        deploy_doc = (REPO / "docs/modal-deploy.md").read_text(encoding="utf-8")
        self.assertNotRegex(deploy_doc, r"(?i)(session probe|seed|model rows)[^.\n]{0,60}on by default")
        self.assertIn("Before the seed pushes, Boot and the goal loop, a slice runs the session probe only when", deploy_doc)

    def test_the_seed_script_says_the_steps_wait_for_a_switch(self):
        script = (REPO / "docs/umwayi-seed.sh").read_text(encoding="utf-8")
        self.assertIn("python3 -m deploy.container switch", script)
        self.assertIn("off until", script)

    def test_the_seed_script_still_has_a_bash_shebang(self):
        self.assertTrue((REPO / "docs/umwayi-seed.sh").read_text(encoding="utf-8").startswith("#!/bin/bash"))


class AgyWordingTests(unittest.TestCase):
    def test_no_doc_or_limits_text_calls_agy_plan_mode_read_only(self):
        texts = [(REPO / "docs/modal-deploy.md").read_text(encoding="utf-8"),
                 (REPO / "docs-parts/known-limits/G-0367-seed-main-goal.md").read_text(encoding="utf-8")]
        for text in texts:
            for sentence in re.split(r"(?<=[.!?])\s+", text):
                if re.search(r"(?i)\bagy\b", sentence) and re.search(r"(?i)plan", sentence) and re.search(r"(?i)read.only", sentence):
                    self.assertRegex(sentence, r"(?i)not (proven|confirmed|shown)|unverified|unconfirmed", sentence)

    def test_the_docs_say_agy_probes_use_plain_text_prompts(self):
        self.assertIn("Agy probes use plain text prompts", (REPO / "docs/modal-deploy.md").read_text(encoding="utf-8"))

    def test_the_agy_plan_words_carry_an_unverified_comment_in_the_code(self):
        for path in ("umwayi/clisession.py", "umwayi/modelrows.py"):
            lines = [l for l in (REPO / path).read_text(encoding="utf-8").splitlines() if '"--mode", "plan"' in l]
            self.assertTrue(lines, path)
            for line in lines:
                self.assertIn("unverified", line.lower(), path)

    def test_the_agy_argv_still_asks_for_plan_mode(self):
        self.assertIn("plan", clisession.turn_argv("agy", "/bin/agy", "hi", None, False))
        self.assertIn("plan", modelrows.turn_argv("agy", "/bin/agy", "m", "hi"))


class ChildEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home="/home/umwayi-toy", owner=None)
        self.environ = {name: "x" for name in secret_names()}
        self.environ.update({"PATH": "/bin", "HOME": "/h", "LANG": "C"})

    def test_goal_next_child_has_none_of_the_other_secret_names(self):
        env = seedqueue.child_env(self.environ, "/tool", container.CHILD_TOKEN_NAMES)
        for name in secret_names():
            self.assertNotIn(name, env, name)
        self.assertIn("PATH", env)

    def test_goal_next_child_gets_exactly_the_named_tokens_when_they_are_set(self):
        environ = dict(self.environ)
        for name in container.CHILD_TOKEN_NAMES:
            environ[name] = "x"
        env = seedqueue.child_env(environ, "/tool", container.CHILD_TOKEN_NAMES)
        for name in container.CHILD_TOKEN_NAMES:
            self.assertIn(name, env)

    def test_sign_in_check_and_status_children_have_none_of_the_other_secret_names(self):
        for cli in ("claude", "codex", "droid", "opencode", "agy", "amp", "cursor", "grok"):
            env = container.status_env(cli, self.environ, self.project)
            for name in secret_names():
                self.assertNotIn(name, env, (cli, name))
            self.assertLessEqual(set(env), {"PATH", "HOME", "USER", "LOGNAME", "LANG"} | set(container.HELPER_VARS))

    def test_turn_and_model_listing_children_have_none_of_the_other_secret_names(self):
        for cli in ("claude", "muse", "opencode", "codex", "agy", "grok", "cursor"):
            env = container.platform_env(cli, "/home/umwayi-toy", "/tmp/x", self.environ)
            for name in secret_names():
                self.assertNotIn(name, env, (cli, name))
            self.assertLessEqual(set(env), {"PATH", "LANG", "TERM", "HOME", "TMPDIR"} | set(container.HELPER_VARS))

    def test_the_docs_list_the_names_each_child_gets(self):
        text = (REPO / "docs/modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("### Which names each child gets", text)
        for name in container.CHILD_TOKEN_NAMES:
            self.assertIn(name, text)
        for name in seedqueue.CHILD_ENV_NAMES:
            self.assertIn(name, text, name)
        for name in ("PATH", "HOME", "USER", "LOGNAME", "LANG", "TERM", "TMPDIR"):
            self.assertIn(name, text)


class MeasuredSpentTests(unittest.TestCase):
    def test_the_spent_line_has_the_fixed_words(self):
        self.assertEqual(switches.spent_line(24, 12, 3, 10),
                         "Spent: session_probe 24 requests, model_rows 12, seed_goal 3, seed_queue 10 (measured this slice)")
        self.assertEqual(switches.spent_line(0, 0, 0, 0),
                         "Spent: session_probe 0 requests, model_rows 0, seed_goal 0, seed_queue 0 (measured this slice)")

    def test_a_bad_number_is_zero(self):
        self.assertEqual(switches.spent_line("x", None, -4, 2.5),
                         "Spent: session_probe 0 requests, model_rows 0, seed_goal 0, seed_queue 0 (measured this slice)")

    def test_the_seed_goal_pass_counts_the_warm_turns_that_ran_and_the_grow_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main-goal.md").write_text("Make a toy.\n", encoding="utf-8")
            seedgoal.mark(root)
            spent = []
            word = seedgoal.step(root, out=lambda t: None, today="2026-12-20", environ={"UMWAYI_SEED_GOAL": "1"}, spent=spent,
                                 warm=lambda r, out=print: ["ran", "ran", "skipped"], grow=lambda r, g, j, d, out=print: {"stopped": ""},
                                 resolve=lambda r, a, b, c: (["g"], ["g", "a", "b"], "agents"))
            self.assertEqual(word, "pushed")
            self.assertEqual(sum(spent), 3)  # two warm turns and one grow pass

    def test_the_seed_goal_off_spends_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main-goal.md").write_text("Make a toy.\n", encoding="utf-8")
            seedgoal.mark(root)
            spent = []
            seedgoal.step(root, out=lambda t: None, environ={}, spent=spent)
            self.assertEqual(sum(spent), 0)

    def test_the_seed_queue_counts_each_goal_next_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seedqueue.mark(root, "2026-12-20")
            ids = ["Q-0001", "Q-0002", "Q-0003"]
            titles = {i: f"Row {i}" for i in ids}
            queue = list(ids)
            clock = [0.0]

            def run(argv, timeout_s):
                clock[0] += 60
                return (0, f"Planning from queue row {queue.pop(0)}.\nGoal G-X made.\n") if queue else (2, "No: queue.md has no open task row.")
            spent = []
            seedqueue.step(root, out=lambda t: None, run=run, guide_of=lambda r: "u-guide2", cap_uu=300, spent_uu=0,
                           mono=lambda: clock[0], budget_s=36000, titles_of=lambda r: titles, environ={"UMWAYI_SEED_QUEUE": "1"},
                           spent=spent)
            self.assertEqual(sum(spent), 4)  # three starts that made a plan and one that found no row left

    def test_the_driver_prints_the_measured_line_only_when_the_container_asked(self):
        from deploy import driver
        source = (REPO / "deploy/driver.py").read_text(encoding="utf-8")
        self.assertTrue("def print_spent" in source)
        lines = []
        proj = types.SimpleNamespace(id="toy", enabled=True)
        d = driver.Driver.__new__(driver.Driver)
        d.p, d.out, d.spent = proj, lines.append, {"seed_goal": [], "seed_queue": []}
        d.environ = {}
        d.print_spent()
        self.assertEqual(lines, [])
        d.environ = {switches.SPENT_ENV_SESSION: "5", switches.SPENT_ENV_ROWS: "7"}
        d.spent = {"seed_goal": [2, 1], "seed_queue": [1, 1]}
        d.print_spent()
        self.assertEqual(lines, ["Spent: session_probe 5 requests, model_rows 7, seed_goal 3, seed_queue 2 (measured this slice)"])


class SessionStepCountsTests(unittest.TestCase):
    def test_the_probe_step_counts_every_turn_it_ran(self):
        from tests.test_g0370_session_probe import Base, Fake
        case = type("Case", (Base,), {"runTest": lambda self: None})()
        case.setUp()
        self.addCleanup(case.doCleanups)  # step() starts patches on the case: stop them, or later modules of the shard see them
        run = Fake(case.home)
        counts = case.step(run)
        status = sum(1 for line in case.lines if "Sign-in check:" in line)  # a read only status command makes no model turn
        self.assertEqual(counts["turns"], len(run.calls) - status)  # the probe turns and the orientation turns
        self.assertEqual(counts["row_turns"], 0)

    def test_the_model_rows_turns_are_counted_apart(self):
        from tests.test_g0370_session_probe import Base, Fake
        counts = {}
        for rows_on in (False, True):
            case = type("Case", (Base,), {"runTest": lambda self: None})()
            case.setUp()
            self.addCleanup(case.doCleanups)  # step() starts patches on the case: stop them, or later modules of the shard see them
            counts[rows_on] = case.step(Fake(case.home), rows_on=rows_on)
        self.assertGreater(counts[True]["row_turns"], 0)
        self.assertLessEqual(counts[True]["row_turns"], modelrows.MAX_ROWS_PER_SLICE)
        self.assertEqual(counts[True]["turns"], counts[False]["turns"], "the rows never change the session turn count")
        self.assertEqual(counts[False]["row_turns"], 0)

    def test_the_only_run_prints_the_measured_line_itself(self):
        source = (REPO / "deploy/container.py").read_text(encoding="utf-8")
        self.assertTrue("switches.spent_line" in source)
        self.assertTrue("switches.SPENT_ENV_SESSION" in source)


class DocsTableTests(unittest.TestCase):
    def test_the_table_says_one_switch_at_a_time_session_probe_first_after_go(self):
        text = (REPO / "docs/modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("one switch at a time", text)
        self.assertIn("session_probe first", text)
        self.assertIn("after the owner says go", text)
        self.assertIn("Spent: session_probe", text)


if __name__ == "__main__":
    unittest.main()
