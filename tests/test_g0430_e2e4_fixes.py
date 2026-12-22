"""G-0430 (e2e four): a limit message that goes to a route CLI's error stream is seen (agy: `Individual quota reached`), the queue gate
follows the owner's limits pause, and a failed helper run names its exit class in fixed words (never the helper's text)."""
from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace

from tests.test_g0368_seed_queue import Base
from umwayi import agents, goalrun, orient, verdictwhy

AGY_ERR = ("error: Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 69h19m14s.\n"
           'AGY_ERROR: {"short_error":"RESOURCE_EXHAUSTED (code 429): Individual quota reached.","status":"RESOURCE_EXHAUSTED"}')


class ExitClassTests(unittest.TestCase):
    def test_the_agy_limit_message_is_a_usage_limit(self):
        self.assertEqual(verdictwhy.exit_class(AGY_ERR), "usage_limit")
        self.assertIn("usage_limit", verdictwhy.EXIT_CLASSES)
        self.assertIn("usage_limit", verdictwhy.NO_RETRY)

    def test_a_bare_quota_word_is_not_a_limit(self):
        self.assertEqual(verdictwhy.exit_class("see the quota settings page"), "other")

    def test_the_other_classes_are_unchanged(self):
        self.assertEqual(verdictwhy.exit_class("the agent closed the connection"), "acp_closed")
        self.assertEqual(verdictwhy.exit_class("not signed in"), "no_login")


class WarmClassTests(unittest.TestCase):
    def test_a_route_limit_names_the_class_and_the_limit_words(self):
        self.assertEqual(orient.warm_class(2, [], {"limit": True}), ("usage_limit", "yes"))
        line = orient.warm_failed_line("u-agy", 2, [], 4.2, {"limit": True})
        self.assertIn("class usage_limit", line)
        self.assertIn("limit words yes", line)

    def test_no_route_facts_keep_the_old_answer(self):
        self.assertEqual(orient.warm_class(2, [])[0], "no_answer")
        self.assertEqual(orient.warm_class(2, ["boom"])[0], "exit_code")
        self.assertEqual(orient.warm_class(2, ["boom"], {"limit": False})[0], "exit_code")

    def test_a_good_exit_is_never_a_limit(self):
        self.assertNotEqual(orient.warm_class(0, [], {"limit": True})[0], "usage_limit")


class ErrSpoolTests(unittest.TestCase):
    def run_with(self, text):
        run = object.__new__(agents._Run)
        run._err_spool = tempfile.TemporaryFile()
        run._err_spool.write(text.encode("utf-8"))
        buf = io.StringIO()
        with redirect_stderr(buf):
            got = run._read_err_spool()
        return run, got, buf.getvalue()

    def test_the_error_stream_is_read_back_and_written_to_the_same_place(self):
        run, got, shown = self.run_with(AGY_ERR)
        self.assertEqual(got, AGY_ERR)
        self.assertEqual(shown.strip(), AGY_ERR)
        self.assertIsNone(run._err_spool)

    def test_a_second_read_gives_nothing_and_a_missing_spool_is_fine(self):
        run, _, _ = self.run_with("x")
        self.assertEqual(run._read_err_spool(), "")

    def test_the_read_is_capped(self):
        _, got, _ = self.run_with("a" * (agents.ERR_SPOOL_MAX + 500))
        self.assertEqual(len(got), agents.ERR_SPOOL_MAX)

    def test_last_route_holds_fixed_facts_only(self):
        agents.forget_route()
        self.assertEqual(agents.last_route(), {})
        agents._LAST_ROUTE.update(limit=True, klass="usage_limit")
        self.assertEqual(agents.last_route(), {"limit": True, "klass": "usage_limit"})
        agents.forget_route()


class QueueCapPauseTests(Base):
    def test_enforced_without_the_pause_as_before(self):
        self.assertEqual(self.go(self.titles(3), cap_uu=300, spent_uu=290), "no_room")

    def test_counted_not_enforced_while_the_pause_holds(self):
        env = {"UMWAYI_SEED_QUEUE": "1", "UMWAYI_LIMITS_PAUSED": "1", "UMWAYI_LIMITS_PAUSED_UNTIL": "2026-12-23"}
        got = self.go(self.titles(3), cap_uu=300, spent_uu=8000, budget_s=36000, environ=env, today="2026-12-21")
        self.assertEqual(got, "pushed")
        self.assertIn("Queue: the day cap is counted, not enforced (limits paused until 2026-12-23).", self.lines)

    def test_an_expired_pause_enforces_the_cap_again(self):
        env = {"UMWAYI_SEED_QUEUE": "1", "UMWAYI_LIMITS_PAUSED": "1", "UMWAYI_LIMITS_PAUSED_UNTIL": "2026-12-23"}
        self.assertEqual(self.go(self.titles(3), cap_uu=300, spent_uu=8000, environ=env, today="2026-12-25"), "no_room")


class FailedRunClassTests(unittest.TestCase):
    def res(self, tail, code=2):
        return SimpleNamespace(code=code, reader=SimpleNamespace(tail=tail, usage=None), why=None)

    def test_the_class_comes_from_the_kept_lines_and_is_one_fixed_word(self):
        word = goalrun._exit_class_of(self.res(["The agent closed the connection. The chat ended (exit 2); no prompt is sent again."]))
        self.assertEqual(word, "acp_closed")
        self.assertIn(word, verdictwhy.EXIT_CLASSES)

    def test_no_lines_is_other(self):
        self.assertEqual(goalrun._exit_class_of(self.res([])), "other")

    def test_the_plan_refusal_line_ends_with_the_exit_class_for_a_bad_exit(self):
        line = goalrun.guide_outcome_line("G-M0012", self.res(["the agent gave no usable session id"]), 7, 0)
        self.assertTrue(line.endswith(", exit class acp_session."), line)
        self.assertNotIn("usable session id", line)

    def test_a_good_exit_keeps_the_old_line(self):
        line = goalrun.guide_outcome_line("G-M0012", self.res([], code=0), 7, 1)
        self.assertTrue(line.endswith("class exit_code."), line)


if __name__ == "__main__":
    unittest.main()
