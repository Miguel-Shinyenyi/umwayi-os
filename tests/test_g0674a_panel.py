"""G-0674a: the judge and panel log rows of the e2e 31 ledger. An accepting judge is not asked again on a recheck note (F4, B8), the OpenCode
judge session line reads its ACP session (F11, Q-1334, Q-1339), one word set for a helper that does not sit (F3, B1, X14), a shadow row
settles from the outcome (Q-1312, Q-1313), and the pick order of plans and rows is logged (Q-1333, Q-1335, C7). Fakes only."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import container, driver, judgecache, judgeprime, panelstep, shadow
from tests.test_g0640_panel_waste import Base
from umwayi import goal, opencodesession, panel


class AcceptIsNotAskedAgain(Base):
    def test_an_accept_is_reused_under_a_recheck_note_and_a_reject_is_asked_again(self):
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        self.vote()
        n = len(self.calls)
        self.vote(note="The last vote of this plan split.")
        self.assertEqual(sorted(set(self.calls[n:])), ["a"], "only the judge that rejected is asked with the note")

    def test_a_changed_plan_asks_the_accepting_judge_again(self):
        self.vote(data="plan one")
        n = len(self.calls)
        self.vote(data="plan two", note="note")
        self.assertEqual(sorted(self.calls[n:]), ["a", "b"])

    def test_plan_key_ignores_notes_and_get_accept_never_returns_a_reject(self):
        k = judgecache.plan_key("a", "s", "q", "data")
        self.assertEqual(k, judgecache.plan_key("a", "s", "q", "data"))
        self.assertNotEqual(k, judgecache.key("a", "s", "q", "data"))
        judgecache.put(self.root, k, panel.Verdict("reject", ("scope",), "x"))
        self.assertIsNone(judgecache.get_accept(self.root, k))
        judgecache.put(self.root, k, panel.Verdict("accept", ("ok",), "x"))
        self.assertEqual(judgecache.get_accept(self.root, k).verdict, "accept")


class OpenCodeJudgeSession(unittest.TestCase):
    def state(self, platform, saved, own="1"):
        found = SimpleNamespace(workdir="/w")
        with mock.patch.dict("os.environ", {"UMWAYI_OPENCODE_OWN_DB": own}), \
                mock.patch.object(judgeprime, "_session", lambda root, helper: (platform, None)), \
                mock.patch("umwayi.agents.load", lambda root: []), mock.patch("umwayi.agents.find", lambda a, n: found), \
                mock.patch.object(opencodesession, "saved_id", lambda root, name, workdir: saved):
            return judgeprime.session_state("/r", "u-opencode")

    def test_opencode_is_resumed_when_its_acp_id_is_kept_new_when_not(self):
        self.assertEqual(self.state("opencode", "ses_abcdefgh12"), "resumed")
        self.assertEqual(self.state("opencode", None), "new")

    def test_none_without_its_own_database_and_for_other_platforms(self):
        self.assertEqual(self.state("opencode", "ses_abcdefgh12", own="0"), "none")
        self.assertEqual(self.state("droid", "ses_abcdefgh12"), "none")


class OneStateWord(unittest.TestCase):
    def test_the_usage_check_line_carries_the_word_and_no_redacted_text(self):
        project = SimpleNamespace(id="self", home="/h", owner=None, user="u-self")
        which = lambda name: "/bin/" + name if name == "muse" else None  # noqa: E731
        with mock.patch.object(container, "status_head", return_value='exit 1, status_head: "muse usage: usage refresh failed (<redacted>)"'):
            report = container.signin_report(project, {}, which, lambda argv, **kw: 1, lambda *a, **k: "x")
        line = next(x for x in report["lines"] if "usage check failed" in x)
        self.assertIn("state not_known", line)
        self.assertNotIn("<redacted>", line)
        self.assertIn("a sign in problem is not proven", line)

    def test_sit_out_words_and_the_panel_line(self):
        report = {"states": {"claude": True, "codex": False}}
        with mock.patch.object(container, "cli_on", lambda cli, environ=None: cli != "kimi"):
            words = container.sit_out_words(report, ("claude", "muse", "codex", "kimi"))
        self.assertEqual(words, {"muse": "not_known", "codex": "not_signed_in", "kimi": "off"})
        line = container.panel_short_line("self", 1, 0, ("claude", "muse"), {"muse": "not_known"})
        self.assertIn("sitting out: muse (not_known)", line)
        self.assertEqual(container.panel_short_line("self", 1, 0, ("claude", "muse")), container.panel_short_line("self", 1, 0, ("claude", "muse"), {}))


class SettleFromOutcome(unittest.TestCase):
    def test_answer_outcome_in_shadow_mode(self):
        self.assertIsNone(shadow._answer_outcome("needs owner", True))
        self.assertIs(shadow._answer_outcome("failed", True), False)
        self.assertIs(shadow._answer_outcome("stopped", True), False)
        self.assertIs(shadow._answer_outcome("failed", False), True)  # outside shadow mode: as before
        self.assertIs(shadow._answer_outcome("queued", True), True)

    def test_a_merge_row_with_a_fix_try_settles_as_fixed_later(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "rows.jsonl"
            row = panel.vote_row("plan", "G-0001", None, panel.MERGE, None)
            shadow.append_row(file, row)
            for fixed in (True, False):
                file.write_text(json.dumps(row) + "\n")
                with mock.patch("umwayi.goalstate.read_goal", lambda root, g: {"approved": True}), \
                        mock.patch.object(shadow.panelbackup, "shadow_on", lambda root: False), \
                        mock.patch.object(shadow, "_fixed_later", lambda root, g, t=None: fixed):
                    self.assertEqual(shadow.settle(d, file), 1)
                last = json.loads(file.read_text().splitlines()[-1])
                self.assertIs(last["fixed_later"], fixed)
                self.assertIs(last["match"], True)

    def test_vote_row_takes_fixed_later(self):
        self.assertIs(panel.vote_row("plan", "G-1", None, panel.MERGE, True, fixed_later=True)["fixed_later"], True)
        self.assertIs(panel.vote_row("plan", "G-1", None, panel.MERGE, True)["fixed_later"], False)


class PickOrder(unittest.TestCase):
    def test_plans_that_hold_tasks_go_first_and_the_order_is_said(self):
        d = driver.Driver.__new__(driver.Driver)
        d.root = "/r"
        with mock.patch("umwayi.gapfeed.blocked_by", lambda root, g: {"G-0003": 4, "G-0007": 1, "G-0005": 0}[g]):
            self.assertEqual(d.plan_pick_order(["G-0007", "G-0005", "G-0003"]), ["G-0003", "G-0007", "G-0005"])
            items = ", ".join(f"{g} ({d.plan_blocks(g)})" for g in ["G-0003", "G-0007"])
        self.assertEqual(driver.REVET_ORDER.format(n=2, items=items),
                         "Panel pick order of 2 waiting plans: G-0003 (4), G-0007 (1). Rule: the plan with the most tasks behind it first, then the newest goal.")

    def test_a_fault_keeps_the_order(self):
        d = driver.Driver.__new__(driver.Driver)
        with mock.patch.object(driver.Driver, "plan_blocks", side_effect=RuntimeError("x")):
            self.assertEqual(d.plan_pick_order(["b", "a"]), ["b", "a"])

    def test_the_row_order_line_is_said_once_for_one_order(self):
        said = []
        ctx = SimpleNamespace(root="/g0674a-root", say=said.append)
        rows = [SimpleNamespace(id="Q-0001", title="G-0001 parked as fix_cap"), SimpleNamespace(id="Q-0002", title="plain row")]
        goal._ROW_ORDER_SAID.clear()
        goal._say_row_order(ctx, rows, {"Q-0001": 3}, False)
        goal._say_row_order(ctx, rows, {"Q-0001": 3}, False)
        goal._say_row_order(ctx, rows, {}, True)
        goal._say_row_order(ctx, rows[:1], {}, False)
        self.assertEqual(said, ["Goal creation: row pick order: Q-0001 (gap, 3 waiting), Q-0002. "
                                "Rule: gap rows first, the row that holds most tasks first, then the oldest."])


if __name__ == "__main__":
    unittest.main()
