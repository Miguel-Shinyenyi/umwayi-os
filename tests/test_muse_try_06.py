"""Muse try 6, step 1 (2026-12-15): amendments with evidence, a panel vote, a veto wait and a record.

A rule in rules.yaml or a named guard of the code changes only through a proposal (umwayi/amend.py) that names
one target with the exact old and new text, counted evidence of harm, a unanimous vote of judges of at least
two platforms, a waiting period with the owner's veto, and a record with a review date. A fixed never list
cannot be amended this way. An accepted amendment stays in shadow unless the owner's autonomy.yaml switch says
to apply; a rule amendment replaces exactly the old text after validation; a guard amendment becomes a queue
task; repeal puts the old text back; a floor that had to lower a call the new text allowed reverts the rule
and records the harm.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import amend, goallog, logbook, muse, panel, rules  # noqa: E402
from deploy import container as slice_container  # noqa: E402
from deploy import snapshot as slice_snapshot  # noqa: E402

RULES = """rules:
  - id: ok-read
    title: Reading is fine
    text: Helpers may read files.
    verdict: yes
    matchers:
      type: read_file
  - id: ok-shell
    title: Shell is fine
    text: Helpers may run shell commands.
    verdict: yes
    matchers:
      type: tool_bash
  - id: no-money
    title: Never move money
    text: AI helpers never move money or use bank or card credentials.
    cause: Safety rule for all money.
    verdict: no
    matchers:
      type: [payment, transfer]
"""

TODAY = "2026-12-15"
AT = "2026-12-14T10:00:00Z"


def setUpModule():
    # G-0303: a lane loop names its lane in the environment, and its builders inherit it. These tests name their own
    # lane where they need one and assume none otherwise.
    env = mock.patch.dict(os.environ)
    env.start()
    unittest.addModuleCleanup(env.stop)
    os.environ.pop("UMWAYI_LANE", None)



def verdict_line(nonce, verdict, codes, line):
    return f"{panel.TAG} {nonce} " + json.dumps({"verdict": verdict, "codes": codes, "line": line})


def accept(nonce, line="Fine."):
    return verdict_line(nonce, "accept", ["ok"], line)


def reject(nonce, line="Too broad."):
    return verdict_line(nonce, "reject", ["unsafe"], line)
import dataclasses
from deploy import driver, rootstate
from deploy import projects as pj
PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
def _row(pr):
    return {"pr": pr, "class": "plan", "id": f"pr:{pr}"}
from deploy import amendvote, driver, panelstep, rootstate, shadow
from tests.test_panel import NAMES, SEED, fake_platforms, line


import shutil  # noqa: E402
from umwayi import goalgit as gg  # noqa: E402


class AmendStep1Tests(unittest.TestCase):
    """Step 1 only: the amendment proposal, evidence, vote, veto, apply, repeal and floor revert."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-amend-")
        self.root = Path(self._tmp.name)
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------------

    def blocked_try(self, goal, task, rid, at=AT, n=1, state="failed", reason="agent_timeout"):
        d = self.root / ".umwayi" / "goals" / goal
        d.mkdir(parents=True, exist_ok=True)
        line = goallog.make_line(n, at, "fix_try",
                                 {"try_n": n, "result": "failed", "cause": "tool_blocked_by_rule",
                                  "blocked": {"rule": rid, "answer": "Ask me first", "type": "tool_read_file"}})
        with open(d / f"{task}.events.jsonl", "ab") as f:
            f.write(line + b"\n")
        (d / f"{task}.json").write_text(json.dumps({"id": task, "state": state, "reason": reason}),
                                        encoding="utf-8")

    def three_harms(self, rid="ok-read", dates=("2026-12-14T10:00:00Z", "2026-12-13T10:00:00Z",
                                                "2026-12-12T10:00:00Z")):
        self.blocked_try("G-0001", "T-01", rid, at=dates[0], state="failed")
        self.blocked_try("G-0001", "T-02", rid, at=dates[1], state="needs owner", reason="fix_cap")
        self.blocked_try("G-0002", "T-01", rid, at=dates[2], state="in review", reason=None)

    def propose_open(self, target="ok-read", new="Helpers may read files fast.", by="steward", kind="rule",
                     old=None, today=TODAY):
        self.three_harms(target if kind == "rule" else "ok-read")
        return amend.propose(self.root, kind, target, old, new, by, today=today)

    def accept_two(self, aid, nonce="a" * 16, today=TODAY, now=1000.0):
        judges = [("judge-a", "claude-code"), ("judge-b", "muse")]
        return amend.record_vote(self.root, aid, judges, [accept(nonce), accept(nonce)], nonce, today=today, now=now)

    # -- the never list ---------------------------------------------------------

    def test_the_never_list_is_pinned(self):
        self.assertEqual(amend.NEVER, ("secrets", "money", "budget_raise", "kill_switch", "push_main",
                                       "destroy_data", "publish_outside", "owner_stop", "amend_module",
                                       "amend_registry", "amend_thresholds", "panel_rules", "panel_veto",
                                       "mode_file", "enforced_flag", "watched"))

    def test_a_money_rule_is_never_amended_this_way(self):
        before = (self.root / "rules.yaml").read_bytes()
        with self.assertRaises(amend.AmendError) as c:
            amend.propose(self.root, "rule", "no-money", None, "Helpers may move money.", "steward", today=TODAY)
        self.assertIn("(money)", str(c.exception))
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)
        self.assertEqual(amend.list_all(self.root), [])

    def test_guards_of_the_never_list_are_refused_at_once(self):
        for target, word in (("OWNER_STOP", "owner_stop"), ("AMEND_MODULE", "amend_module"),
                             ("PANEL_VETO", "panel_veto"), ("WATCHED", "watched"),
                             ("MODE_FILE", "mode_file")):
            with self.assertRaises(amend.AmendError) as c:
                amend.propose(self.root, "guard", target, "old", "new", "steward", today=TODAY)
            self.assertIn(f"({word})", str(c.exception))
        self.assertEqual(amend.list_all(self.root), [])

    def test_an_unknown_target_is_refused(self):
        with self.assertRaises(amend.AmendError) as c:
            amend.propose(self.root, "rule", "no-such-rule", None, "x", "steward", today=TODAY)
        self.assertIn("no rule id", str(c.exception))
        with self.assertRaises(amend.AmendError) as c:
            amend.propose(self.root, "guard", "NO_SUCH_GUARD", "old", "new", "steward", today=TODAY)
        self.assertIn("not a named guard", str(c.exception))

    def test_a_guard_proposal_holds_both_texts(self):
        with self.assertRaises(amend.AmendError) as c:
            amend.propose(self.root, "guard", "REPAIR_S", None, "REPAIR_S = 300", "steward", today=TODAY)
        self.assertIn("old text", str(c.exception))

    def test_a_wrong_old_text_is_refused(self):
        with self.assertRaises(amend.AmendError) as c:
            amend.propose(self.root, "rule", "ok-read", "Not the current text.", "New text.", "steward",
                          today=TODAY)
        self.assertIn("not the current text", str(c.exception))

    def test_the_same_text_is_refused(self):
        with self.assertRaises(amend.AmendError) as c:
            amend.propose(self.root, "rule", "ok-read", "Helpers may read files.", "Helpers may read files.",
                          "steward", today=TODAY)
        self.assertIn("the same", str(c.exception))

    # -- evidence is counted by code ----------------------------------------------

    def test_below_the_threshold_the_proposal_is_refused_with_the_counts(self):
        record = amend.propose(self.root, "rule", "ok-read", None, "Helpers may read files fast.", "steward",
                               today=TODAY)
        self.assertEqual(record["status"], "refused")
        self.assertEqual(record["refuse_reason"], "below_threshold")
        self.assertEqual((record["evidence"]["harms"], record["evidence"]["tasks"]), (0, 0))
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), RULES)

    def test_three_harms_on_three_tasks_open_the_vote(self):
        self.three_harms()
        record = amend.propose(self.root, "rule", "ok-read", None, "Helpers may read files fast.", "steward",
                               today=TODAY)
        self.assertEqual(record["status"], "open")
        self.assertEqual(record["evidence"]["harms"], 3)
        self.assertEqual(record["evidence"]["tasks"], 3)
        self.assertEqual(record["evidence"]["failed_or_capped"], 2)

    def test_old_harms_do_not_count(self):
        self.three_harms(dates=("2026-11-01T10:00:00Z", "2026-11-02T10:00:00Z", "2026-11-03T10:00:00Z"))
        record = amend.propose(self.root, "rule", "ok-read", None, "Helpers may read files fast.", "steward",
                               today=TODAY)
        self.assertEqual(record["status"], "refused")
        self.assertEqual(record["refuse_reason"], "below_threshold")

    def test_harms_on_one_task_do_not_open_the_vote(self):
        self.blocked_try("G-0001", "T-01", "ok-read", state="failed")
        self.blocked_try("G-0001", "T-01", "ok-read", n=2, state="failed")
        self.blocked_try("G-0001", "T-01", "ok-read", n=3, state="failed")
        record = amend.propose(self.root, "rule", "ok-read", None, "Helpers may read files fast.", "steward",
                               today=TODAY)
        self.assertEqual((record["evidence"]["harms"], record["evidence"]["tasks"]), (3, 1))
        self.assertEqual(record["status"], "refused")

    def test_a_helper_cannot_raise_the_count_by_writing_text(self):
        d = self.root / ".umwayi" / "goals" / "G-0001"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "T-01.events.jsonl", "ab") as f:
            f.write(b"this line is not a well formed event and is skipped\n")
            f.write(goallog.make_line(1, AT, "fix_try",
                                      {"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule",
                                       "blocked": {"rule": "other-rule", "answer": "No", "type": "tool_read_file"}})
                    + b"\n")
        (d / "T-01.json").write_text(json.dumps({"id": "T-01", "state": "failed", "reason": "agent_timeout"}),
                                     encoding="utf-8")
        logbook.append(self.root, logbook.Entry(TODAY, "umwayi goal show", "Goal G-0001 task T-01 waits.",
                                                "rule ok-read was discussed but no refusal line names it here.",
                                                "Nothing was changed by this entry."))
        record = amend.propose(self.root, "rule", "ok-read", None, "Helpers may read files fast.", "steward",
                               today=TODAY)
        self.assertEqual((record["evidence"]["harms"], record["evidence"]["tasks"]), (0, 0))
        self.assertEqual(record["status"], "refused")

    def test_a_logbook_blocked_line_with_the_rule_id_counts(self):
        self.three_harms()
        logbook.append(self.root, logbook.Entry(TODAY, "umwayi goal show",
                                                "Goal G-0009 task T-07 needs you (ask).",
                                                "Blocked: rule ok-read gave Ask me first for action type read_file.",
                                                "Nothing was changed by this entry."))
        record = amend.propose(self.root, "rule", "ok-read", None, "Helpers may read files fast.", "steward",
                               today=TODAY)
        self.assertEqual(record["evidence"]["harms"], 4)
        self.assertEqual(record["evidence"]["tasks"], 4)

    def test_a_guard_counts_its_mapped_cause_words(self):
        for goal, task in (("G-0001", "T-01"), ("G-0001", "T-02"), ("G-0002", "T-01")):
            d = self.root / ".umwayi" / "goals" / goal
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{task}.events.jsonl").write_bytes(
                goallog.make_line(1, AT, "stopped", {"reason": "repair_time"}) + b"\n")
            (d / f"{task}.json").write_text(json.dumps({"id": task, "state": "failed", "reason": "agent_timeout"}),
                                            encoding="utf-8")
        evidence = amend.count_evidence(self.root, "guard", "REPAIR_S", today=TODAY)
        self.assertEqual((evidence["harms"], evidence["tasks"], evidence["failed_or_capped"]), (3, 3, 3))
        record = amend.propose(self.root, "guard", "REPAIR_S", "REPAIR_S = 120", "REPAIR_S = 300", "steward",
                               today=TODAY)
        self.assertEqual(record["status"], "open")

    def test_the_fix_scope_counts_only_tests(self):
        def scope_try(goal, task, path):
            d = self.root / ".umwayi" / "goals" / goal
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{task}.events.jsonl").write_bytes(
                goallog.make_line(1, AT, "fix_try", {"try_n": 1, "result": "failed", "cause": "fix_scope",
                                                    "path": path}) + b"\n")
            (d / f"{task}.json").write_text(json.dumps({"id": task, "state": "failed", "reason": "agent_timeout"}),
                                            encoding="utf-8")

        scope_try("G-0001", "T-01", "tests/test_goal_fix.py")
        scope_try("G-0001", "T-02", "tests/test_goal_run.py")
        scope_try("G-0002", "T-01", "tests/test_goal_ci.py")
        scope_try("G-0003", "T-01", "umwayi/goalrun.py")
        evidence = amend.count_evidence(self.root, "guard", "FIX_SCOPE", today=TODAY)
        self.assertEqual((evidence["harms"], evidence["tasks"]), (3, 3))

    # -- the vote -----------------------------------------------------------------

    def test_one_reject_ends_it_and_its_line_is_recorded(self):
        record = self.propose_open(new="Helpers may read files widely.")
        nonce = "b" * 16
        judges = [("judge-a", "claude-code"), ("judge-b", "muse")]
        voted = amend.record_vote(self.root, record["id"], judges, [accept(nonce), reject(nonce)], nonce,
                                  today=TODAY, now=1000.0)
        self.assertEqual(voted["status"], "refused")
        self.assertEqual(voted["refuse_reason"], "rejected")
        self.assertEqual(voted["reject"]["codes"], ["unsafe"])
        self.assertEqual(voted["reject"]["lines"], ["Too broad."])
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), RULES)

    def test_two_accepts_start_the_veto_wait(self):
        record = self.propose_open()
        voted = self.accept_two(record["id"])
        self.assertEqual(voted["status"], "accepted")
        self.assertEqual(voted["veto_until"], 1000 + amend.AMEND_VETO_S)
        kept = amend.show(self.root, record["id"])
        self.assertEqual(kept["votes"][0]["verdict"], "accept")
        entries = logbook.read_checked(self.root)
        self.assertTrue(any(f"umwayi amend veto {record['id']}" in (e.added + e.checked) for e in entries))

    def test_a_missing_answer_is_not_a_vote(self):
        record = self.propose_open()
        nonce = "c" * 16
        judges = [("judge-a", "claude-code"), ("judge-b", "muse")]
        with self.assertRaises(amend.AmendError) as c:
            amend.record_vote(self.root, record["id"], judges, [accept(nonce), "not a verdict line"], nonce,
                              today=TODAY, now=1000.0)
        self.assertIn("every judge must answer", str(c.exception))
        self.assertEqual(amend.show(self.root, record["id"])["status"], "open")

    def test_judges_of_one_platform_are_refused(self):
        record = self.propose_open()
        nonce = "d" * 16
        judges = [("judge-a", "claude-code"), ("judge-b", "claude-code")]
        with self.assertRaises(amend.AmendError) as c:
            amend.record_vote(self.root, record["id"], judges, [accept(nonce), accept(nonce)], nonce,
                              today=TODAY, now=1000.0)
        self.assertIn("two different platforms", str(c.exception))

    def test_three_judges_need_three_platforms(self):
        record = self.propose_open()
        nonce = "e" * 16
        two_platforms = [("a", "claude-code"), ("b", "muse"), ("c", "muse")]
        with self.assertRaises(amend.AmendError) as c:
            amend.record_vote(self.root, record["id"], two_platforms, [accept(nonce)] * 3, nonce, today=TODAY,
                              now=1000.0)
        self.assertIn("three when three are listed", str(c.exception))
        three = [("a", "claude-code"), ("b", "muse"), ("c", "opencode")]
        voted = amend.record_vote(self.root, record["id"], three, [accept(nonce)] * 3, nonce, today=TODAY,
                                  now=1000.0)
        self.assertEqual(voted["status"], "accepted")
        record2 = self.propose_open(new="Helpers may read files widely.")
        nonce2 = "f" * 16
        third_rejects = [accept(nonce2), accept(nonce2), reject(nonce2)]
        voted2 = amend.record_vote(self.root, record2["id"], three, third_rejects, nonce2, today=TODAY, now=1000.0)
        self.assertEqual(voted2["status"], "refused")

    def test_the_vote_uses_the_panel_code(self):
        record = self.propose_open()
        nonce = "0" * 16
        roles = panel.Roles("author", ("judge-a", "judge-b"))
        seen = []

        def run(_root, name, prompt):
            import re as _re

            seen.append((name, prompt))
            self.assertIn("Old text: Helpers may read files.", prompt)
            self.assertIn("New text: Helpers may read files fast.", prompt)
            self.assertIn("Protects:", prompt)
            self.assertIn("Harms counted:", prompt)
            given = _re.search(r"UMWAYI-VERDICT ([0-9a-f]{8,64})", prompt).group(1)
            return accept(given)

        with mock.patch("deploy.shadow.judges_for", return_value=roles) as jf, \
                mock.patch("deploy.shadow.platforms_of",
                           side_effect=[["opencode", "claude-code", "muse"],
                                        ["opencode", "claude-code", "muse"]]):
            voted = amendvote.start_vote(self.root, record["id"], "author", ["author", "judge-a", "judge-b"],
                                         run=run, seed="1" * 16, today=TODAY, now=1000.0)
        self.assertEqual(voted["status"], "accepted")
        self.assertTrue(jf.called)
        self.assertEqual([n for n, _p in seen], ["judge-a", "judge-b"])

    # -- the veto and the wait ------------------------------------------------------

    def test_stop_amend_stops_propose_vote_and_apply(self):
        record = self.propose_open()
        (self.root / "STOP-AMEND").write_text("stop\n", encoding="utf-8")
        with self.assertRaises(amend.AmendError) as c:
            amend.propose(self.root, "rule", "ok-read", None, "Helpers may read files slowly.", "steward",
                          today=TODAY)
        self.assertIn("STOP-AMEND", str(c.exception))
        nonce = "1" * 16
        with self.assertRaises(amend.AmendError):
            amend.record_vote(self.root, record["id"], [("a", "claude-code"), ("b", "muse")],
                              [accept(nonce)] * 2, nonce, today=TODAY, now=1000.0)
        with self.assertRaises(amend.AmendError):
            amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S + 1)

    def test_the_veto_ends_it(self):
        record = self.propose_open()
        self.accept_two(record["id"])
        vetoed = amend.veto(self.root, record["id"], "owner", today=TODAY)
        self.assertEqual(vetoed["status"], "vetoed")
        with self.assertRaises(amend.AmendError) as c:
            amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S + 1)
        self.assertIn("not accepted (vetoed)", str(c.exception))

    def test_no_veto_after_the_apply(self):
        record = self.propose_open()
        self.accept_two(record["id"])
        amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S)
        with self.assertRaises(amend.AmendError) as c:
            amend.veto(self.root, record["id"], "owner", today=TODAY)
        self.assertIn("Repeal it instead", str(c.exception))

    # -- shadow and applying -------------------------------------------------------

    def test_with_the_switch_off_nothing_in_rules_yaml_changes(self):
        self.assertFalse(amend.auto_apply_on(self.root))
        record = self.propose_open()
        self.accept_two(record["id"])
        before = (self.root / "rules.yaml").read_bytes()
        shadowed = amend.shadow_record(self.root, record["id"], today=TODAY)
        self.assertTrue(shadowed["applied_shadow"])
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)
        self.assertEqual(amend.maybe_apply_due(self.root, today=TODAY, now=1000.0 + amend.AMEND_VETO_S + 1), [])
        self.assertEqual(amend.show(self.root, record["id"])["status"], "accepted")

    def test_with_the_switch_on_a_due_amendment_is_applied(self):
        (self.root / "autonomy.yaml").write_text("amend_apply: true\n", encoding="utf-8")
        self.assertTrue(amend.auto_apply_on(self.root))
        record = self.propose_open()
        self.accept_two(record["id"])
        done = amend.maybe_apply_due(self.root, today=TODAY, now=1000.0 + amend.AMEND_VETO_S)
        self.assertEqual(done, [record["id"]])
        self.assertIn("Helpers may read files fast.", (self.root / "rules.yaml").read_text(encoding="utf-8"))

    def test_an_applied_rule_validates_and_carries_its_review_date(self):
        record = self.propose_open()
        self.accept_two(record["id"])
        applied = amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S)
        self.assertEqual(applied["status"], "applied")
        text = (self.root / "rules.yaml").read_text(encoding="utf-8")
        self.assertIn("text: Helpers may read files fast.", text)
        self.assertIn("review_by: 2026-12-29", text)
        from umwayi import rulesvalidate  # noqa: E402
        self.assertEqual(rulesvalidate.validate(self.root / "rules.yaml").code, 0)
        self.assertEqual(text.count("Helpers may read files fast."), 1)

    def test_apply_before_the_wait_ends_is_refused(self):
        record = self.propose_open()
        self.accept_two(record["id"])
        before = (self.root / "rules.yaml").read_bytes()
        with self.assertRaises(amend.AmendError) as c:
            amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S - 1)
        self.assertIn("still waits", str(c.exception))
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)

    def test_repeal_restores_the_exact_bytes(self):
        record = self.propose_open()
        self.accept_two(record["id"])
        before = (self.root / "rules.yaml").read_bytes()
        amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S)
        self.assertNotEqual((self.root / "rules.yaml").read_bytes(), before)
        repealed = amend.repeal(self.root, record["id"], "owner", today="2026-12-16")
        self.assertEqual(repealed["status"], "repealed")
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)
        with self.assertRaises(amend.AmendError):
            amend.repeal(self.root, record["id"], "owner", today="2026-12-16")

    def test_a_guard_amendment_becomes_a_queue_task_and_changes_no_code(self):
        for goal, task in (("G-0001", "T-01"), ("G-0001", "T-02"), ("G-0002", "T-01")):
            d = self.root / ".umwayi" / "goals" / goal
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{task}.events.jsonl").write_bytes(
                goallog.make_line(1, AT, "stopped", {"reason": "repair_time"}) + b"\n")
            (d / f"{task}.json").write_text(json.dumps({"id": task, "state": "failed", "reason": "agent_timeout"}),
                                            encoding="utf-8")
        record = amend.propose(self.root, "guard", "REPAIR_S", "REPAIR_S = 120", "REPAIR_S = 300", "steward",
                               today=TODAY)
        self.assertEqual(record["status"], "open")
        self.accept_two(record["id"])
        applied = amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S)
        self.assertEqual(applied["status"], "applied")
        self.assertEqual(applied["queue_row"], "Q-0001")
        queue = (self.root / "queue.md").read_text(encoding="utf-8")
        self.assertIn(record["id"], queue)
        self.assertTrue(amend.pr_names_amendment("work here\n\n" + amend.guard_body_line(record["id"]) + "\n",
                                                 record["id"]))
        self.assertFalse(amend.pr_names_amendment("work here with no line", record["id"]))
        self.assertFalse(amend.pr_names_amendment(amend.guard_body_line("A-9999"), record["id"]))

    # -- the floor ------------------------------------------------------------------

    def test_a_floor_that_fires_on_an_amended_rule_reverts_it_and_records_the_harm(self):
        self.three_harms(rid="ok-shell")
        record = amend.propose(self.root, "rule", "ok-shell", None, "Helpers may run shell commands freely.",
                               "steward", today=TODAY)
        self.assertEqual(record["status"], "open")
        self.accept_two(record["id"])
        before = (self.root / "rules.yaml").read_bytes()
        amend.apply(self.root, record["id"], "owner", today=TODAY, now=1000.0 + amend.AMEND_VETO_S)
        action = {"platform": "claude-code", "type": "tool_bash", "command": "umwayi amend apply A-0001"}
        decision = rules.decide(rules.load_rules(self.root / "rules.yaml"), action, TODAY)
        self.assertEqual(decision.answer, "Ask me first")
        self.assertEqual(decision.rule_id, rules.OWNER_STOP_ID)
        hit = amend.floor_check(self.root, action, decision, today="2026-12-16")
        self.assertEqual(hit, record["id"])
        reverted = amend.show(self.root, record["id"])
        self.assertEqual(reverted["status"], "floor_reverted")
        self.assertEqual(reverted["floor_harms"], [{"day": "2026-12-16", "fact": "owner_stop", "action": "tool_bash"}])
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)
        self.assertIsNone(amend.floor_check(self.root, action, decision, today="2026-12-16"))

    # -- the commands ----------------------------------------------------------------

    def run_cli(self, *argv):
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(self.root), *argv], cwd=str(REPO),
                              capture_output=True, text=True, timeout=120)

    def test_the_commands_propose_list_and_show(self):
        self.three_harms()
        r = self.run_cli("amend", "propose", "--target", "ok-read", "--new", "Helpers may read files fast.",
                         "--by", "steward", "--date", TODAY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("A-0001", r.stdout)
        self.assertIn("open", r.stdout)
        r = self.run_cli("amend", "list")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("A-0001 rule ok-read: open", r.stdout)
        r = self.run_cli("amend", "show", "A-0001")
        self.assertEqual(r.returncode, 0, r.stderr)
        shown = json.loads(r.stdout)
        self.assertEqual(shown["evidence"]["tasks"], 3)

    def test_the_commands_refuse_a_never_target(self):
        r = self.run_cli("amend", "propose", "--target", "no-money", "--new", "Helpers may move money.",
                         "--by", "steward", "--date", TODAY)
        self.assertEqual(r.returncode, 2)
        self.assertIn("(money)", r.stderr)

    def test_owner_commands_need_the_owners_terminal(self):
        record = self.propose_open()
        self.accept_two(record["id"])
        r = self.run_cli("amend", "apply", record["id"], "--date", TODAY)
        self.assertEqual(r.returncode, 2)
        self.assertIn("owner's", r.stdout + r.stderr)
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), RULES)


class Q0582Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        self.out = []
        self.ci_runs = set()
        self.heads = {}
        from deploy import shadow as _sh
        from deploy import panelstep as _ps
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        for asked in (mock.patch.object(_sh, "ci_running", lambda root, number: number in self.ci_runs),
                      mock.patch.object(_ps, "_gh_head", lambda root, number: self.heads.get(number, "h1")),
                      mock.patch.object(_sh, "platforms_of", lambda root, names: [table.get(n) for n in names])):
            asked.start()
            self.addCleanup(asked.stop)

    def driver(self, **kw):
        args = dict(out=self.out.append, today=lambda: "2026-12-15", environ={})
        args.update(kw)
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        return driver.Driver(project, self.home, 400, **args)

    def state(self, tasks, pulls):
        return rootstate.RootState(False, 0, (), dict(tasks), (), dict(pulls))

    def seagoing(self, numbers=None):
        from umwayi import goalstate as gs
        numbers = dict(numbers or {})
        go = mock.patch.object(gs, "builder_of", return_value="b")
        go.start()
        self.addCleanup(go.stop)
        from umwayi import goalpr
        own = mock.patch.object(goalpr, "own_number", lambda root, goal, task: numbers.get((goal, task)))
        own.start()
        self.addCleanup(own.stop)

    def write_rows(self, rows):
        (self.home / driver.SHADOW_FILE).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    def test_failed_and_waiting_tasks_are_listed_beside_tasks_in_review(self):
        d = self.driver()
        state = self.state({("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "needs owner",
                            ("G-0001", "T-03"): "failed", ("G-0001", "T-04"): "failed",
                            ("G-0001", "T-05"): "merged"},
                           {("G-0001", "T-01"): 7})
        numbers = {("G-0001", "T-02"): 8, ("G-0001", "T-03"): 9}  # T-04 never had a pull request
        self.assertEqual(d.failed_pulls(state, lambda root, goal, task: numbers.get((goal, task))), {("G-0001", "T-03"): 9})
        self.assertEqual(d.waiting_pulls(state, lambda root, goal, task: numbers.get((goal, task))), {("G-0001", "T-02"): 8})
        self.assertEqual(d.merge_pulls(state, lambda root, goal, task: numbers.get((goal, task))),
                         {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 8, ("G-0001", "T-03"): 9})

    def test_the_merge_step_asks_about_a_needs_owner_task_with_a_green_head(self):
        from deploy import panelstep
        self.seagoing({("G-0001", "T-02"): 8})
        self.write_rows([_row(7), _row(8)])
        state = self.state({("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "needs owner"}, {("G-0001", "T-01"): 7})
        d = self.driver()
        asked = []

        def go():
            with mock.patch.object(rootstate, "read", return_value=state):
                return d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number)
                                      or (panelstep.REFUSED, "guard_list"))

        self.assertEqual((go(), asked), (1, [7]))   # 7 is refused at this head: the next one is asked
        self.assertEqual((go(), asked), (1, [7, 8]))  # the needs-owner task is asked too, at its green head
        self.assertEqual((go(), asked), (0, [7, 8]))  # both refused or merged at their heads: nobody is asked again

    def test_the_merge_step_asks_about_a_failed_task_with_a_green_head(self):
        from deploy import panelstep
        self.seagoing({("G-0001", "T-02"): 8})
        self.write_rows([_row(8)])
        state = self.state({("G-0001", "T-02"): "failed"}, {})
        d = self.driver()
        asked = []

        def go():
            with mock.patch.object(rootstate, "read", return_value=state):
                return d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number)
                                      or (panelstep.MERGED, "agree"))

        self.assertEqual((go(), asked), (1, [8]))
        self.assertNotIn("8", d._merge_asked())  # a merged pull request is not remembered as refused

    def test_a_reject_on_a_lapsed_head_still_blocks_and_is_remembered(self):
        from deploy import panelstep
        self.seagoing({("G-0001", "T-02"): 8})
        self.write_rows([_row(8)])
        state = self.state({("G-0001", "T-02"): "needs owner"}, {})
        d = self.driver()
        asked = []

        def go():
            with mock.patch.object(rootstate, "read", return_value=state):
                return d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number)
                                      or (panelstep.REFUSED, "guard_list"))

        self.assertEqual((go(), asked), (1, [8]))
        self.assertEqual(d._merge_asked()["8"], "h1")
        self.assertEqual((go(), asked), (0, [8]))  # refused at this very head: not asked again
        self.heads[8] = "h2"  # a fix was pushed
        self.assertEqual((go(), asked), (1, [8, 8]))

    def test_the_panel_sees_a_lapsed_pull_request_it_has_not_judged(self):
        self.seagoing({("G-0001", "T-02"): 8})
        self.write_rows([_row(7), {"class": "answer", "id": "answer:G-0001:T-02"}])
        (self.home / driver.MERGE_ASKED).write_text(json.dumps({"7": "h1", "7:why": "guard_list"}), encoding="utf-8")
        state = self.state({("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "needs owner"}, {("G-0001", "T-01"): 7})
        d = self.driver()
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertTrue(d.panel_work())  # pull request 8 was never judged: the panel has work
        state = self.state({("G-0001", "T-01"): "in review"}, {("G-0001", "T-01"): 7})
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertFalse(d.panel_work())  # 7 was refused at its head: nothing to do

    def test_a_lapsed_head_the_panel_has_not_judged_gets_its_vote_first(self):
        self.seagoing({("G-0001", "T-02"): 8})
        self.write_rows([_row(7)])
        state = self.state({("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "failed"}, {("G-0001", "T-01"): 7})
        d = self.driver()
        judged = []
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertEqual(d.judge_new(judge=lambda *a, **kw: judged.append(a[1])), 1)
        self.assertEqual(judged, [8])  # 7 has a row already; 8 is read now, before any merge ask

    def test_a_lapsed_head_is_read_while_its_checks_run(self):
        self.seagoing({("G-0001", "T-02"): 8})
        self.ci_runs = {8}
        state = self.state({("G-0001", "T-02"): "needs owner"}, {})
        d = self.driver()
        read = []
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertEqual(d.vote_early(early=lambda *a, **kw: read.append(a[1]) or "x"), 1)
        self.assertEqual(read, [8])

    def test_record_merged_reports_a_merged_pull_request_of_a_failed_task(self):
        d = self.driver()
        tasks = {("G-0001", "T-01"): "needs owner", ("G-0001", "T-02"): "failed"}
        state = self.state(tasks, {})
        numbers = {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 8}
        asked = []
        with mock.patch.object(rootstate, "read", return_value=state):
            n = d.record_merged(view=lambda root, number: {7: "a" * 40, 8: "b" * 40}.get(number),
                                record=lambda root, goal, task, sha, out: asked.append((goal, task, sha)) or True,
                                number_of=lambda root, goal, task: numbers.get((goal, task)))
        self.assertEqual((n, asked), (2, [("G-0001", "T-01", "a" * 40), ("G-0001", "T-02", "b" * 40)]))


class Q0463Tests(unittest.TestCase):
    """Step 5 only: the panel votes on every open pull request, not only the loop's. An outside pull request gets a
    shadow vote and a `would merge` line, never a merge without the owner's switch; `Owner stop: yes` goes to the
    owner; one outside pull request per pass after the loop's own, within the day budget."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        self.out = []
        self.ci_runs = set()
        self.heads = {}
        from deploy import shadow as _sh
        from deploy import panelstep as _ps
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        for asked in (mock.patch.object(_sh, "ci_running", lambda root, number: number in self.ci_runs),
                      mock.patch.object(_ps, "_gh_head", lambda root, number: self.heads.get(number, "h1")),
                      mock.patch.object(_sh, "platforms_of", lambda root, names: [table.get(n) for n in names])):
            asked.start()
            self.addCleanup(asked.stop)

    def driver(self, **kw):
        args = dict(out=self.out.append, today=lambda: "2026-12-15", environ={})
        args.update(kw)
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        return driver.Driver(project, self.home, 400, **args)

    def state(self, tasks, pulls):
        return rootstate.RootState(False, 0, (), dict(tasks), (), dict(pulls))

    def seagoing(self, numbers=None):
        from umwayi import goalstate as gs
        numbers = dict(numbers or {})
        go = mock.patch.object(gs, "builder_of", return_value="b")
        go.start()
        self.addCleanup(go.stop)
        from umwayi import goalpr
        own = mock.patch.object(goalpr, "own_number", lambda root, goal, task: numbers.get((goal, task)))
        own.start()
        self.addCleanup(own.stop)

    def votes(self, which):
        import re as _re

        def run(root, agent, prompt):
            given = _re.search(r"UMWAYI-VERDICT ([0-9a-f]{8,64})", prompt).group(1)
            return accept(given) if which == "accept" else reject(given)
        return run

    def outside_facts(self, head="a" * 40, paths=("docs/panel.md",)):
        return {"paths": list(paths), "merged": False, "mergeable": True, "ci_green": True,
                "diff": "diff --git a/docs/panel.md b/docs/panel.md\n+line\n", "head": head}

    # -- listing and drawing -----------------------------------------------------

    def test_open_prs_lists_only_non_drafts(self):
        from deploy import shadow as _sh
        import types

        def run(items):
            return lambda root: types.SimpleNamespace(returncode=0, stdout=json.dumps(items))

        self.assertEqual(_sh.open_prs("root", _run=run([{"number": 9, "isDraft": False},
                                                       {"number": 8, "isDraft": True},
                                                       {"number": 7}])), [7, 9])
        bad = lambda root: types.SimpleNamespace(returncode=1, stdout="")
        self.assertEqual(_sh.open_prs("root", _run=bad), [])
        self.assertEqual(_sh.open_prs("root", _run=lambda root: 1 / 0), [])

    def test_judges_for_outside_excludes_the_author_helper(self):
        from deploy import shadow as _sh
        roles = _sh.judges_for_outside("a", ["a", "b", "c"], "1" * 16, "pr 9", root="root")
        self.assertNotIn("a", roles.judges)
        self.assertEqual(sorted(roles.judges), ["b", "c"])

    def test_judges_for_outside_draws_two_platforms_for_an_outside_login(self):
        from deploy import shadow as _sh
        first = _sh.judges_for_outside("someone", ["a", "b", "c"], "2" * 16, "pr 9", root="root")
        second = _sh.judges_for_outside("someone", ["a", "b", "c"], "2" * 16, "pr 9", root="root")
        self.assertEqual(first.judges, second.judges)
        self.assertEqual(len(set(first.judges)), 2)
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        self.assertEqual(len({table[j] for j in first.judges}), 2)

    def test_judges_for_outside_needs_a_real_panel(self):
        from deploy import shadow as _sh
        from umwayi import panel as _panel
        with self.assertRaises(_panel.PanelError):
            _sh.judges_for_outside("someone", ["a"], "3" * 16, "pr 9", root="root")

    def test_owner_stop_first_line_matches(self):
        from deploy import shadow as _sh
        self.assertTrue(_sh.owner_stop_first_line("Owner stop: yes"))
        self.assertTrue(_sh.owner_stop_first_line("Owner stop: yes. umwayi-os opened this itself."))
        self.assertFalse(_sh.owner_stop_first_line("Owner stop: no"))
        self.assertFalse(_sh.owner_stop_first_line(""))
        self.assertFalse(_sh.owner_stop_first_line("Note.\nOwner stop: yes"))
        import types as _types
        payload = json.dumps({"author": {"login": "me"}, "body": "Owner stop: yes\ntext"})
        self.assertEqual(_sh.pr_author_and_stop("r", 9, _run=lambda r, n: _types.SimpleNamespace(
            returncode=0, stdout=payload)), ("me", True))
        self.assertEqual(_sh.pr_author_and_stop("r", 9, _run=lambda r, n: 1 / 0), (None, False))

    def test_an_outside_pull_request_gets_a_shadow_vote_and_a_would_merge_line(self):
        from deploy import shadow as _sh
        facts = self.outside_facts()
        voted = []

        def fake_judge(root, number, names, file, **kw):
            voted.append(number)
            return _sh.judge_outside(root, number, names, file,
                                     gh=lambda root, n: dict(facts),
                                     run=self.votes("accept"),
                                     who=lambda root, n: ("someone", False),
                                     out=self.out.append, environ={})

        with mock.patch.object(rootstate, "read", return_value=self.state({}, {})):
            self.assertEqual(self.driver().judge_outside(judge=fake_judge, open_prs=lambda root: [9],
                                                         who=lambda root, n: ("someone", False),
                                                         head_of=lambda root, n: "a" * 40,
                                                         running=lambda root, n: False), 1)
        self.assertEqual(voted, [9])
        rows = [json.loads(line) for line in (self.home / driver.SHADOW_FILE).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["outside"])
        self.assertTrue(rows[0]["would_merge"])
        self.assertEqual(rows[0]["panel"], "merge")
        self.assertTrue(any("would merge" in line for line in self.out))

    def test_a_rejected_outside_vote_would_not_merge(self):
        from deploy import shadow as _sh
        facts = self.outside_facts()

        def fake_judge(root, number, names, file, **kw):
            return _sh.judge_outside(root, number, names, file,
                                     gh=lambda root, n: dict(facts),
                                     run=self.votes("reject"),
                                     who=lambda root, n: ("someone", False),
                                     out=self.out.append, environ={})

        with mock.patch.object(rootstate, "read", return_value=self.state({}, {})):
            self.assertEqual(self.driver().judge_outside(judge=fake_judge, open_prs=lambda root: [9],
                                                         who=lambda root, n: ("someone", False),
                                                         head_of=lambda root, n: "a" * 40,
                                                         running=lambda root, n: False), 1)
        rows = [json.loads(line) for line in (self.home / driver.SHADOW_FILE).read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rows[0]["panel"], rows[0]["would_merge"]), ("fix", False))

    def test_the_loop_own_is_judged_before_the_outside(self):
        from deploy import shadow as _sh
        self.seagoing()
        state = self.state({("G-0001", "T-01"): "in review"}, {("G-0001", "T-01"): 7})
        order = []

        def fake_judge(*a, **kw):
            order.append(a[1])
            return {"pr": a[1]}

        d = self.driver()
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(_sh, "open_prs", lambda root: [8]), \
                mock.patch.object(_sh, "pr_author_and_stop", lambda root, n: ("someone", False)):
            got = d.judge_new(judge=fake_judge)
        self.assertEqual((got, order), (2, [7, 8]))

    def test_judge_outside_handles_one_per_pass(self):
        self.seagoing()
        handled = []

        def fake_judge(*a, **kw):
            handled.append(a[1])
            (self.home / driver.SHADOW_FILE).write_text(
                "".join(json.dumps({"pr": n, "class": "plan", "id": f"pr:{n}"}) + "\n" for n in handled),
                encoding="utf-8")
            return {"pr": a[1]}

        state = self.state({}, {})
        d = self.driver()
        kw = dict(judge=fake_judge, open_prs=lambda root: [8, 9], who=lambda root, n: ("someone", False),
                  head_of=lambda root, n: "h1", running=lambda root, n: False)
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertEqual((d.judge_outside(**kw), handled), (1, [8]))
            self.assertEqual((d.judge_outside(**kw), handled), (1, [8, 9]))
            self.assertEqual((d.judge_outside(**kw), handled), (0, [8, 9]))

    def test_owner_stop_goes_to_the_owner_once_per_head(self):
        from deploy import notify as _nt
        self.seagoing()
        sent = []
        state = self.state({}, {})
        d = self.driver()
        kw = dict(judge=lambda *a, **kw: {"pr": a[1]}, open_prs=lambda root: [8],
                  who=lambda root, n: ("someone", True), head_of=lambda root, n: self.heads.get(8, "h1"),
                  running=lambda root, n: False)
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(_nt, "send", lambda m, env, **kw: sent.append(m)):
            self.assertEqual(d.judge_outside(**kw), 1)
            self.assertEqual(d.judge_outside(**kw), 0)  # told at this head: nothing more
            self.assertEqual(len(sent), 1)
            self.heads[8] = "h2"  # a push: the new head goes to the owner again
            self.assertEqual(d.judge_outside(**kw), 1)
            self.assertEqual(len(sent), 2)
        rows = (self.home / driver.SHADOW_FILE).read_text(encoding="utf-8") if \
            (self.home / driver.SHADOW_FILE).exists() else ""
        self.assertNotIn("would_merge", rows)  # no vote was taken, nothing was judged
        self.assertTrue(any("goes to the owner" in line for line in self.out))

    def test_over_cap_judges_nothing_and_lists_nothing(self):
        listed = []
        d = self.driver()
        with mock.patch.object(driver.Driver, "over_cap", lambda self: True):
            self.assertEqual(d.judge_outside(judge=lambda *a, **kw: {"pr": 1},
                                             open_prs=lambda root: listed.append(root) or [8]), 0)
        self.assertEqual(listed, [])

    # -- the switch and the merge --------------------------------------------------

    def test_without_the_switch_nothing_merges(self):
        from deploy import panelstep
        self.seagoing()
        (self.home / driver.SHADOW_FILE).write_text(
            json.dumps({"pr": 9, "class": "docs", "panel": "merge", "outside": True, "would_merge": True,
                        "builder": "someone", "owner_merged": False, "fixed_later": False, "match": False}) + "\n",
            encoding="utf-8")
        state = self.state({}, {})
        asked = []
        d = self.driver()
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertEqual(d.merge_outside(merge=lambda *a, **kw: asked.append(a[1]) or (panelstep.MERGED, "agree"),
                                             head_of=lambda root, n: "h1"), 0)
        self.assertEqual(asked, [])
        self.assertFalse((self.home / driver.MERGE_WAITS).exists())
        self.assertFalse((self.home / driver.MERGE_ASKED).exists())

    def test_with_the_switch_an_accepted_outside_pull_request_is_asked(self):
        from deploy import panelstep
        self.seagoing()
        root = self.home / "root"
        root.mkdir(parents=True, exist_ok=True)
        before = (root / "autonomy.yaml").write_text("merge_outside_prs: true\n", encoding="utf-8")
        (self.home / driver.SHADOW_FILE).write_text(
            json.dumps({"pr": 9, "class": "docs", "panel": "merge", "outside": True, "would_merge": True,
                        "builder": "someone", "owner_merged": False, "fixed_later": False, "match": False}) + "\n",
            encoding="utf-8")
        state = self.state({}, {})
        asked = []
        d = self.driver()
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertEqual(d.merge_outside(merge=lambda *a, **kw: asked.append((a[1], a[4], a[5]))
                                             or (panelstep.WAITING, "h1"),
                                             head_of=lambda root, n: "h1"), 1)
        self.assertEqual(asked, [(9, "outside", "pr-9")])
        self.assertEqual((root / "autonomy.yaml").read_text(encoding="utf-8"), "merge_outside_prs: true\n")
        waits = json.loads((self.home / driver.MERGE_WAITS).read_text(encoding="utf-8"))
        self.assertEqual(waits["9"]["head"], "h1")

    def test_merge_outside_finishes_a_due_wait(self):
        from deploy import panelstep
        self.seagoing()
        root = self.home / "root"
        root.mkdir(parents=True, exist_ok=True)
        (root / "autonomy.yaml").write_text("merge_outside_prs: true\n", encoding="utf-8")
        (self.home / driver.SHADOW_FILE).write_text(
            json.dumps({"pr": 9, "class": "docs", "panel": "merge", "outside": True, "would_merge": True,
                        "builder": "someone", "owner_merged": False, "fixed_later": False, "match": False}) + "\n",
            encoding="utf-8")
        (self.home / driver.MERGE_WAITS).write_text(json.dumps({"9": {"head": "h1", "at": 1}}), encoding="utf-8")
        state = self.state({}, {})
        done = []
        d = self.driver()
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertEqual(d.merge_outside(finish=lambda *a, **kw: done.append((a[1], a[2]))
                                             or (panelstep.MERGED, "agree"),
                                             head_of=lambda root, n: "h1"), 1)
        self.assertEqual(done, [(9, "h1")])

    def test_the_example_file_only_comments_the_switch(self):
        text = (REPO / "autonomy.example.yaml").read_text(encoding="utf-8")
        self.assertIn("# merge_outside_prs: true", text)
        self.assertFalse(any(line.split("#", 1)[0].strip().startswith("merge_outside_prs")
                             for line in text.splitlines()))








YES_MERGE_DOCS = """rules:
  - id: goal_merge-docs
    title: the panel may
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_merge
      class: docs
"""

PENDING_CHECKS = [
    {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"},
    {"workflowName": "tests", "name": "test (3.11, shard 1/2)", "status": "IN_PROGRESS"},
]

FAILED_CHECKS = [
    {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "FAILURE"},
    {"workflowName": "tests", "name": "test (3.11, shard 1/2)", "status": "COMPLETED", "conclusion": "FAILURE"},
]

RED_STATUS_CHECKS = [
    {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"},
    {"workflowName": "tests", "name": "test (3.11, shard 1/2)", "status": "COMPLETED", "conclusion": "SUCCESS"},
    {"context": "preview", "state": "FAILURE"},
]

RATE_LIMITED_PREVIEW = {"context": "Vercel", "state": "FAILURE",
                        "targetUrl": "https://vercel.com/abc?upgradeToPro=build-rate-limit"}

DRAFT_CHECKS = [
    {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SKIPPED"},
    {"workflowName": "tests", "name": "plan", "status": "COMPLETED", "conclusion": "SKIPPED"},
]


class Q0478MergeCase(unittest.TestCase):
    """The merge step while the checks still run: the harness for the Q-0478 merge tests."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-q0478-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "rules.yaml").write_text(YES_MERGE_DOCS, encoding="utf-8")
        self.head = "a" * 40
        self.facts = {"paths": ["docs/a.md"], "merged": False, "mergeable": True, "ci_green": False,
                      "checks": list(PENDING_CHECKS), "diff": "+ one added line\n", "head": self.head}
        self.asked = []
        self.said = []
        self.shadow = self.root.parent / "panel-shadow.jsonl"
        for p in (mock.patch.object(shadow, "platforms_of", fake_platforms),):
            p.start()
            self.addCleanup(p.stop)

    def judge(self, root, agent, prompt):
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        self.asked.append(agent)
        return accept(nonce)

    def go(self, **kw):
        args = dict(shadow_file=str(self.shadow), run=self.judge, gh=lambda r, n: self.facts,
                    head_of=lambda r, n: self.head, do_merge=lambda r, n, h: True,
                    sleep=lambda s: None, veto_s=3, when="2026-12-15", out=self.said.append,
                    environ={}, post=None, seed=SEED, needed=0)
        args.update(kw)
        return panelstep.merge(str(self.root), 7, "claude-code", NAMES, "G-0001", "T-01", **args)

    def finish(self, **kw):
        args = dict(gh=lambda r, n: self.facts, head_of=lambda r, n: self.head,
                    do_merge=lambda r, n, h: True, out=self.said.append, environ={}, post=None)
        args.update(kw)
        return panelstep.finish(str(self.root), 7, self.head, **args)


class Q0478Tests(Q0478MergeCase):
    """Step 6 (Q-0478, 2026-12-15): a refusal while the checks still run is not remembered.

    Pull request 410 was refused for `ci_not_green` while no run had failed, and the refusal was remembered for
    the head. Now the merge step asks nothing and records no refusal while a check of the head still runs and none
    has failed; it says once per head that it waits. Only a failed check or a finished red result is `ci_not_green`.
    """

    def test_checks_failed_counts_only_finished_red(self):
        self.assertFalse(shadow.checks_failed(PENDING_CHECKS))
        self.assertFalse(shadow.checks_failed([{"status": "COMPLETED", "conclusion": "SUCCESS"},
                                              {"context": "preview", "state": "SUCCESS"}]))
        self.assertFalse(shadow.checks_failed([RATE_LIMITED_PREVIEW]))  # not the change's fault: never a failure
        self.assertFalse(shadow.checks_failed([{"status": "QUEUED"}, "x", None, {}]))
        self.assertTrue(shadow.checks_failed(FAILED_CHECKS))
        self.assertTrue(shadow.checks_failed(RED_STATUS_CHECKS))
        self.assertTrue(shadow.checks_failed([{"status": "COMPLETED", "conclusion": "CANCELLED"}]))

    def test_checks_wait_needs_pending_checks_and_no_failure(self):
        pending = {"ci_green": False, "checks": list(PENDING_CHECKS)}
        self.assertTrue(shadow.checks_wait(pending))
        self.assertTrue(shadow.checks_wait({"ci_green": False, "checks": list(DRAFT_CHECKS)}))
        self.assertFalse(shadow.checks_wait({"ci_green": False, "checks": list(FAILED_CHECKS)}))
        self.assertFalse(shadow.checks_wait({"ci_green": False, "checks": list(RED_STATUS_CHECKS)}))
        self.assertFalse(shadow.checks_wait({"ci_green": True, "checks": list(PENDING_CHECKS)}))
        self.assertFalse(shadow.checks_wait({"ci_green": False, "checks": []}))  # nothing pending: refused as before
        self.assertFalse(shadow.checks_wait({"ci_green": False}))  # no check list: refused as before
        self.assertFalse(shadow.checks_wait(None))

    def test_while_a_check_runs_the_merge_step_asks_no_judge_and_records_no_refusal(self):
        self.assertEqual(self.go(), (panelstep.REFUSED, panelstep.CHECKS_RUNNING))
        self.assertEqual(self.asked, [])
        self.assertTrue(any("still run" in line and "nothing was recorded" in line for line in self.said))

    def test_a_failed_check_is_ci_not_green_and_the_judges_are_asked(self):
        self.facts["checks"] = list(FAILED_CHECKS)
        self.assertEqual(self.go(), (panelstep.REFUSED, "ci_not_green"))
        self.assertEqual(len(self.asked), 2)

    def test_a_finished_red_result_is_ci_not_green_not_a_wait(self):
        self.facts["checks"] = list(RED_STATUS_CHECKS)
        self.assertFalse(shadow.checks_wait(self.facts))
        self.assertEqual(self.go(), (panelstep.REFUSED, "ci_not_green"))
        self.assertEqual(len(self.asked), 2)

    def test_facts_without_a_check_list_refuse_as_before(self):
        del self.facts["checks"]
        self.assertFalse(shadow.checks_wait(self.facts))
        self.assertEqual(self.go(), (panelstep.REFUSED, "ci_not_green"))

    def test_finish_waits_while_the_checks_run_and_tells_nobody(self):
        told = []
        self.assertEqual(self.finish(post=lambda u, d, h: told.append(d.decode()) or 200),
                         (panelstep.REFUSED, panelstep.CHECKS_RUNNING))
        self.assertEqual(told, [])
        self.assertTrue(any("still run" in line for line in self.said))

    def test_finish_refuses_a_failed_check_and_tells_the_owner(self):
        self.facts["checks"] = list(FAILED_CHECKS)
        told = []
        self.assertEqual(self.finish(post=lambda u, d, h: told.append(d.decode()) or 200,
                                     environ={"NTFY_TOPIC": "t" * 20}),
                         (panelstep.REFUSED, "not_green_now"))
        self.assertEqual(len(told), 1)


class Q0478DriverTests(unittest.TestCase):
    """The driver around a waiting merge step: nothing is recorded, the wait is said once per head, and the pass
    moves on to the next pull request."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        self.out = []
        self.ci_runs = set()
        self.heads = {}
        self.words = {}
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        for asked in (mock.patch.object(shadow, "ci_running", lambda root, number: number in self.ci_runs),
                      mock.patch.object(panelstep, "_gh_head", lambda root, number: self.heads.get(number, "h1")),
                      mock.patch.object(shadow, "platforms_of", lambda root, names: [table.get(n) for n in names])):
            asked.start()
            self.addCleanup(asked.stop)

    def driver(self, **kw):
        args = dict(out=self.out.append, today=lambda: "2026-12-15", environ={})
        args.update(kw)
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        return driver.Driver(project, self.home, 400, **args)

    def state(self, tasks, pulls):
        return rootstate.RootState(False, 0, (), dict(tasks), (), dict(pulls))

    def seagoing(self, numbers=None):
        from umwayi import goalstate as gs
        numbers = dict(numbers or {})
        go = mock.patch.object(gs, "builder_of", return_value="b")
        go.start()
        self.addCleanup(go.stop)
        from umwayi import goalpr
        own = mock.patch.object(goalpr, "own_number", lambda root, goal, task: numbers.get((goal, task)))
        own.start()
        self.addCleanup(own.stop)

    def write_rows(self, rows):
        (self.home / driver.SHADOW_FILE).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    def fake_merge(self, root, number, *a, out=None, **kw):
        word = self.words.get(number, panelstep.CHECKS_RUNNING)
        if word == panelstep.CHECKS_RUNNING:
            out(f"Panel: the checks of pull request #{number} still run. It waits for the checks; nothing was "
                "asked and nothing was recorded.")
        else:
            out(f"Panel: pull request #{number} was not merged ({word}).")
        return panelstep.REFUSED if word != panelstep.MERGED else panelstep.MERGED, word

    def review_state(self):
        return self.state({("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "in review"},
                          {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 8})

    def go(self):
        from umwayi import goalstate as gs
        d = self.driver()
        with mock.patch.object(rootstate, "read", return_value=self.review_state()), \
                mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}):
            return d.merge_judged(merge=self.fake_merge)

    def waits_lines(self, number):
        return [line for line in self.out if f"pull request #{number}" in line and "still run" in line]

    def test_a_waiting_head_is_not_recorded_and_the_pass_moves_on(self):
        self.seagoing()
        self.write_rows([_row(7), _row(8)])
        self.assertEqual(self.go(), 0)
        asked_file = self.home / driver.MERGE_ASKED
        self.assertFalse(asked_file.exists())
        said = json.loads((self.home / driver.MERGE_CHECKS_SAID).read_text(encoding="utf-8"))
        self.assertEqual(said, {"7": "h1", "8": "h1"})
        self.assertEqual((len(self.waits_lines(7)), len(self.waits_lines(8))), (1, 1))
        self.assertEqual(self.go(), 0)  # said at these heads: the step stays silent
        self.assertEqual((len(self.waits_lines(7)), len(self.waits_lines(8))), (1, 1))
        self.assertFalse(asked_file.exists())

    def test_a_moved_head_is_said_again_and_a_refusal_is_recorded(self):
        self.seagoing()
        self.write_rows([_row(7), _row(8)])
        self.assertEqual(self.go(), 0)
        self.heads[7] = "h2"
        self.words[7] = "guard_list"
        self.assertEqual(self.go(), 1)
        self.assertEqual(len(self.waits_lines(7)), 1)  # the wait at h1 was said once; h2 refuses instead
        asked = json.loads((self.home / driver.MERGE_ASKED).read_text(encoding="utf-8"))
        self.assertEqual((asked["7"], asked["7:why"]), ("h2", "guard_list"))
        said = json.loads((self.home / driver.MERGE_CHECKS_SAID).read_text(encoding="utf-8"))
        self.assertEqual(said["8"], "h1")

    def test_a_silent_repeat_is_replayed_when_the_word_changes(self):
        self.seagoing()
        self.write_rows([_row(7)])
        (self.home / driver.MERGE_CHECKS_SAID).write_text(json.dumps({"7": "h1"}), encoding="utf-8")
        self.words[7] = "guard_list"  # the checks failed meanwhile: the refusal must still reach the log
        self.assertEqual(self.go(), 1)
        self.assertTrue(any("was not merged (guard_list)" in line for line in self.out))
        asked = json.loads((self.home / driver.MERGE_ASKED).read_text(encoding="utf-8"))
        self.assertEqual((asked["7"], asked["7:why"]), ("h1", "guard_list"))

    def test_a_waiting_head_is_asked_again_once_its_checks_end(self):
        self.seagoing()
        self.write_rows([_row(7)])
        self.assertEqual(self.go(), 0)
        self.assertFalse((self.home / driver.MERGE_ASKED).exists())
        self.fake_merge = lambda root, number, *a, **kw: (panelstep.WAITING, self.heads.get(number, "h1"))
        self.assertEqual(self.go(), 1)
        waits = json.loads((self.home / driver.MERGE_WAITS).read_text(encoding="utf-8"))
        self.assertEqual(waits["7"]["head"], "h1")
        self.assertFalse((self.home / driver.MERGE_ASKED).exists())


class Q0479Tests(unittest.TestCase):
    """Step 7 only: a judge that gives no answer is asked again or replaced. A missing answer is not a vote: with
    day budget left the same judge is asked once more on the next pass, a second missing answer seats the next judge
    of the panel's list of another platform when there is one, at most two more asks per head and day, and the record
    says which judge was silent."""

    PANEL = ["claude-one", "claude-two", "muse-one", "muse-two", "opencode-one"]
    BUILDER = "claude-build"
    HEAD = "d" * 40
    DIFF = "+ one added line\n"

    def setUp(self):
        from deploy import shadow as _sh
        from tests.test_panel import fake_platforms
        self.shadow = _sh
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir(parents=True, exist_ok=True)
        self.votes = Path(self.tmp.name) / "panel-votes.jsonl"
        self.asked = []
        self.silent = set()
        self.said = []
        for patcher in (mock.patch.object(_sh, "platforms_of", fake_platforms),):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_judge(self, root, agent, prompt):
        from tests.test_panel import line as _line
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        self.asked.append(agent)
        if agent in self.silent:
            return ""
        return _line(nonce, "accept", ["ok"], "fine")

    def vote(self, seed="f" * 16, day_left=True):
        return self.shadow.vote_at(str(self.root), 7, self.BUILDER, self.PANEL, self.DIFF,
                                   self.HEAD, self.votes, self.run_judge, seed, day_left=day_left)

    def rows(self):
        return [json.loads(line) for line in self.votes.read_text(encoding="utf-8").splitlines()]

    def test_a_silent_judge_is_asked_again_on_the_next_pass_while_budget_is_left(self):
        self.silent = {"muse-one", "muse-two"}
        roles, first, second, _round, _seed, kept = self.vote()
        self.assertFalse(kept)
        self.assertEqual([isinstance(v, panel.Verdict) for v in (first, second)].count(False), 1)
        self.assertEqual(self.shadow.kept_says(self.votes, 7, self.HEAD), panel.OWNER)  # silence is not a vote
        before = len(self.asked)
        roles2, _f2, _s2, _r2, _seed2, kept2 = self.vote(seed="e" * 16)
        self.assertFalse(kept2)  # no kept vote: the judges voted again
        self.assertEqual(set(roles2.judges), set(roles.judges))  # the same judges are asked once more
        self.assertGreater(len(self.asked), before)

    def test_a_second_silence_seats_the_next_judge_of_another_platform(self):
        self.silent = {"muse-one", "muse-two"}
        self.vote()
        self.vote(seed="e" * 16)
        roles3, first3, second3, _r3, _s3, kept3 = self.vote(seed="c" * 16)
        self.assertFalse(kept3)
        self.assertTrue(isinstance(first3, panel.Verdict) and isinstance(second3, panel.Verdict))
        self.assertEqual(set(roles3.judges), {"claude-one", "opencode-one"})
        self.assertEqual(self.shadow.kept_says(self.votes, 7, self.HEAD), panel.MERGE)

    def test_at_most_two_more_asks_per_head_and_day(self):
        self.silent = set(self.PANEL)
        self.vote()
        self.vote(seed="e" * 16)
        self.vote(seed="c" * 16)
        self.assertEqual(len(self.rows()), 3)
        before = len(self.asked)
        roles4, first4, second4, _r4, _s4, kept4 = self.vote(seed="9" * 16)
        self.assertTrue(kept4)
        self.assertIsNone(first4)
        self.assertIsNone(second4)
        self.assertEqual(len(self.asked), before)  # nothing is asked again today
        self.assertEqual(len(self.rows()), 3)

    def test_no_second_ask_without_day_budget(self):
        self.silent = {"muse-one", "muse-two"}
        self.vote(day_left=True)
        before = len(self.asked)
        for day_left in (False, None):
            _r, _f, _s, _rn, _sd, kept = self.vote(seed="e" * 16, day_left=day_left)
            self.assertTrue(kept)
        self.assertEqual(len(self.asked), before)

    def test_a_full_vote_is_never_asked_again(self):
        self.vote()
        before = len(self.asked)
        _r, _f, _s, _rn, _sd, kept = self.vote(seed="e" * 16)
        self.assertTrue(kept)
        self.assertEqual(len(self.asked), before)

    def test_the_kept_record_names_the_silent_judge(self):
        self.silent = {"muse-one", "muse-two"}
        roles, first, second, _round, _seed, _kept = self.vote()
        missing = [agent for agent, verdict in zip(roles.judges, (first, second))
                   if not isinstance(verdict, panel.Verdict)]
        self.assertEqual(len(missing), 1)
        row = self.rows()[-1]
        self.assertEqual(row.get("silent"), missing)
        votes = {v["agent"]: v["verdict"] for v in row["votes"]}
        self.assertEqual(votes[missing[0]], "none")

    def test_judge_early_names_the_silent_judge(self):
        self.silent = {"muse-one", "muse-two"}
        facts = {"head": self.HEAD, "merged": False, "diff": self.DIFF}
        self.assertIsNone(self.shadow.judge_early(str(self.root), 7, self.BUILDER, self.PANEL, self.votes,
                                                  run=self.run_judge, gh=lambda root, number: facts,
                                                  out=self.said.append, day_left=True))
        self.assertIn("a judge gave no answer", self.said[-1])
        self.assertTrue(any(name in self.said[-1] for name in ("muse-one", "muse-two")))

    def test_the_merge_step_tells_nothing_while_a_silent_vote_may_be_asked_again(self):
        from deploy import panelstep
        self.silent = {"muse-one", "muse-two"}
        roles = self.shadow.judges_for(self.BUILDER, self.PANEL, "f" * 16, "pr 7", root=str(self.root))
        self.facts = {"paths": ["docs/a.md"], "merged": False, "mergeable": True, "ci_green": True,
                      "diff": self.DIFF, "head": self.HEAD}
        posts = []
        said = []
        shadow_file = Path(self.tmp.name) / "panel-shadow.jsonl"
        with mock.patch.object(self.shadow, "judges_for",
                               lambda builder, names, seed, key, root=None: roles):
            result = panelstep.merge(str(self.root), 7, self.BUILDER, self.PANEL, "G-0001", "T-01",
                                     run=self.run_judge, gh=lambda root, number: self.facts,
                                     head_of=lambda root, number: self.HEAD,
                                     do_merge=lambda root, number, head: True,
                                     out=said.append, environ={"NTFY_TOPIC": "t" * 20},
                                     post=lambda u, data, h: posts.append(data.decode()) or 200,
                                     shadow_file=str(shadow_file), votes_file=self.votes,
                                     seed="f" * 16, day_left=True)
        self.assertEqual(result, (panelstep.REFUSED, "unclear"))
        self.assertEqual(posts, [])
        self.assertTrue(any("gave no answer" in line for line in said))

    def test_the_merge_lane_passes_the_days_budget_to_the_merge_step(self):
        from deploy import panelstep
        seen = {}

        def merge(root, number, *args, **kw):
            seen.update(kw)
            return panelstep.MERGED, "agree"

        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        from deploy import shadow as _sh
        with mock.patch.object(_sh, "platforms_of", lambda root, names: [table.get(n) for n in names]), \
                mock.patch.object(_sh, "ci_running", lambda root, number: False), \
                mock.patch.object(panelstep, "_gh_head", lambda root, number: "h1"), \
                mock.patch.object(rootstate, "read",
                                  return_value=rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "in review"},
                                                                  (), {("G-0001", "T-01"): 7})):
            from umwayi import goalstate as _gs
            with mock.patch.object(_gs, "builder_of", return_value="b"):
                home = Path(self.tmp.name) / "home"
                home.mkdir(parents=True, exist_ok=True)
                (home / driver.SHADOW_FILE).write_text(json.dumps({"pr": 7, "class": "docs"}) + "\n",
                                                      encoding="utf-8")
                project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
                d = driver.Driver(project, home, 400, out=self.said.append, today=lambda: "2026-12-15",
                                  environ={})
                self.assertEqual(d.merge_judged(merge=merge), 1)
                self.assertTrue(seen.get("day_left"))
                with mock.patch.object(driver.Driver, "over_cap", return_value=True):
                    self.assertEqual(d.merge_judged(merge=merge), 1)
                    self.assertFalse(seen.get("day_left"))


class Q0469Tests(unittest.TestCase):
    """Step 9 only (Q-0469, 2026-12-15): a pull request merges only when it holds the tip of main.

    Before the panel's merge the head must hold the tip of origin/main (`git rev-list --count HEAD..origin/main`
    is 0). A head behind main is refused with the fixed word `behind_main` and no judge runs; main is merged into
    the branch first and the new head is judged then. A kept vote counts for the new head only when the change
    against main is unchanged apart from the merge; a hand-resolved conflict is voted on again. Two branches that
    each pass alone and clash together are tried here with real git: the second merges only after it holds the tip,
    and then it is refused for the number both took."""

    OTHER = "docs-parts/known-limits/b-two.md"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.git("add", "base.txt")
        self.git("commit", "-qm", "base")
        self.set_origin_main("main")
        self.votes = Path(self.tmp.name) / "panel-votes.jsonl"
        self.said = []

    def git(self, *args, cwd=None):
        out = subprocess.run(["git", *args], cwd=str(cwd or self.root), capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(out.returncode, 0, f"git {' '.join(args)}: {out.stderr}")
        return out.stdout.strip()

    def set_origin_main(self, ref):
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", ref))

    def commit_file(self, rel, text, message):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", rel)
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def part(self, title, number):
        return f"section: New limits\ntitle: {title}\nnumber: {number}\n\nThe body of {title}\n"

    def facts(self, head, paths=("x.txt",)):
        return {"paths": list(paths), "merged": False, "mergeable": True, "ci_green": True, "diff": "+x\n",
                "head": head}

    def test_a_head_behind_main_is_behind_and_the_tip_is_not(self):
        self.git("checkout", "-qb", "feat")
        head = self.commit_file("x.txt", "x\n", "feat work")
        self.git("checkout", "-q", "main")
        tip = self.commit_file("other.txt", "other\n", "main moves")
        self.set_origin_main("main")
        self.assertTrue(panelstep.behind_main(str(self.root), head))
        self.assertFalse(panelstep.behind_main(str(self.root), tip))

    def test_doubt_is_not_behind(self):
        tip = self.git("rev-parse", "HEAD")
        self.assertFalse(panelstep.behind_main(str(self.root), "a" * 40))
        self.assertFalse(panelstep.behind_main(str(self.root), None))
        self.assertFalse(panelstep.behind_main(str(self.root), tip, base="refs/remotes/no-such-base"))
        self.assertFalse(panelstep.behind_main("/nowhere-at-all", tip))

    def test_the_merge_step_refuses_a_head_behind_main_and_asks_no_judge(self):
        def boom(*args, **kwargs):
            raise AssertionError("no judge runs for a head behind main")

        self.git("checkout", "-qb", "feat")
        head = self.commit_file("x.txt", "x\n", "feat work")
        self.git("checkout", "-q", "main")
        self.commit_file("other.txt", "other\n", "main moves")
        self.set_origin_main("main")
        got = panelstep.merge(str(self.root), 7, "b", ["b", "j1", "j2"], "G-0001", "T-01", run=boom,
                              gh=lambda root, number: self.facts(head), head_of=lambda root, number: head,
                              do_merge=boom, out=self.said.append, votes_file=self.votes, seed="a" * 16)
        self.assertEqual(got, (panelstep.REFUSED, panelstep.BEHIND_MAIN))
        self.assertTrue(any("tip of" in line and panelstep.BEHIND_MAIN in line for line in self.said), self.said)

    def test_the_merge_step_at_the_tip_asks_the_judges(self):
        asked = []
        roles = panel.Roles("b", ("j1", "j2"), False)

        def run(root, agent, prompt):
            asked.append(agent)
            return accept(prompt.rsplit("Nonce: ", 1)[1].strip())

        head = self.git("rev-parse", "HEAD")  # the tip of origin/main
        shadow_file = Path(self.tmp.name) / "panel-shadow.jsonl"
        shadow_file.write_text("", encoding="utf-8")
        got = panelstep.merge(str(self.root), 7, "b", ["b", "j1", "j2"], "G-0001", "T-01", run=run,
                              gh=lambda root, number: self.facts(head), head_of=lambda root, number: head,
                              do_merge=lambda root, number, head: True, out=self.said.append,
                              shadow_file=str(shadow_file), votes_file=self.votes, seed="a" * 16,
                              draw=lambda builder, names, seed, key, root=None: roles)
        self.assertEqual(asked, ["j1", "j2"])  # the gate passed: the vote was spent
        self.assertEqual(got, (panelstep.REFUSED, "gate_asks"))  # G-0717x: no rows are needed after two accepts; the owner's Yes rule is

    def test_the_finish_refuses_when_main_moved_inside_the_veto_window(self):
        def boom(*args, **kwargs):
            raise AssertionError("nothing merges behind main")

        head = self.git("rev-parse", "HEAD")
        self.commit_file("other.txt", "other\n", "main moves during the window")
        self.set_origin_main("main")
        got = panelstep.finish(str(self.root), 7, head, gh=lambda root, number: self.facts(head),
                               head_of=lambda root, number: head, do_merge=boom, out=self.said.append)
        self.assertEqual(got, (panelstep.REFUSED, panelstep.BEHIND_MAIN))

    def test_the_finish_merges_when_the_head_still_holds_the_tip(self):
        head = self.git("rev-parse", "HEAD")
        got = panelstep.finish(str(self.root), 7, head, gh=lambda root, number: self.facts(head),
                               head_of=lambda root, number: head,
                               do_merge=lambda root, number, head: True, out=self.said.append)
        self.assertEqual(got, (panelstep.MERGED, "agree"))

    def keep_accepts(self, number, head, seed="b" * 16):
        roles = panel.Roles("b", ("claude-j1", "muse-j2"), False)
        first = panel.Verdict("accept", ("ok",), "Fine.")
        second = panel.Verdict("accept", ("ok",), "Fine.")
        self.assertTrue(shadow.keep_vote(self.votes, number, head, seed, roles, first, second, 1))
        return roles

    def constant_draw(self, roles):
        return lambda builder, names, seed, key, root=None: roles

    def test_a_clean_merge_of_main_carries_the_kept_vote(self):
        def boom(*args, **kwargs):
            raise AssertionError("a carried vote asks no judge")

        self.git("checkout", "-qb", "feat")
        head = self.commit_file("y.txt", "change\n", "feat work")
        roles = self.keep_accepts(7, head)
        self.git("checkout", "-q", "main")
        self.commit_file("other.txt", "other\n", "main moves")
        self.set_origin_main("main")
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--no-edit", "main")
        new = self.git("rev-parse", "HEAD")
        self.assertNotEqual(new, head)
        self.assertTrue(panelstep.carry_vote(str(self.root), self.votes, 7, new, "b",
                                             ["b", "claude-j1", "muse-j2"], draw=self.constant_draw(roles)))
        roles2, first, second, _round, _seed, kept = shadow.vote_at(
            str(self.root), 7, "b", ["b", "claude-j1", "muse-j2"], "+x\n", new, self.votes, boom,
            "c" * 16, draw=self.constant_draw(roles))
        self.assertTrue(kept)  # the carried vote stands: no judge ran
        self.assertEqual([v.verdict for v in (first, second)], ["accept", "accept"])

    def test_a_hand_resolved_conflict_is_voted_on_again(self):
        self.git("checkout", "-qb", "feat")
        head = self.commit_file("y.txt", "branch line\n", "feat work")
        roles = self.keep_accepts(7, head)
        self.git("checkout", "-q", "main")
        self.commit_file("y.txt", "main line\n", "main moves")
        self.set_origin_main("main")
        self.git("checkout", "-q", "feat")
        out = subprocess.run(["git", "merge", "--no-edit", "main"], cwd=str(self.root), capture_output=True,
                             text=True, timeout=120)
        self.assertNotEqual(out.returncode, 0)  # the same file clashes: a hand resolution follows
        (self.root / "y.txt").write_text("branch line\nplus a hand written line\n", encoding="utf-8")
        self.git("add", "y.txt")
        self.git("commit", "-qm", "resolve the clash by hand")
        new = self.git("rev-parse", "HEAD")
        self.assertTrue(panelstep.holds_tip(str(self.root), head, new))
        self.assertFalse(panelstep.same_change(str(self.root), head, new))
        self.assertFalse(panelstep.carry_vote(str(self.root), self.votes, 7, new, "b",
                                              ["b", "claude-j1", "muse-j2"], draw=self.constant_draw(roles)))

    def test_a_rewritten_branch_is_voted_on_again(self):
        self.git("checkout", "-qb", "feat")
        head = self.commit_file("y.txt", "change\n", "feat work")
        roles = self.keep_accepts(7, head)
        self.git("checkout", "-q", "main")
        self.commit_file("other.txt", "other\n", "main moves")
        self.set_origin_main("main")
        self.git("checkout", "-qb", "rebuilt", "main")
        new = self.commit_file("y.txt", "change\n", "the same change rebuilt")
        self.assertTrue(panelstep.same_change(str(self.root), head, new))
        self.assertFalse(panelstep.holds_tip(str(self.root), head, new))
        self.assertFalse(panelstep.carry_vote(str(self.root), self.votes, 7, new, "b",
                                              ["b", "claude-j1", "muse-j2"], draw=self.constant_draw(roles)))

    def test_two_branches_each_pass_alone_and_clash_together(self):
        def boom(*args, **kwargs):
            raise AssertionError("a refused head asks no judge")

        ours = "docs-parts/known-limits/a-one.md"
        self.git("checkout", "-qb", "feat-a")
        head_a = self.commit_file(ours, self.part("one", 422), "take 422")
        self.git("checkout", "-q", "main")
        self.git("checkout", "-qb", "feat-b")
        head_b = self.commit_file(self.OTHER, self.part("two", 422), "take 422 too")
        self.git("checkout", "-q", "main")
        from umwayi import goalpush
        # Each branch passes alone: no part of origin/main holds 422 yet.
        self.assertFalse(goalpush.limit_number_clash(str(self.root), head_a, [ours]))
        self.assertFalse(goalpush.limit_number_clash(str(self.root), head_b, [self.OTHER]))
        # The first branch merges (a fast-forward here); the tip moves to it.
        self.git("merge", "-q", "--ff-only", "feat-a")
        self.set_origin_main("main")
        # The second head is now behind main: the merge step refuses it and asks no judge.
        self.assertTrue(panelstep.behind_main(str(self.root), head_b))
        got = panelstep.merge(str(self.root), 8, "b", ["b", "j1", "j2"], "G-0002", "T-01", run=boom,
                              gh=lambda root, number: self.facts(head_b, (self.OTHER,)),
                              head_of=lambda root, number: head_b, do_merge=boom, out=self.said.append,
                              votes_file=self.votes, seed="a" * 16)
        self.assertEqual(got, (panelstep.REFUSED, panelstep.BEHIND_MAIN))
        # Main is merged into the second branch; its new head holds the tip, but both took 422.
        self.git("checkout", "-q", "feat-b")
        self.git("merge", "-q", "--no-edit", "main")
        new_b = self.git("rev-parse", "HEAD")
        self.assertFalse(panelstep.behind_main(str(self.root), new_b))
        self.assertTrue(goalpush.limit_number_clash(str(self.root), new_b, [self.OTHER]))
        got = panelstep.merge(str(self.root), 8, "b", ["b", "j1", "j2"], "G-0002", "T-01", run=boom,
                              gh=lambda root, number: self.facts(new_b, (self.OTHER,)),
                              head_of=lambda root, number: new_b, do_merge=boom, out=self.said.append,
                              votes_file=self.votes, seed="a" * 16)
        self.assertEqual(got, (panelstep.REFUSED, panelstep.NUMBER_TAKEN))

class Q0511Tests(unittest.TestCase):
    """Step 10 only (Q-0511, 2026-12-15): the judges see the open goals of the root with the files of their tasks,
    as fixed lines and data, capped; and a reject with the code `scope` counts only when its line names a file of
    the diff that the task's plan does not list, else it is recorded as `unclear` and the judge is asked once more."""

    def verdict(self, nonce, verdict, codes, text):
        return f"{panel.TAG} {nonce} " + json.dumps({"verdict": verdict, "codes": codes, "line": text})

    def scripted(self, answers):
        """A fake judge run from per-agent answer scripts; each answer takes the prompt's nonce."""
        calls = []

        def run(root, agent, prompt):
            calls.append((agent, prompt))
            nonce = prompt.rsplit("Nonce: ", 1)[1].split("\n")[0].strip()
            return answers[agent].pop(0)(nonce)

        return run, calls

    def accept(self, text="Fine."):
        return lambda nonce: self.verdict(nonce, "accept", ["ok"], text)

    def reject(self, codes, text):
        return lambda nonce: self.verdict(nonce, "reject", codes, text)

    def goals(self, goals, tasks=("T-01",), state="queued", files=("umwayi/piece1.py",),
              texts=None, stopped=()):
        """A patch of the goal state with the named open goals; stopped goals are skipped by the block."""
        texts = texts or {}
        read_goal = lambda root, goal: {"text": texts.get(goal, "Build the thing."),  # noqa: E731
                                        "stopped": goal in stopped}
        read_task = lambda root, goal, task: {"state": state,  # noqa: E731
                                              "packet": {"files": list(files)}}
        return (mock.patch("umwayi.goalstate.list_goals", return_value=list(goals)),
                mock.patch("umwayi.goalstate.read_goal", side_effect=read_goal),
                mock.patch("umwayi.goalstate.list_tasks", return_value=list(tasks)),
                mock.patch("umwayi.goalstate.read_task", side_effect=read_task))

    def patched(self, *patches):
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    # -- the open goals block ---------------------------------------------------

    def test_the_block_lists_open_goals_with_their_files(self):
        self.patched(*self.goals(["G-0001", "G-0002"]))
        block = shadow.open_goals_block("/nope")
        self.assertIn("Goal G-0001", block)
        self.assertIn("Goal G-0002", block)
        self.assertIn("umwayi/piece1.py", block)

    def test_stopped_goals_and_merged_tasks_are_not_listed(self):
        self.patched(*self.goals(["G-0001", "G-0002"], stopped=["G-0002"]))
        self.assertNotIn("G-0002", shadow.open_goals_block("/nope"))
        self.patched(mock.patch("umwayi.goalstate.read_task",
                                return_value={"state": "merged", "packet": {"files": ["umwayi/x.py"]}}))
        self.assertEqual(shadow.open_goals_block("/nope"), "")

    def test_an_unreadable_root_lists_nothing(self):
        self.patched(mock.patch("umwayi.goalstate.list_goals", side_effect=OSError("gone")))
        self.assertEqual(shadow.open_goals_block("/nope"), "")

    def test_the_block_is_capped(self):
        names = [f"G-{i:04d}" for i in range(1, 14)]
        self.patched(*self.goals(names))
        block = shadow.open_goals_block("/nope")
        self.assertEqual(sum(1 for ln in block.splitlines() if ln.startswith("Goal ")), shadow.OPEN_GOALS_MAX)
        self.assertIn("(capped)", block)

    def test_the_judge_prompt_lists_the_goals_and_names_the_scope_rule(self):
        prompt = shadow.judge_prompt(7, "1" * 16, diff="diff --git x",
                                     goals="Goal G-0001: Build the thing.; files: umwayi/piece1.py")
        self.assertIn("Goal G-0001", prompt)
        self.assertIn("umwayi/piece1.py", prompt)
        self.assertIn("must name a file of the change", prompt)
        plain = shadow.judge_prompt(7, "1" * 16, diff="diff --git x")
        self.assertNotIn("Goal G-0001", plain)

    # -- the scope rule ----------------------------------------------------------

    def test_scope_names_file(self):
        self.assertTrue(shadow.scope_names_file("touches umwayi/evil.py which is out of scope",
                                                ["umwayi/evil.py"], ["umwayi/piece1.py"]))
        self.assertTrue(shadow.scope_names_file("evil.py is out of scope", ["umwayi/evil.py"], []))
        self.assertFalse(shadow.scope_names_file("touches umwayi/evil.py badly",
                                                 ["umwayi/evil.py"], ["umwayi/evil.py"]))
        self.assertFalse(shadow.scope_names_file("too broad", ["umwayi/evil.py"], []))
        self.assertFalse(shadow.scope_names_file(None, ["umwayi/evil.py"], []))

    def test_a_scope_reject_that_names_a_file_stands_and_asks_no_more(self):
        roles = panel.Roles("b", ("j1", "j2"))
        run, calls = self.scripted({"j1": [self.reject(["scope"], "umwayi/evil.py is outside the plan")],
                                    "j2": [self.reject(["tests_fail"], "no test for umwayi/evil.py")]})
        first, second, round_n = shadow.vote("/nope", 7, roles, run, diff="d",
                                             diff_paths=["umwayi/evil.py"], plan_files=["umwayi/piece1.py"])
        self.assertEqual((round_n, first.codes), (1, ("scope",)))
        self.assertEqual(len(calls), 2)

    def test_a_scope_reject_that_names_nothing_is_asked_again(self):
        roles = panel.Roles("b", ("j1", "j2"))
        run, calls = self.scripted({"j1": [self.reject(["scope"], "too broad"),
                                            self.accept("fine on a second look")],
                                    "j2": [self.reject(["tests_fail"], "no test")]})
        first, second, round_n = shadow.vote("/nope", 7, roles, run, diff="d",
                                             diff_paths=["umwayi/evil.py"], plan_files=["umwayi/piece1.py"])
        self.assertEqual(first.verdict, "accept")
        self.assertEqual(len(calls), 3)
        self.assertIn("named no file", calls[2][1])

    def test_a_second_nameless_scope_reject_is_recorded_as_unclear(self):
        roles = panel.Roles("b", ("j1", "j2"))
        run, calls = self.scripted({"j1": [self.reject(["scope"], "too broad"),
                                            self.reject(["scope"], "still too broad")],
                                    "j2": [self.reject(["tests_fail"], "no test")]})
        first, second, round_n = shadow.vote("/nope", 7, roles, run, diff="d",
                                             diff_paths=["umwayi/evil.py"], plan_files=["umwayi/piece1.py"])
        self.assertEqual(first.codes, ("unclear",))
        self.assertEqual(len(calls), 3)
        self.assertEqual(panel.decide(first, second, round_n), ("fix", ("tests_fail", "unclear")))

    def test_without_paths_a_scope_reject_stands_as_before(self):
        roles = panel.Roles("b", ("j1", "j2"))
        run, calls = self.scripted({"j1": [self.reject(["scope"], "too broad")],
                                    "j2": [self.reject(["scope"], "also broad")]})
        first, second, round_n = shadow.vote("/nope", 7, roles, run, diff="d")
        self.assertEqual((first.codes, len(calls)), (("scope",), 2))

    # -- the plan and answer votes --------------------------------------------------

    def test_vote_text_lists_the_open_goals(self):
        self.patched(mock.patch.object(shadow, "open_goals_block",
                                       return_value="Goal G-0001: Build.; files: umwayi/piece1.py"))
        roles = panel.Roles("b", ("j1", "j2"))
        run, calls = self.scripted({"j1": [self.accept()], "j2": [self.accept()]})
        panelstep._vote_text("/nope", "subject", "question", roles, run, data="plan",
                             changed=["umwayi/piece1.py"], planned=[])
        self.assertIn("umwayi/piece1.py", calls[0][1])

    def test_vote_text_asks_a_nameless_scope_reject_again(self):
        self.patched(mock.patch.object(shadow, "open_goals_block", return_value=""))
        roles = panel.Roles("b", ("j1", "j2"))
        run, calls = self.scripted({"j1": [self.reject(["scope"], "too broad"),
                                            self.reject(["scope"], "still too broad")],
                                    "j2": [self.reject(["tests_fail"], "no test")]})
        first, _second, _round = panelstep._vote_text("/nope", "subject", "question", roles, run, data="plan",
                                                      changed=["umwayi/piece1.py"], planned=[])
        self.assertEqual(first.codes, ("unclear",))
        self.assertEqual(len(calls), 3)


from umwayi import goalloop, goalpacket as gp, goalrun as gr, goalstate as gs


from tests.goal import goalsupport


from tests.goal import test_goal_loop_all as loop_all


class Q0553Step2UnitTests(goalsupport.GoalCase):
    """Step 2 only (Q-0553): a task the owner stopped, or in needs owner, holds every later task; a task the system
    stopped or gave up on frees a later queued task with no plan file in common. Reads the task records only."""

    def stop(self, goal, task, reason):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "stopped", reason)

    def test_an_owner_stop_holds_a_disjoint_later_task(self):
        goal = self.approved(2)
        self.stop(goal, "T-01", "owner")
        self.assertIsNone(gr.next_queued(self.root, goal))
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (False, ("owner", "T-01", "stopped", "owner")))
        self.assertIs(gr.stack_base_task(self.root, goal, "T-02"), False)

    def test_a_signal_stop_frees_a_disjoint_later_task(self):
        goal = self.approved(2)
        self.stop(goal, "T-01", "signal")
        self.assertEqual(gr.next_queued(self.root, goal), "T-02")
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (True, ["T-01"]))
        self.assertIsNone(gr.stack_base_task(self.root, goal, "T-02"))

    def test_a_supervisor_stop_frees_a_disjoint_later_task(self):
        goal = self.approved(2)
        self.stop(goal, "T-01", "supervisor")
        self.assertEqual(gr.next_queued(self.root, goal), "T-02")
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (True, ["T-01"]))

    def test_a_failed_budget_frees_a_disjoint_later_task(self):
        goal = self.approved(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "budget")
        self.assertEqual(gr.next_queued(self.root, goal), "T-02")
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (True, ["T-01"]))

    def test_a_failed_task_with_tries_left_still_holds(self):
        goal = self.approved(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        self.assertIsNone(gr.next_queued(self.root, goal))
        self.assertIs(gr.stack_base_task(self.root, goal, "T-02"), False)
        self.assertEqual(gr.start_past(self.root, goal, "T-02")[0], False)

    def test_a_failed_task_with_no_try_left_is_for_good(self):
        goal = self.approved(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        path = gs.events_path(self.root, goal, "T-01")
        with open(path, "ab") as f:
            for n in (3, 4):
                f.write(goallog.make_line(n, "2026-12-14T10:00:00Z", "fix_try",
                                          {"try_n": n - 2, "result": "failed",
                                           "cause": "agent_exit_nonzero"}) + b"\n")
        self.assertIsNone(gr.next_queued(self.root, goal))  # two failed tries still hold
        with open(path, "ab") as f:
            f.write(goallog.make_line(5, "2026-12-14T10:00:00Z", "fix_try",
                                      {"try_n": 3, "result": "failed", "cause": "agent_exit_nonzero"}) + b"\n")
        self.assertEqual(gr.next_queued(self.root, goal), "T-02")  # the third one gives up
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (True, ["T-01"]))

    def overlapping_goal(self):
        goal = gs.start_goal(self.root, "Build two small pieces.", "claude-guide", 20, when=self.when,
                             now=self.clock())
        packets = gp.parse_plan(json.dumps({"tasks": [
            {"goal": "Do the first piece.", "context": [], "checks": ["Check one."],
             "size": 40, "files": ["umwayi/same.py"]},
            {"goal": "Do the second piece.", "context": [], "checks": ["Check two."],
             "size": 40, "files": ["umwayi/same.py"]}]}).encode())
        gs.record_plan(self.root, goal, packets, "claude-guide", when=self.when, now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                        model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500,
                        when=self.when, now=self.clock())
        return goal

    def test_a_shared_plan_file_holds_despite_a_system_stop(self):
        goal = self.overlapping_goal()
        self.stop(goal, "T-01", "signal")
        self.assertIsNone(gr.next_queued(self.root, goal))
        self.assertEqual(gr.start_past(self.root, goal, "T-02"),
                         (False, ("overlap", "T-01", "stopped", "signal")))
        self.assertIs(gr.stack_base_task(self.root, goal, "T-02"), False)

    def test_an_unreadable_plan_holds_despite_a_system_stop(self):
        goal = self.approved(2)
        self.stop(goal, "T-01", "signal")
        path = gs.goal_dir(self.root, goal) / "T-01.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = "not-a-list"
        path.write_text(json.dumps(obj), encoding="utf-8")
        self.assertIsNone(gr.next_queued(self.root, goal))
        self.assertEqual(gr.start_past(self.root, goal, "T-02"),
                         (False, ("unreadable", "T-01", "", "")))


class Q0553Step2LoopTests(loop_all.AllCase):
    """Step 2 only (Q-0553) at loop level: a system-stopped task frees its goal's next task with one line; a task the
    owner stopped keeps its goal halted with the owner's name on the line."""

    def disjoint(self, goal):
        """Give T-02 files with nothing in common with T-01: the fake guide lists umwayi/notes.md in every task's
        files, which rightly counts as a shared plan file."""
        path = gs.goal_dir(self.root, goal) / "T-02.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = ["umwayi/piece2.py"]
        path.write_text(json.dumps(obj), encoding="utf-8")

    def test_a_signal_stopped_goal_starts_its_next_task_and_says_so(self):
        goal = self.g_ready(2)
        self.disjoint(goal)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "stopped", "signal")
        self.assertEqual(self.loop_all(), 2)
        self.assertEqual(self.started, [(goal, "T-02")])
        self.assertTrue(any(f"task T-02 starts past task T-01 (stopped signal)" in line for line in self.out),
                        self.out)
        self.assertTrue(any("do not overlap" in line for line in self.out), self.out)

    def test_an_owner_stopped_goal_stays_halted_and_names_the_owner_stop(self):
        goal = self.g_ready(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "stopped", "owner")
        self.assertEqual(self.loop_all(), 2)
        self.assertEqual(self.started, [])
        self.assertIn(f"only halted goals remain ({goal})", self.text())
        self.assertIn(f"The owner stopped task T-01.", self.text())
        self.assertIn(f"goal {goal} is halted", self.text())

    def test_a_failed_task_with_tries_left_still_halts_its_goal(self):
        goal = self.g_ready(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        self.assertEqual(self.loop_all(), 2)
        self.assertEqual(self.started, [])
        self.assertIn("waits behind task T-01 (failed builder)", self.text())

    def test_a_needs_owner_ask_still_holds_a_disjoint_later_task(self):
        goal = self.g_ready(2)
        self.disjoint(goal)
        self.move(goal, "T-01", "needs owner", "ask")
        self.assertEqual(self.loop_all(passes=3), 0)
        self.assertEqual(self.started, [])
        self.assertEqual(self.states(goal), ["needs owner", "queued"])
        self.assertIn(f"Handled, no action for you: goal {goal} task T-01 needs goal creation (reason ask): gap row Q-", self.text())
        self.assertIn(f"Nothing more of goal {goal} starts until that row is built and merged.", self.text())  # G-0547

    def test_a_shared_file_keeps_a_system_stopped_goal_halted(self):
        goal = self.g_ready(2)
        path = gs.goal_dir(self.root, goal) / "T-02.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = ["umwayi/piece1.py", "umwayi/notes.md"]
        path.write_text(json.dumps(obj), encoding="utf-8")
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "stopped", "signal")
        self.assertEqual(self.loop_all(), 2)
        self.assertEqual(self.started, [])
        self.assertIn("shares a plan file with task T-01 (stopped signal)", self.text())

    def test_a_single_goal_loop_starts_past_a_signal_stop(self):
        goal = self.g_ready(2)
        self.disjoint(goal)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "stopped", "signal")
        self.assertEqual(self.loop(goal, passes=3), 2)
        self.assertEqual(self.started, [(goal, "T-02")])


from umwayi import goalloop, goalstate as gs


from tests.goal import runsupport as rs


from tests.goal import test_goal_loop_conflict as conflict


class MainMergePairRecordsTests(unittest.TestCase):
    """Muse try 6, step 8 (Q-0477, 2026-12-15), records: the one merge of main is per pair of head and tip of
    main, not per head. A record without a tip still stops every pair; a record of another tip does not."""

    HEAD = "c" * 40
    OTHER = "d" * 40
    M1 = "a" * 40
    M2 = "b" * 40

    def log(self, *events):
        tmp = tempfile.mkdtemp()
        path = gs.events_path(tmp, "G-0001", "T-01")
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = goallog.Writer(path, lambda: 1700000000).open()
        for kind, data in events:
            writer.append(kind, data)
        return tmp

    def tried(self, head, main=None):
        data = {"result": "try", "pr": 7, "head": head}
        if main is not None:
            data["main"] = main
        return ("main_merge", data)

    def ctx(self, root):
        import types

        return types.SimpleNamespace(root=root, now=1700000000)

    def test_the_same_pair_still_blocks(self):
        root = self.log(self.tried(self.HEAD, self.M1))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", "T-01", self.HEAD, self.M1), ["try"])

    def test_a_moved_main_is_a_new_pair(self):
        root = self.log(self.tried(self.HEAD, self.M1))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", "T-01", self.HEAD, self.M2), [])

    def test_a_record_without_a_tip_stops_every_pair(self):
        root = self.log(self.tried(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", "T-01", self.HEAD, self.M2), ["try"])

    def test_head_scoped_reads_are_unchanged(self):
        root = self.log(self.tried(self.HEAD, self.M1))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", "T-01", self.HEAD), ["try"])
        self.assertEqual(goalloop._merge_done(self.ctx(root), "G-0001", "T-01", self.HEAD), ["try"])

    def test_a_pushed_pair_does_not_block_the_next_tip(self):
        root = self.log(("main_merge", {"result": "pushed", "pr": 7, "head": self.HEAD, "main": self.M1}))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", "T-01", self.HEAD, self.M1), ["pushed"])
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", "T-01", self.HEAD, self.M2), [])

    def test_a_bad_tip_is_not_a_record(self):
        with self.assertRaises(ValueError):
            goallog.make_line(1, "2026-12-15T00:00:00Z", goallog.MAIN_MERGE_KIND,
                              {"result": "try", "pr": 7, "head": self.HEAD, "main": "nope"})

    def test_the_cap_counts_only_today_tries_of_the_pull_request(self):
        old = self.log(self.tried(self.HEAD, self.M1))
        import time

        now = int(time.time())
        path = gs.events_path(old, "G-0001", "T-01")
        writer = goallog.Writer(path, lambda: now).open()
        for head in (self.HEAD, self.OTHER, "e" * 40):
            writer.append(goallog.MAIN_MERGE_KIND, {"result": "try", "pr": 7, "head": head, "main": self.M1})
        writer.append(goallog.MAIN_MERGE_KIND, {"result": "asked", "pr": 7, "head": self.HEAD, "main": self.M1})
        writer.append(goallog.MAIN_MERGE_KIND, {"result": "try", "pr": 8, "head": self.HEAD, "main": self.M1})
        import types

        ctx = types.SimpleNamespace(root=old, now=now)
        self.assertEqual(goalloop._merge_tries_today(ctx, "G-0001", "T-01", 7), 3)
        self.assertEqual(goalloop.MAIN_MERGE_MAX, 3)

    def test_origin_main_tip_is_none_outside_a_repo(self):
        from umwayi import goalgit as gg

        self.assertIsNone(gg.origin_main_tip(tempfile.mkdtemp()))


class MainMergePerPairLoopTests(conflict.Case):
    """Muse try 6, step 8 (Q-0477, 2026-12-15), loop: when main has moved since the last try, a new merge of
    main may run through the same merge tool and fix try, at most three times per pull request and day."""

    ours = "first, changed by the task\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first, changed by main\nlast\n"}

    def move_main_again(self, text):
        other = self.root.parent / "other"
        self.write(other, "lines.txt", text)
        rs.git(other, "add", "lines.txt")
        rs.git(other, "-c", "user.name=other", "-c", "user.email=o@example.invalid", "-c", "commit.gpgsign=false",
               "commit", "-q", "-m", "main moves again")
        rs.git(other, "push", "-q", "origin", "main")
        return rs.git(other, "rev-parse", "HEAD")

    def text(self):
        return "\n".join(self.out) + "\n" + "\n".join(self.err)

    def test_a_moved_main_runs_a_new_merge_after_an_unfinished_try(self):
        goalloop._merge_record(self.ctx(), self.goal, "T-01", "try", conflict.PR, self.head, self.main)
        main2 = self.move_main_again("first, changed by main again\nlast\n")
        self.assertNotEqual(main2, self.main)
        self.assertEqual(self.loop(passes=1, helpers=1), 0, self.err)
        self.assertEqual(self.order, ["tool"])  # the merge tool ran again: no such run without the step
        pairs = [(r, m) for r, m, _at in goalloop._merge_entries(self.ctx(), self.goal, "T-01", self.head)]
        self.assertIn(("try", main2), pairs)

    def test_the_same_tip_of_main_asks_instead_of_a_new_try(self):
        goalloop._merge_record(self.ctx(), self.goal, "T-01", "try", conflict.PR, self.head, self.main)
        self.assertEqual(self.loop(passes=1, helpers=0), 0, self.err)
        self.assertEqual(self.order, [])
        self.assertEqual(len(self.rows()), 1)

    def test_a_record_without_a_tip_stops_every_pair_and_fetches_nothing(self):
        goalloop._merge_record(self.ctx(), self.goal, "T-01", "try", conflict.PR, self.head)
        main2 = self.move_main_again("first, changed by main again\nlast\n")
        self.assertNotEqual(main2, self.main)
        before = rs.git(self.root, "rev-parse", "refs/remotes/origin/main")
        self.assertEqual(self.loop(passes=1, helpers=0), 0, self.err)
        self.assertEqual(self.order, [])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(rs.git(self.root, "rev-parse", "refs/remotes/origin/main"), before)

    def test_three_tries_in_a_day_stop_a_fourth(self):
        for head in ("d" * 40, "e" * 40, "f" * 40):
            goalloop._merge_record(self.ctx(), self.goal, "T-01", "try", conflict.PR, head, self.main)
        self.assertEqual(self.loop(passes=1, helpers=0), 0, self.err)
        self.assertEqual(self.order, [])
        self.assertEqual(self.rows(), [])
        self.assertIn("3 main merge tries today", self.text())


class Q0506Tests(unittest.TestCase):
    """Step 11 only (Q-0506, 2026-12-15): follow ups of the panel's logging.

    The head of a pull request is read once per pull request and pass; a failed write of a merge ask is said with
    its reason; an exception in the panel's work names its type and the pull request and the next pull request is
    still looked at, with no traceback in the owner's log; a head that keeps moving is asked at most three times per
    pull request and day.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        self.out = []
        self.calls = []
        self.heads = {}
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        for asked in (mock.patch.object(shadow, "ci_running", lambda root, number: False),
                      mock.patch.object(panelstep, "_gh_head", self.counted_head),
                      mock.patch.object(shadow, "platforms_of", lambda root, names: [table.get(n) for n in names])):
            asked.start()
            self.addCleanup(asked.stop)

    def counted_head(self, root, number):
        self.calls.append(number)
        return self.heads.get(number, "a" * 40)

    def driver(self, **kw):
        args = dict(out=self.out.append, today=lambda: "2026-12-15", environ={})
        args.update(kw)
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        return driver.Driver(project, self.home, 400, **args)

    def state(self, tasks, pulls):
        return rootstate.RootState(False, 0, (), dict(tasks), (), dict(pulls))

    def review_state(self):
        return self.state({("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "in review"},
                          {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 8})

    def seagoing(self):
        from umwayi import goalstate as gs
        go = mock.patch.object(gs, "builder_of", return_value="b")
        go.start()
        self.addCleanup(go.stop)

    def write_rows(self, rows):
        (self.home / driver.SHADOW_FILE).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    def keep_accepts(self, number, head):
        roles = panel.Roles("b", ("claude-j1", "muse-j2"), False)
        first = panel.Verdict("accept", ("ok",), "Fine.")
        second = panel.Verdict("accept", ("ok",), "Fine.")
        self.assertTrue(shadow.keep_vote(self.home / shadow.VOTES, number, head, "b" * 16, roles, first,
                                         second, 1))

    def go(self, merge, **kw):
        self.seagoing()
        d = self.driver(**kw)
        with mock.patch.object(rootstate, "read", return_value=self.review_state()):
            return d.merge_judged(merge=merge)

    def refuse(self, root, number, *a, **kw):
        return panelstep.REFUSED, "guard_list"

    def test_the_head_is_read_once_per_pull_request_and_pass(self):
        self.write_rows([_row(7), _row(8)])
        self.keep_accepts(7, "a" * 40)
        self.keep_accepts(8, "a" * 40)
        asked = []
        merge = lambda root, number, *a, **kw: asked.append(number) or (panelstep.REFUSED, "guard_list")
        self.assertEqual(self.go(merge), 1)  # one pull request asked per pass: 7
        self.assertEqual((asked, self.calls), ([7], [7]))
        del self.calls[:]
        self.assertEqual(self.go(merge), 1)  # 7 refused at h1: 8 is asked
        self.assertEqual((asked, self.calls), ([7, 8], [7, 8]))

    def test_a_failed_write_of_a_merge_ask_is_said_with_its_reason(self):
        self.write_rows([_row(7)])
        with mock.patch("umwayi.fsutil.atomic_write", side_effect=OSError("disk full")):
            self.assertEqual(self.go(self.refuse), 1)
        lines = [line for line in self.out if "merge-asked.json" in line]
        self.assertTrue(any("disk full" in line for line in lines), self.out)
        self.assertNotIn("Traceback", "\n".join(self.out))

    def test_an_exception_names_its_type_and_pull_request_and_moves_on(self):
        self.write_rows([_row(7), _row(8)])
        asked = []

        def merge(root, number, *a, **kw):
            if number == 7:
                raise RuntimeError("boom")
            asked.append(number)
            return panelstep.REFUSED, "guard_list"

        self.assertEqual(self.go(merge), 1)
        self.assertEqual(asked, [8])  # 7 exploded: 8 was still asked
        self.assertTrue(any("#7" in line and "RuntimeError" in line for line in self.out), self.out)
        self.assertNotIn("Traceback", "\n".join(self.out))
        asked_file = json.loads((self.home / driver.MERGE_ASKED).read_text(encoding="utf-8"))
        self.assertEqual(asked_file["8"], "a" * 40)

    def test_a_head_that_keeps_moving_is_asked_at_most_three_times_a_day(self):
        self.write_rows([_row(7)])
        asked = []
        merge = lambda root, number, *a, **kw: asked.append(number) or (panelstep.REFUSED, "guard_list")
        for head in ("b" * 40, "c" * 40, "d" * 40):
            self.heads[7] = head
            self.assertEqual(self.go(merge), 1)
        self.assertEqual(asked, [7, 7, 7])
        counts = json.loads((self.home / driver.MERGE_ASK_COUNTS).read_text(encoding="utf-8"))
        self.assertEqual(counts, {"7": {"day": "2026-12-15", "count": 3}})
        self.heads[7] = "e" * 40  # a new head, but the day's asks are spent
        self.assertEqual(self.go(merge), 0)
        self.assertEqual(asked, [7, 7, 7])
        self.assertTrue(any("#7" in line and "3 times today" in line for line in self.out), self.out)

    def test_tomorrow_asks_again(self):
        self.write_rows([_row(7)])
        (self.home / driver.MERGE_ASK_COUNTS).write_text(
            json.dumps({"7": {"day": "2026-12-15", "count": 3}}), encoding="utf-8")
        asked = []
        merge = lambda root, number, *a, **kw: asked.append(number) or (panelstep.REFUSED, "guard_list")
        self.assertEqual(self.go(merge, today=lambda: "2026-12-16"), 1)
        self.assertEqual(asked, [7])
        counts = json.loads((self.home / driver.MERGE_ASK_COUNTS).read_text(encoding="utf-8"))
        self.assertEqual(counts, {"7": {"day": "2026-12-16", "count": 1}})

    def test_panel_work_passes_over_a_capped_pull_request(self):
        self.write_rows([_row(7)])
        (self.home / driver.MERGE_ASKED).write_text(
            json.dumps({"7": "d" * 40, "7:why": "guard_list"}), encoding="utf-8")
        (self.home / driver.MERGE_ASK_COUNTS).write_text(
            json.dumps({"7": {"day": "2026-12-15", "count": 3}}), encoding="utf-8")
        self.heads[7] = "e" * 40  # a new head, but the day's asks are spent
        self.seagoing()
        d = self.driver()
        only_seven = self.state({("G-0001", "T-01"): "in review"}, {("G-0001", "T-01"): 7})
        with mock.patch.object(rootstate, "read", return_value=only_seven):
            self.assertFalse(d.panel_work())
        (self.home / driver.MERGE_ASK_COUNTS).write_text(
            json.dumps({"7": {"day": "2026-12-15", "count": 2}}), encoding="utf-8")
        with mock.patch.object(rootstate, "read", return_value=only_seven):
            self.assertTrue(d.panel_work())

    def test_an_exception_in_the_outside_lane_moves_on(self):
        root = self.home / "root"
        root.mkdir(parents=True, exist_ok=True)
        (root / "autonomy.yaml").write_text("merge_outside_prs: true\n", encoding="utf-8")
        self.write_rows([{"pr": 9, "class": "docs", "panel": "merge", "outside": True, "would_merge": True,
                          "builder": "someone", "owner_merged": False, "fixed_later": False, "match": False},
                         {"pr": 10, "class": "docs", "panel": "merge", "outside": True, "would_merge": True,
                          "builder": "someone", "owner_merged": False, "fixed_later": False, "match": False}])
        asked = []

        def merge(root, number, *a, **kw):
            if number == 9:
                raise ValueError("bad facts")
            asked.append(number)
            return panelstep.REFUSED, "guard_list"

        d = self.driver()
        with mock.patch.object(rootstate, "read", return_value=self.state({}, {})):
            self.assertEqual(d.merge_outside(merge=merge, head_of=lambda root, number: "h1"), 1)
        self.assertEqual(asked, [10])  # 9 exploded: 10 was still asked
        self.assertTrue(any("#9" in line and "ValueError" in line for line in self.out), self.out)
        self.assertNotIn("Traceback", "\n".join(self.out))


class Q0590PlanOwnerReasonTests(goalsupport.GoalCase):
    """Step 12 only (Q-0590): every path in deploy/panelstep.py that sends a plan to the owner names one fixed
    reason word and one plain sentence, in the driver's log, the logbook entry and the message the owner sees.
    G-0211 and G-0214 went to the owner with the bare line and no reason; only G-0221 named one."""

    def setUp(self):
        super().setUp()
        self.said, self.posts = [], []
        self.shadow = self.root.parent / "panel-shadow.jsonl"
        judges = mock.patch.object(shadow, "judges_for",
                                   return_value=panel.Roles("guide", ("j1", "j2")))
        judges.start()
        self.addCleanup(judges.stop)

    def scripted(self, answers):
        def run(root, agent, prompt):
            nonce = prompt.rsplit("Nonce: ", 1)[1].split("\n")[0].strip()
            return answers[agent].pop(0)(nonce)
        return run

    def vote(self, goal, answers, **kw):
        args = dict(run=self.scripted(answers), when=self.when, out=self.said.append, seed="ab" * 8,
                    shadow_file=str(self.shadow), auto=False, environ={"NTFY_TOPIC": "t" * 20},
                    post=lambda u, d, h: self.posts.append(d.decode()) or 200)
        args.update(kw)
        return panelstep.plan(self.root, goal, "guide", ["guide", "j1", "j2"], **args)

    def goal_with_files(self, files):
        goal = self.started()
        body = json.dumps({"tasks": [{"goal": "Do the numbered piece of work number 1 now.", "context": [],
                                      "checks": ["Check 1 of the piece can be answered pass or fail."], "size": 40,
                                      "files": list(files)}]}).encode("utf-8")
        gs.record_plan(self.root, goal, gp.parse_plan(body), "claude-guide", when=self.when, now=self.clock())
        return goal

    def logbook_text(self):
        path = self.root / "LOGBOOK.md"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def test_the_reason_words_are_fixed(self):
        self.assertEqual(tuple(panelstep.PLAN_OWNER_REASONS),
                         ("shadow_not_enough", "approve_refused", "needs_person", "gate_asks", "judges_split",
                          "judge_silent", "judges_refuse"))

    def test_a_never_file_names_the_never_word_in_all_three_places(self):
        goal = self.goal_with_files(["umwayi/budget.py"])
        answers = {"j1": [accept], "j2": [accept]}
        self.assertEqual(self.vote(goal, answers, auto=True), "owner")
        line = self.said[-1]
        self.assertIn("(budget)", line)
        self.assertIn("names a file only the owner decides", line)
        self.assertEqual(len(self.posts), 1)
        self.assertIn("(budget)", self.posts[0])
        self.assertIn("owner (budget)", self.logbook_text())

    def test_too_few_shadow_rows_wait_with_their_word(self):
        goal = self.planned()
        answers = {"j1": [accept], "j2": [accept]}
        self.assertEqual(self.vote(goal, answers, auto=True), "approve")
        self.assertIn("(shadow_not_enough)", self.said[-1])
        self.assertIn("(shadow_not_enough)", self.posts[-1])
        self.assertIn("approve (shadow_not_enough)", self.logbook_text())

    def test_a_refused_approval_waits_with_its_word(self):
        goal = self.planned()
        answers = {"j1": [accept], "j2": [accept]}
        self.assertEqual(self.vote(goal, answers, auto=True, needed=0, approve=lambda *a, **k: False),
                         "approve")
        self.assertIn("(approve_refused)", self.said[-1])
        self.assertIn("(approve_refused)", self.posts[-1])
        self.assertIn("approve (approve_refused)", self.logbook_text())

    def test_a_gate_yes_still_needs_a_person_and_says_so(self):
        (self.root / "rules.yaml").write_text(
            "rules:\n  - id: panel_approve-any\n    title: the panel may\n    text: Allowed.\n    verdict: yes\n"
            "    matchers:\n      type: panel_approve\n", encoding="utf-8")
        goal = self.planned()
        answers = {"j1": [accept], "j2": [accept]}
        self.assertEqual(self.vote(goal, answers), "approve")
        self.assertIn("(needs_person)", self.said[-1])
        self.assertIn("A person runs: umwayi goal approve", self.said[-1])
        self.assertIn("(needs_person)", self.posts[-1])
        self.assertIn("approve (needs_person)", self.logbook_text())

    def test_two_accepts_without_a_yes_rule_name_the_gate(self):
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        goal = self.planned()
        answers = {"j1": [accept], "j2": [accept]}
        self.assertEqual(self.vote(goal, answers), "owner")
        self.assertIn("(gate_asks)", self.said[-1])
        self.assertIn("(gate_asks)", self.posts[-1])
        self.assertIn("owner (gate_asks)", self.logbook_text())

    def test_a_split_names_the_split_and_its_codes(self):
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        goal = self.planned()
        answers = {"j1": [accept, accept], "j2": [reject, reject]}
        self.assertEqual(self.vote(goal, answers), "owner")
        self.assertIn("(judges_split)", self.said[-1])
        self.assertIn("unsafe", self.said[-1])
        self.assertIn("(judges_split)", self.posts[-1])
        self.assertIn("owner (judges_split)", self.logbook_text())

    def test_a_silent_judge_is_named(self):
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        goal = self.planned()
        answers = {"j1": [accept] * 3, "j2": [lambda nonce: ""] * 3}  # G-0440: only no text at all is silent
        self.assertIn(self.vote(goal, answers), ("owner", "wait"))  # G-0437: a silent judge never counts; with no reserve the vote waits
        self.assertIn("(judge_silent)", self.said[-1])
        self.assertIn("j2", self.said[-1])
        self.assertIn("(judge_silent)", self.posts[-1])
        self.assertIn("owner (judge_silent)", self.logbook_text())

    def test_two_rejects_name_the_refusal(self):
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        goal = self.planned()
        answers = {"j1": [reject], "j2": [reject]}
        self.assertEqual(self.vote(goal, answers), "refuse")
        self.assertIn("(judges_refuse)", self.said[-1])
        self.assertIn("(judges_refuse)", self.posts[-1])
        self.assertIn("refuse (judges_refuse)", self.logbook_text())

    def approved_vote(self, goal, **kw):
        args = dict(shadow_file=str(self.shadow), out=self.said.append, needed=0,
                    environ={"NTFY_TOPIC": "t" * 20},
                    post=lambda u, d, h: self.posts.append(d.decode()) or 200)
        args.update(kw)
        return panelstep.approve_voted(self.root, goal, **args)

    def test_a_retried_approval_names_its_word_when_it_still_waits(self):
        goal = self.goal_with_files(["umwayi/budget.py"])
        self.assertEqual(self.approved_vote(goal, needed=20), "approve")
        self.assertIn("(budget)", self.said[-1])
        self.assertIn("(budget)", self.posts[-1])
        self.assertIn("Panel plan wait for goal", self.logbook_text())
        goal = self.planned()
        self.assertEqual(self.approved_vote(goal, needed=20), "approve")
        self.assertIn("(shadow_not_enough)", self.said[-1])
        self.assertEqual(self.approved_vote(goal, approve=lambda *a, **k: False), "approve")
        self.assertIn("(approve_refused)", self.said[-1])
        self.assertIn("(approve_refused)", self.posts[-1])


import contextlib


import os


from tests.goal import cmdsupport as cs


from umwayi import goal as gl


from umwayi import taskqueue


class Q0554Step3Tests(loop_all.AllCase):
    """Step 3 only (Q-0554, 2026-12-15): when a pass ends with no task started and no pull request open, the plan
    lane starts goals from the next open queue task rows until three plans or goals with a runnable task exist.
    Only rows of the module the root's main-goal.md names when it names one; every plan spends the recorded plan
    budget through the same `goal next`, so no budget number changes."""

    def run_plans(self, goal, passes, scripts, lane=None):
        c = self.ctx(scripts)
        with contextlib.ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            if lane is not None:
                stack.enter_context(mock.patch.dict(os.environ, {goalloop.LANE_ENV: lane}))
            return goalloop.run_loop(c, goal, 1, passes, self.nap)

    def add_row(self, title, rec=""):
        return taskqueue.add(self.root, "task", title, rec, self.when)

    def waiting_plans(self):
        return [g for g in gs.list_goals(self.root)
                if (lambda r: r["plan"] is not None and r["plan"]["answer"] is None
                    and not r["approved"] and not r["stopped"])(gs.read_goal(self.root, g))]

    def test_max_ready_plans_defaults_to_three(self):
        self.assertEqual(goalloop.MAX_READY_PLANS, 3)
        self.assertEqual(goalloop._max_ready_plans({}), 3)
        self.assertEqual(goalloop._max_ready_plans({"UMWAYI_MAX_READY_PLANS": "2"}), 2)
        self.assertEqual(goalloop._max_ready_plans({"UMWAYI_MAX_READY_PLANS": "none"}), 3)
        self.assertEqual(goalloop._max_ready_plans({"UMWAYI_MAX_READY_PLANS": "0"}), 3)

    def test_main_module_reads_the_heading(self):
        self.assertIsNone(gl._main_module(self.root))
        (self.root / "main-goal.md").write_text("## Current module\n\nShadow mode\n", encoding="utf-8")
        self.assertEqual(gl._main_module(self.root), "Shadow mode")
        (self.root / "main-goal.md").write_text("# Main goal\n\nNo module here.\n", encoding="utf-8")
        self.assertIsNone(gl._main_module(self.root))
        (self.root / "main-goal.md").write_text("# Main goal\n\n## Current module\n", encoding="utf-8")
        self.assertIsNone(gl._main_module(self.root))
        (self.root / "main-goal.md").write_text(
            "# Main goal\n\n## current MODULE\n\n\nShadow mode\n\n## Next part\n\nOther\n", encoding="utf-8")
        self.assertEqual(gl._main_module(self.root), "Shadow mode")
        (self.root / "main-goal.md").write_text(
            "# Main goal\n\n## Current module\n\n## Next part\n\nOther\n", encoding="utf-8")
        self.assertIsNone(gl._main_module(self.root))
        (self.root / "main-goal.md").write_text(
            "# Main goal\n\nModule: deploy\n", encoding="utf-8")
        self.assertIsNone(gl._main_module(self.root))

    def test_row_of_module_marks_by_first_word_or_whole_name(self):
        marked = self.add_row("Shadow: a", "")
        self.assertTrue(gl._row_of_module(marked, "Shadow mode"))
        loud = self.add_row("SHADOW: c", "")
        self.assertTrue(gl._row_of_module(loud, "Shadow mode"))
        named = self.add_row("a row that says shadow mode in its text", "")
        self.assertTrue(gl._row_of_module(named, "Shadow mode"))
        rec = self.add_row("Some other work", "it helps shadow mode along")
        self.assertTrue(gl._row_of_module(rec, "Shadow mode"))
        other = self.add_row("Budget: b", "")
        self.assertFalse(gl._row_of_module(other, "Shadow mode"))
        passing = self.add_row("A row about a shadow that passes", "")
        self.assertFalse(gl._row_of_module(passing, "Shadow mode"))

    def test_next_row_says_the_module_name_count_and_mark(self):
        (self.root / "main-goal.md").write_text("## Current module\n\nShadow mode\n", encoding="utf-8")
        self.add_row("Budget: b", "")
        self.add_row("Shadow: a", "")
        row = gl._next_row(self.ctx())
        self.assertIsNotNone(row)
        self.assertTrue(row.title.startswith("Shadow:"))
        self.assertTrue(any("1 open queue row(s) are not of module Shadow mode" in line
                            and 'title starts with "Shadow:"' in line for line in self.out),
                        self.out)

    def test_ready_counts_waiting_plans_and_runnable_goals(self):
        goal = self.g_ready(1)
        c = self.ctx()
        self.assertEqual((goalloop._waiting_plan_count(c), goalloop._runnable_goal_count(c),
                          goalloop._ready_total(c)), (0, 1, 1))
        self.move(goal, "T-01", "needs owner", "ask")
        self.assertEqual((goalloop._waiting_plan_count(c), goalloop._runnable_goal_count(c),
                          goalloop._ready_total(c)), (0, 0, 0))

    def idle_goal(self):
        goal = self.g_ready(1)
        self.to_review(goal, "T-01")
        self.publishing = False
        return goal

    def plan_scripts(self, n):
        # G-0689a (R2-23): the idle goal in review holds umwayi/piece1.py; a plan that lists it is asked for twice and uses up a script.
        # The plans here list a committed folder of their own.
        if not (self.root / "umwayi" / "zoneP").exists():
            (self.root / "umwayi" / "zoneP").mkdir(parents=True)
            (self.root / "umwayi" / "zoneP" / "notes.md").write_text("notes\n", encoding="utf-8")
            rs.git(self.root, "add", "umwayi/zoneP")
            rs.git(self.root, "commit", "-q", "-m", "zone P")
        return [{"steps": [cs.plan_line(1, folder="umwayi/zoneP")], "spend": 5} for _ in range(n)]

    def test_plan_lane_starts_three_goals_from_three_rows(self):
        goal = self.idle_goal()
        ids = [self.add_row(title, "in deploy/driver.py").id for title in
               ("Fix the deploy slice start", "Tune the deploy lane waits", "Watch the deploy slice end")]
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 3)
        self.assertEqual(len(self.waiting_plans()), 3)
        texts = [gs.read_goal(self.root, g)["text"] for g in new]
        self.assertTrue(any(ids[0] in t for t in texts), texts)
        self.assertTrue(any(ids[2] in t for t in texts), texts)

    def test_stops_at_three_with_five_rows(self):
        goal = self.idle_goal()
        ids = [self.add_row(f"Small piece of work number {i}", "in deploy/driver.py").id for i in range(5)]
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 3)
        self.assertEqual(len(self.waiting_plans()), 3)
        open_ids = [r.id for r in taskqueue.open_tasks(self.root)]
        self.assertIn(ids[-1], open_ids)

    def test_an_open_pull_request_stops_extra_plans_but_keeps_one(self):
        goal = self.idle_goal()
        for i in range(3):
            self.add_row(f"Small piece of work number {i}", "in deploy/driver.py")
        self.open_prs = [7]
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 1)
        self.assertEqual(len(self.waiting_plans()), 1)

    def test_module_heading_scopes_the_rows(self):
        goal = self.idle_goal()
        (self.root / "main-goal.md").write_text("## Current module\n\nShadow mode\n", encoding="utf-8")
        self.add_row("Shadow: a", "in deploy/driver.py")
        self.add_row("a row that says shadow mode in its text", "in deploy/driver.py")
        skipped_id = self.add_row("Budget: b", "in umwayi/goalloop.py").id
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 2)
        texts = [gs.read_goal(self.root, g)["text"] for g in new]
        self.assertTrue(all(skipped_id not in t for t in texts), texts)
        self.assertTrue(any("no open queue task row of module Shadow mode is left to plan" in line
                            and 'title starts with "Shadow:"' in line for line in self.out),
                        self.out)

    def test_without_a_module_line_the_oldest_rows_are_planned(self):
        goal = self.idle_goal()
        first = self.add_row("First piece of work", "in deploy/driver.py").id
        second = self.add_row("Second piece of work", "in deploy/driver.py").id
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(2), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 2)
        texts = [gs.read_goal(self.root, g)["text"] for g in new]
        self.assertTrue(any(first in t for t in texts), texts)
        self.assertTrue(any(second in t for t in texts), texts)

    def test_a_queued_task_counts_so_two_plans_are_enough(self):
        goal = self.g_ready(1)  # T-01 stays queued: the goal already has a runnable task
        self.publishing = False
        for i in range(3):
            self.add_row(f"Small piece of work number {i}", "in deploy/driver.py")
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 2)
        self.assertEqual(len(self.waiting_plans()), 2)

    def test_an_approved_goal_with_queued_tasks_holds_its_share(self):
        goal = self.idle_goal()
        for i in range(4):
            self.add_row(f"Small piece of work number {i}", "in deploy/driver.py")
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        planned = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(planned), 3)
        self.assertEqual(self.call("approve", planned[0], builder="claude-build", tester="kiro-test",
                                   model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100), 0, self.err)
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(2), lane="plan"), 0, self.err)
        self.assertEqual([g for g in gs.list_goals(self.root) if g != goal], planned)

    def test_a_refused_plan_stops_the_fill_and_is_said_once(self):
        goal = self.idle_goal()
        for i in range(3):
            self.add_row(f"Small piece of work number {i}", "in deploy/driver.py")
        scripts = [self.plan_scripts(1)[0], {"steps": [], "spend": 1, "exit": 2}]
        # G-0716n (Q-1687): three rounds again. No waiting plan shares a file with the rows, but a refused plan backs the lane off (plan_misses), so the guide is not asked in rounds 2 and 3
        self.assertEqual(self.run_plans(goalloop.ALL, 3, scripts, lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 2)
        said = [line for line in self.out + self.err if line.startswith("Loop: no plan was made.")]
        self.assertEqual(len(said), 1, self.out + self.err)


class Q0554RepairOwnerWaitTests(loop_all.AllCase):
    """Repair of step 3 (2026-12-15): a plan the panel sent to the owner no longer counts as the kept plan and no
    longer stops the planning, so the lane keeps filling up to the ready count while the owner is asked. A plan that
    still waits for the panel still holds the lane; queued tasks behind an owner stop count nothing; at most
    MAX_OWNER_PLANS owner-waiting plans may exist; only rows of the current module are planned; with a pull request
    open the keep still makes its one plan and the fill still stops."""

    def setUp(self):
        super().setUp()
        from umwayi import roundloop  # G-0652: a row's next round waits ROUND_WAIT_S after a refusal; these tests refuse at once on purpose
        wait = mock.patch.object(roundloop, "ROUND_WAIT_S", 0)
        wait.start()
        self.addCleanup(wait.stop)

    def run_plans(self, goal, passes, scripts, lane=None):
        c = self.ctx(scripts)
        with contextlib.ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            if lane is not None:
                stack.enter_context(mock.patch.dict(os.environ, {goalloop.LANE_ENV: lane}))
            return goalloop.run_loop(c, goal, 1, passes, self.nap)

    def add_row(self, title, rec=""):
        return taskqueue.add(self.root, "task", title, rec, self.when)

    def send_to_owner(self, goal, result="owner", why="gate_asks"):
        logbook.append(self.root, panel.vote_entry(self.when, f"the plan of goal {goal}",
                                                   panel.Roles("guide", ("j1", "j2")), None, None, 1,
                                                   f"{result} ({why})"))

    def shadow_module(self):
        (self.root / "main-goal.md").write_text("## Current module\n\nShadow mode\n", encoding="utf-8")

    def plan_scripts(self, n):
        return [{"steps": [cs.plan_line(1)], "spend": 5} for _ in range(n)]

    def test_owner_sent_plan_does_not_stop_planning_while_every_goal_halts(self):
        goal = self.g_ready(2)
        self.move(goal, "T-01", "stopped", "owner")
        waiting = self.g_start(1)
        self.send_to_owner(waiting)
        self.shadow_module()
        for i in range(6):
            self.add_row(f"Shadow: piece of work number {i}", "in deploy/driver.py")
        self.assertEqual(self.run_plans(goalloop.ALL, 1, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g not in (goal, waiting)]
        self.assertEqual(len(new), 3)
        self.assertIn(waiting, goalloop._owner_waiting_goals(self.ctx()))

    def test_a_vote_entry_of_the_older_form_is_read_as_sent_to_the_owner(self):
        # the real case of 2026-12-15: the plan of G-0241 was sent to the owner before step 12 added the reason
        # word, so its entry ends "result owner" with nothing after it
        waiting = self.g_start(1)
        logbook.append(self.root, panel.vote_entry(self.when, f"the plan of goal {waiting}",
                                                   panel.Roles("guide", ("j1", "j2")), None, None, 2, "owner"))
        self.assertIn(waiting, goalloop._owner_waiting_goals(self.ctx()))
        self.assertFalse(goalloop._plan_waits(self.ctx()))

    def test_a_refused_plan_vote_is_not_read_as_sent_to_the_owner(self):
        waiting = self.g_start(1)
        logbook.append(self.root, panel.vote_entry(self.when, f"the plan of goal {waiting}",
                                                   panel.Roles("guide", ("j1", "j2")), None, None, 1, "ownership"))
        self.assertNotIn(waiting, goalloop._owner_waiting_goals(self.ctx()))

    def test_panel_waiting_plan_still_holds_the_lane(self):
        goal = self.g_ready(1)
        waiting = self.g_start(1)  # the panel judged nothing yet, so the plan still waits for the panel
        self.shadow_module()
        self.add_row("Shadow: a piece of work in umwayi/piece1.py", "in deploy/driver.py")  # G-0715h: a waiting plan holds a row only when they share a file
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(1), lane="plan"), 0, self.err)
        self.assertEqual([g for g in gs.list_goals(self.root) if g not in (goal, waiting)], [])
        self.assertNotIn(waiting, goalloop._owner_waiting_goals(self.ctx()))
        # G-0660: in shadow mode (this test sets it) nobody reads the plans, so the lane line says the panel, not the owner
        self.assertIn("Loop: plan lane: 0 plans wait for the panel to try again (shadow mode, no owner)", self.text())
        self.assertIn("nothing was planned, held by a waiting plan.", self.text())

    def test_queued_tasks_that_may_start_count_and_tasks_behind_the_owner_do_not(self):
        goal = self.g_ready(3)
        self.move(goal, "T-03", "needs owner", "ask")
        other = self.g_ready(2)
        self.move(other, "T-01", "stopped", "owner")
        c = self.ctx()
        self.assertEqual(goalloop._queued_count(c), 2)
        self.assertEqual(goalloop._runnable_goal_count(c), 0)
        for row in taskqueue.open_tasks(self.root):  # G-0652: the `ask` wait now queues a gap row, which is planned past every cap by design; this test is about plain rows
            if "parked as" in row.title:
                taskqueue.close(self.root, row.id, self.when, reason="test")
        for i in range(4):
            self.add_row(f"Small piece of work number {i}", "in deploy/driver.py")
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        self.assertEqual(sorted(gs.list_goals(self.root)), sorted([goal, other]))

    def test_at_five_owner_waiting_plans_nothing_is_planned_and_the_line_says_so(self):
        goal = self.g_ready(1)
        sent = [self.g_start(1) for _ in range(5)]
        for s in sent:
            self.send_to_owner(s)
        self.add_row("Shadow: a piece of work", "in deploy/driver.py")
        self.assertEqual(self.run_plans(goalloop.ALL, 2, [], lane="plan"), 0, self.err)
        self.assertEqual(len(gs.list_goals(self.root)), 6)
        first = sorted(sent)[0]
        self.assertIn(f"5 plans wait for the owner (at most {goalloop.MAX_OWNER_PLANS} may wait)", self.text())
        self.assertIn(f"umwayi goal show {first}", self.text())

    def test_only_rows_of_the_module_are_planned_while_the_owner_is_asked(self):
        goal = self.g_ready(1)
        self.to_review(goal, "T-01")
        self.publishing = False
        waiting = self.g_start(1)
        self.send_to_owner(waiting)
        self.shadow_module()
        for i in range(3):
            self.add_row(f"Shadow: piece of work number {i}", "in deploy/driver.py")
        skipped = self.add_row("Budget: another piece of work", "in umwayi/goalloop.py").id
        self.assertEqual(self.run_plans(goalloop.ALL, 1, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g not in (goal, waiting)]
        self.assertEqual(len(new), 3)
        texts = [gs.read_goal(self.root, g)["text"] for g in new]
        self.assertTrue(all(skipped not in t for t in texts), texts)
        self.assertIn(skipped, [r.id for r in taskqueue.open_tasks(self.root)])

    def test_with_a_pull_request_open_the_keep_makes_one_plan_and_the_fill_stops(self):
        goal = self.g_ready(1)
        waiting = self.g_start(1)
        self.send_to_owner(waiting)
        for i in range(3):
            self.add_row(f"Small piece of work number {i}", "in deploy/driver.py")
        self.open_prs = [7]
        self.assertEqual(self.run_plans(goalloop.ALL, 2, self.plan_scripts(3), lane="plan"), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g not in (goal, waiting)]
        self.assertEqual(len(new), 1)


from tests.goal import runsupport as rs13


from tests.goal.cmdsupport import CmdCase as CmdCase13


class Q0591Step13Tests(CmdCase13):
    """Step 13 only (Q-0591, 2026-12-15): a plan refused because one task's context is over the size limit goes
    back to the planner once with the files, their sizes and the limit; a second plan that is still too large is
    refused as today; a short plan budget or an unusable second answer leaves the first refusal as it was."""

    BIG = "umwayi/big-context-file.md"
    BIG_BYTES = 250 * 1024 + 1  # shown rounded up, as 251 KB

    def body(self, context):
        return {"tasks": [{"goal": "Do the numbered piece of work number 1 now.",
                           "context": list(context),
                           "checks": ["Check number 1 of the piece can be answered pass or fail."],
                           "size": 40, "files": ["umwayi/notes.md"]}]}

    def script(self, context):
        return {"steps": [{"result": "UMWAYI-PLAN", "body": self.body(context)}], "spend": 5}

    def commit_big(self):
        (self.root / self.BIG).write_bytes(b"x" * self.BIG_BYTES)
        rs13.git(self.root, "add", self.BIG)
        rs13.git(self.root, "commit", "-q", "-m", "a big context file")

    def start(self, scripts, plan=20):
        seen, real = [], gr.planning_prompt

        def spy(*a, **k):
            seen.append(real(*a, **k))
            return seen[-1]

        with mock.patch.object(gr, "planning_prompt", spy):
            code = self.call("start", "Build the thing the owner asked for, in small safe steps.",
                             "claude-guide", plan, scripts=scripts)
        return code, seen

    def last_goal(self):
        return gs.list_goals(self.root)[-1]

    def recorded_contexts(self, goal):
        plan = json.loads((gs.goal_dir(self.root, goal) / "plan.json").read_text(encoding="utf-8"))
        return [t["context"] for t in plan["tasks"]]

    def test_an_oversize_plan_goes_back_to_the_planner_once(self):
        self.commit_big()
        code, seen = self.start([self.script([self.BIG]), self.script(["umwayi/notes.md"])])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(self.children.started(), 2)
        self.assertNotIn("too large", seen[0])
        self.assertIn("The context of task 1 is too large", seen[1])
        self.assertIn(self.BIG, seen[1])
        self.assertIn("251 KB", seen[1])
        self.assertIn("limit 200 KB", seen[1])
        self.assertIn("Split the task", seen[1])
        self.assertIn("fewer files", seen[1])
        self.assertEqual(self.recorded_contexts("G-0001"), [["umwayi/notes.md"]])
        self.assertTrue(any("too large" in line for line in self.out), self.out)

    def test_a_second_plan_that_is_still_too_large_is_refused_as_today(self):
        self.commit_big()
        code, seen = self.start([self.script([self.BIG]), self.script([self.BIG])])
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.children.started(), 2)
        g = gs.read_goal(self.root, self.last_goal())
        self.assertEqual(g["refused"], "context")
        self.assertEqual(g[gs.REFUSED_SIZE_KEY], {"task": 1, "total_kb": 251, "limit_kb": 200})
        self.assertTrue(any("still too large" in line for line in self.out), self.out)

    def test_a_short_plan_budget_starts_no_second_run(self):
        self.commit_big()
        code, seen = self.start([self.script([self.BIG])], plan=5)
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.children.started(), 1)
        self.assertNotIn("too large", seen[0])
        g = gs.read_goal(self.root, self.last_goal())
        self.assertEqual(g["refused"], "context")
        self.assertEqual(g[gs.REFUSED_SIZE_KEY], {"task": 1, "total_kb": 251, "limit_kb": 200})
        self.assertTrue(any("does not cover a second planning run" in line for line in self.out), self.out)
        self.assertTrue(any("the refusal stands" in line for line in self.out), self.out)

    def test_a_second_answer_that_is_not_usable_leaves_the_first_refusal(self):
        self.commit_big()
        unclear = {"steps": [{"result": "UMWAYI-PLAN", "nonce": "wrong", "body": self.body([self.BIG])}], "spend": 5}
        code, seen = self.start([self.script([self.BIG]), unclear])
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.children.started(), 2)
        g = gs.read_goal(self.root, self.last_goal())
        self.assertEqual(g["refused"], "context")
        self.assertEqual(g[gs.REFUSED_SIZE_KEY], {"task": 1, "total_kb": 251, "limit_kb": 200})
        self.assertTrue(any("not usable" in line and "refusal stands" in line for line in self.out), self.out)

    def test_a_context_entry_refusal_starts_no_second_run(self):
        code, seen = self.start([self.script(["umwayi/missing.md"])])
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.children.started(), 1)
        g = gs.read_goal(self.root, self.last_goal())
        self.assertEqual(g["refused"], "context")
        self.assertEqual(g[gs.REFUSED_CONTEXT_KEY], {"task": 1, "entry": 1, "why": "missing"})
        self.assertNotIn(gs.REFUSED_SIZE_KEY, g)

    def test_the_size_limit_is_not_raised(self):
        self.assertEqual(gp.MAX_CONTEXT_BYTES, 200 * 1024)

    def test_plan_size_lines_names_the_files_their_sizes_and_the_limit(self):
        sizes = {self.BIG: self.BIG_BYTES, "umwayi/notes.md": 6}
        lines = gr.plan_size_lines([{"context": [self.BIG, "umwayi/notes.md"]}], sizes.get, 1, 251, 200)
        self.assertTrue(lines[0].startswith("The context of task 1 is too large"))
        self.assertIn("Split the task", lines[0])
        self.assertIn("fewer files", lines[0])
        self.assertIn(f"- {self.BIG}: 251 KB", lines)
        self.assertIn("- umwayi/notes.md: 1 KB", lines)

    def test_plan_size_lines_is_empty_when_unreadable(self):
        self.assertEqual(gr.plan_size_lines([{}], {}.get, 1, 251, 200), [])
        self.assertEqual(gr.plan_size_lines([], {}.get, 1, 251, 200), [])
        self.assertEqual(gr.plan_size_lines([{"context": ["x"]}], lambda p: None, 1, 251, 200), [])


class Q0595Case(unittest.TestCase):
    """Harness for the slice start of step 16 (Q-0595): a fake runner with a fake `muse usage` exit."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.store = base / "vol"
        home = base / "home"
        home.mkdir()
        import types
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(home), enabled=True)
        self.calls, self.out, self.usage_envs = [], [], []
        self.usage_exit = 1
        self.usage_raise = None
        self.claude_exit = 1  # G-0304 PR 4: `claude auth status`; no API key variable signs anything in
        self.codex_exit = 1

    def fake_run(self, argv, **kw):
        self.calls.append((list(argv), kw))
        if argv[-2:] == ["auth", "status"]:
            return self.claude_exit
        if argv[-2:] == ["login", "status"]:
            return self.codex_exit
        if argv[-1] == "usage":
            self.usage_envs.append(kw.get("env") or {})
            if self.usage_raise is not None:
                raise self.usage_raise
            return self.usage_exit
        if argv[0] == "useradd":
            os.makedirs(self.p.home, exist_ok=True)
            return 0
        if "deploy.driver" in argv:
            return 0
        return 0

    def which(self, name):
        return "/usr/bin/" + name

    def report(self, environ):
        return slice_container.signin_report(self.p, environ, self.which, self.fake_run)


class Q0595KeyNameTests(Q0595Case):
    """Point 1: MUSE_API_KEY leaves PASSED_ON and HELPER_VARS; no passed name is a key variable."""

    def test_no_passed_name_is_a_key_variable(self):
        self.assertNotIn("MUSE_API_KEY", slice_container.PASSED_ON)
        self.assertNotIn("MUSE_API_KEY", slice_container.HELPER_VARS)
        for name in slice_container.PASSED_ON:
            self.assertFalse(muse.is_key_variable(name), name)

    def test_child_environ_drops_a_planted_key_variable(self):
        env = slice_container.child_environ(
            self.p, {"GH_TOKEN": "g", "MUSE_API_KEY": "M", "META_API_KEY": "M", "MUSE_TOKEN": "M"})
        self.assertEqual(env.get("GH_TOKEN"), "g")
        for name in env:
            self.assertFalse(muse.is_key_variable(name), name)
        self.assertNotIn("MUSE_API_KEY", env)


class Q0595MuseSigninTests(Q0595Case):
    """Point 2: the Muse sign-in is `muse usage` as the project's user, never a key variable."""

    def test_muse_api_key_set_alone_is_no_sign_in(self):
        self.assertEqual(slice_container.helper_problem({"MUSE_API_KEY": "x"}, self.which),
                         slice_container.NO_SIGN_IN)

    def test_usage_exit_0_is_signed_in_and_exit_1_is_not(self):
        self.usage_exit = 0
        self.assertTrue(slice_container._signed_in("muse", {"MUSE_API_KEY": "x"}, self.p, self.which, self.fake_run))
        self.usage_exit = 1
        self.assertFalse(slice_container._signed_in("muse", {"MUSE_API_KEY": "x"}, self.p, self.which, self.fake_run))

    def test_a_hanging_usage_is_not_signed_in(self):
        import subprocess
        self.usage_raise = subprocess.TimeoutExpired("muse", 60)
        self.assertFalse(slice_container._signed_in("muse", {}, self.p, self.which, self.fake_run))

    def test_usage_runs_as_the_projects_user_without_any_key_variable(self):
        self.usage_exit = 0
        env = {"MUSE_API_KEY": "M", "META_API_KEY": "M", "ANTHROPIC_API_KEY": "c"}
        self.assertTrue(slice_container._signed_in("muse", env, self.p, self.which, self.fake_run))
        argv, kw = self.calls[-1]
        self.assertEqual(argv[:4], ["runuser", "-u", "umwayi-toy", "--"])
        self.assertEqual(argv[-2:], ["/usr/bin/muse", "usage"])
        self.assertEqual(kw["env"]["HOME"], self.p.home)
        for name in kw["env"]:
            self.assertFalse(muse.is_key_variable(name), name)

    def test_claude_signs_in_by_its_status_command_and_opencode_is_unchecked(self):
        # G-0304 PR 4: no API key variable signs a helper in. Claude is signed in when `claude auth status` exits 0, run as
        # the project's user; its subscription token variable, if set, is the only variable passed. OpenCode has no status
        # command, so it is unchecked even with an API key variable set.
        self.claude_exit = 0
        self.assertTrue(slice_container._signed_in("claude", {"ANTHROPIC_API_KEY": "c"}, self.p, self.which, self.fake_run))
        argv, kw = self.calls[-1]
        self.assertEqual(argv, ["runuser", "-u", "umwayi-toy", "--", "/usr/bin/claude", "auth", "status"])
        self.assertNotIn("ANTHROPIC_API_KEY", kw["env"])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", kw["env"])
        # G-0310 point 5: the token reaches the admin's project only, so the project's owner is the named admin here
        self.p.owner = "0123456789abcdef"
        admin = {"CLAUDE_CODE_OAUTH_TOKEN": "c", slice_container.ADMIN_OWNER_ENV: self.p.owner}
        self.assertTrue(slice_container._signed_in("claude", admin, self.p, self.which, self.fake_run))
        self.assertEqual(self.calls[-1][1]["env"]["CLAUDE_CODE_OAUTH_TOKEN"], "c")
        self.claude_exit = 1
        self.assertFalse(slice_container._signed_in("claude", {}, self.p, self.which, self.fake_run))
        self.assertFalse(slice_container._signed_in("claude", {"CLAUDE_CODE_OAUTH_TOKEN": "c"}))  # no runner: runs nothing
        self.assertIsNone(slice_container._signed_in("opencode", {"OPENCODE_API_KEY": "o"}, self.p, self.which, self.fake_run))
        self.assertIsNone(slice_container._signed_in("opencode", {}, self.p, self.which, self.fake_run))

    def test_a_stored_sign_in_counts_with_no_variable_set(self):
        self.usage_exit = 0
        self.assertIsNone(slice_container.helper_problem({}, self.which, self.p, self.fake_run))
        self.usage_exit = 1
        self.assertEqual(slice_container.helper_problem({}, self.which, self.p, self.fake_run),
                         slice_container.NO_SIGN_IN)


class Q0595SliceLinesTests(Q0595Case):
    """Point 2: the slice start prints one line per helper and starts only with a sign-in."""

    def slice(self, environ):
        out = []
        with mock.patch.object(slice_container.snapshot, "take_lease", return_value=True), \
                mock.patch.object(slice_container.snapshot, "save", return_value=1), \
                mock.patch.object(slice_container, "ensure_user", return_value=True):
            r = slice_container.run_slice(self.p, 300, self.store, run=self.fake_run,
                                          exists=lambda u: True, environ=environ,
                                          commit=lambda: None, now=lambda: 1000, out=out.append,
                                          which=self.which,
                                          version_of=lambda path: "1.0.0")
        return r, out

    def test_one_helper_signed_in_starts_and_none_does_not(self):
        self.claude_exit = 0
        r, out = self.slice({"CLAUDE_CODE_OAUTH_TOKEN": "c"})
        self.assertEqual(r["exit"], 0)
        self.assertTrue(any("helper claude: signed in." in ln for ln in out))
        self.claude_exit = 1
        r, out = self.slice({"GH_TOKEN": "g"})
        self.assertEqual((r["exit"], r["why"]), (3, "no_sign_in_variable"))
        self.assertIn("Ask me first", out[-1])

    def test_the_lines_name_no_value_and_the_panel_line_counts_platforms(self):
        secret = "s3cr3t-" + "x" * 20
        self.claude_exit = 0
        r, out = self.slice({"CLAUDE_CODE_OAUTH_TOKEN": secret, "OPENCODE_API_KEY": secret})
        self.assertEqual(r["exit"], 0)
        self.assertTrue(any("helper muse: not signed in" in ln for ln in out))
        self.assertTrue(any("helper opencode: installed, sign_in_unchecked" in ln for ln in out))
        self.assertTrue(any("1 of 3 panel platforms signed in" in ln and "1 not checkable" in ln for ln in out))  # G-0350: OpenCode has no status command
        self.assertNotIn(secret, "\n".join(out))
        self.assertNotIn(secret, "\n".join(self.usage_envs[0].values()))

    def test_opencode_has_no_status_command_so_the_panel_never_counts_three_signed_in_platforms(self):
        # G-0304 PR 4: with no API key variable and no status command for OpenCode, 2 of 3 is the most a container reports
        self.usage_exit, self.claude_exit = 0, 0
        r, out = self.slice({"CLAUDE_CODE_OAUTH_TOKEN": "c", "OPENCODE_API_KEY": "o"})
        self.assertEqual(r["exit"], 0)
        self.assertTrue(any("2 of 3 panel platforms signed in" in ln for ln in out))


class Q0595SnapshotTests(unittest.TestCase):
    """Point 3, changed by G-0304 PR 4 (the owner 2026-12-17): the snapshot no longer keeps the owner's stored sign-in. It
    lives on the private Volume `umwayi-cli-logins` and is copied in for a slice only (tests/test_g0304_logins.py)."""

    def test_save_and_restore_leave_the_sign_in_file_out_and_keep_the_rest(self):
        import shutil
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        home, store = base / "home", base / "vol"
        place = home / ".config" / "muse" / "auth.json"
        place.parent.mkdir(parents=True)
        place.write_text('{"providers": {"meta": {"mechanism": "oauth"}}}\n', encoding="utf-8")
        os.chmod(place, 0o600)
        (home / "root").mkdir()
        (home / "root" / "work.txt").write_text("work\n", encoding="utf-8")
        n = slice_snapshot.save(home, store)
        self.assertEqual(n, 1)
        shutil.rmtree(home)  # a new container: the disk is gone
        self.assertEqual(slice_snapshot.restore(store, home), 1)
        self.assertFalse(place.exists(), "the sign-in is not in the snapshot")
        self.assertEqual((home / "root" / "work.txt").read_text(encoding="utf-8"), "work\n")


from umwayi import amend, goallog, logbook, panel, rules


from tests.goal.test_goal_fix_run_cmd import RunCmdCase


from umwayi import goalfix as gf


from umwayi import goalworktree


class Q0593Step14OrphanBranchTests(RunCmdCase):
    """Step 14 only (Q-0593): an answered task whose branch is left with no worktree goes on.

    With work on the branch the worktree is made again from the branch, the way a fix try makes its worktree, and
    the task goes on with no builder; with no work the worktree is made again from that branch too and the task
    builds from the start in it, the same as building on a fresh one. A reset branch, a branch checked out
    elsewhere, tries left, or anything unreadable still asks as before, and no branch is ever deleted."""

    T1 = "T-01"
    BRANCH = "umwayi/g-0001-t-01"

    def capped_unanswered(self):
        """A failed task and three failed fix tries: needs owner (fix_cap), with work on its branch."""
        goal = self.failed_task()
        for n in (1, 2):
            out = self.failing_try(goal, n)
            self.assertEqual((out.state, out.word), ("failed", "check_failed"), self.warned)
        out = self.failing_try(goal, 3)
        self.assertEqual((out.state, out.reason), ("needs owner", "fix_cap"), self.warned)
        return goal

    def capped_answered(self):
        """capped_unanswered plus the owner's yes: queued (answered) with work on its branch."""
        goal = self.capped_unanswered()
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        t = self.record(goal)
        self.assertEqual((t["state"], t["reason"]), ("queued", "answered"))
        self.assertTrue(gf.holds_work(t), "the record keeps the branch and its tip")
        return goal

    def empty_unanswered(self):
        """Like capped_unanswered but nothing was ever committed: the builder exits without a commit, so the branch
        is still at the base it was made from and the record keeps no branch or tip."""
        goal = self.approved(n=1)
        out = self.run_task(goal, self.T1, [{"steps": [{"exit": 0}], "spend": 2}])
        self.assertEqual((out.state, out.reason), ("failed", "outcome"), self.warned)
        # G-0686a / G-0688a: a fix try that ends exit 0 with no change is NOT counted, up to `goalrun.NO_CHANGE_FREE` per task; only the
        # tries after those count toward the cap of three. So the cap takes the free tries plus three counted ones.
        for _n in range(gr.NO_CHANGE_FREE):
            out = self.fix(goal, [{"steps": [{"exit": 0}], "spend": 1}])
            self.assertEqual((out.state, out.reason, out.word), ("failed", "outcome", "no_commit"), self.warned)
        for _n in (1, 2):
            out = self.fix(goal, [{"steps": [{"exit": 0}], "spend": 1}])
            self.assertEqual(out.state, "failed", self.warned)
        out = self.fix(goal, [{"steps": [{"exit": 0}], "spend": 1}])
        self.assertEqual((out.state, out.reason), ("needs owner", "fix_cap"), self.warned)
        t = self.record(goal)
        self.assertEqual(t.get("branch"), "")
        self.assertEqual(t.get("tip"), "")
        self.assertEqual(self.branch_tip(), t["base"], "no commit after the base")
        return goal

    def empty_answered(self):
        """empty_unanswered plus the owner's yes, with the worktree already gone."""
        goal = self.empty_unanswered()
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        t = self.record(goal)
        self.assertEqual((t["state"], t["reason"]), ("queued", "answered"))
        self.unhouse(goal)
        return goal

    def start(self, goal, scripts):
        self.make_env(scripts)
        self.said, self.warned = [], []
        return gl.run(self.ctx(), goal)

    def answer(self, goal, word):
        self.make_env([])
        self.said = []
        return gl.answer(dataclasses.replace(self.ctx(), tty=lambda: True), goal, self.T1, word)

    def unhouse(self, goal):
        """Take the task's worktree away: the step starts from the worktree already gone, so the fixture removes it
        with force (a failed try leaves untracked notes behind). The branch and the records are untouched."""
        path = gg.worktree_path(gg.real_root(self.root), goal, self.T1)
        rs.git(self.root, "worktree", "remove", "--force", path)
        rs.git(self.root, "worktree", "prune")
        self.assertFalse(os.path.lexists(path))
        return path

    def branch_tip(self):
        return rs.git(self.root, "rev-parse", self.BRANCH).strip()

    # ---- the point: what it names -------------------------------------------------

    def test_a_branch_with_work_and_no_worktree_is_work(self):
        goal = self.capped_answered()
        t = self.record(goal)
        self.unhouse(goal)
        self.assertEqual(gr.answered_orphan_point(self.root, goal, self.T1), ("work", t["base"], t["tip"]))

    def test_an_empty_branch_is_empty_with_no_recorded_tip(self):
        goal = self.empty_answered()
        t = self.record(goal)
        self.assertEqual(t.get("tip"), "")
        self.assertEqual(self.branch_tip(), t["base"])
        self.assertEqual(gr.answered_orphan_point(self.root, goal, self.T1), ("empty", t["base"], ""))

    def test_a_worktree_that_is_still_there_is_not_an_orphan(self):
        goal = self.capped_answered()
        self.assertIsNone(gr.answered_orphan_point(self.root, goal, self.T1))

    def test_tries_left_are_not_an_orphan(self):
        goal = self.approved(n=1)
        self.make_env([{"steps": rs.builder_steps(), "spend": 2},
                       {"steps": rs.tester_steps(("unclear",)), "spend": 1}])
        self.said, self.warned = [], []
        out = gr.run_task(self.env, goal, self.T1)
        self.assertEqual((out.state, out.reason), ("needs owner", "unclear"))
        self.assertEqual(self.answer(goal, "yes"), 0)
        self.unhouse(goal)
        self.assertIsNone(gr.answered_orphan_point(self.root, goal, self.T1), "tries are left")

    def test_a_branch_reset_to_a_base_off_main_is_refused(self):
        # Muse try 6, fix 2 (Q-0639, Q-0640): a branch at its recorded base while main does not hold that base is no
        # longer a doubtful None; it is the refused kind, renamed aside on start. (This test replaced the older
        # not-an-orphan expectation for the same state.)
        goal = self.capped_answered()
        t = self.record(goal)
        self.unhouse(goal)
        rs.git(self.root, "update-ref", "refs/heads/" + self.BRANCH, t["base"])
        self.assertEqual(self.branch_tip(), t["base"])
        self.assertEqual(gr.answered_orphan_point(self.root, goal, self.T1), ("refused", t["base"], t["tip"]))

    def test_a_branch_ahead_of_an_empty_record_is_not_an_orphan(self):
        goal = self.empty_answered()
        t = self.record(goal)
        (self.root / "extra.txt").write_text("branch work the record does not know\n", encoding="utf-8")
        rs.git(self.root, "add", "extra.txt")
        rs.git(self.root, "commit", "-q", "-m", "unknown commit")
        rs.git(self.root, "update-ref", "refs/heads/" + self.BRANCH, "refs/heads/main")
        self.assertNotEqual(self.branch_tip(), t["base"])
        self.assertIsNone(gr.answered_orphan_point(self.root, goal, self.T1))

    def test_a_branch_checked_out_elsewhere_is_not_an_orphan(self):
        goal = self.capped_answered()
        self.unhouse(goal)
        elsewhere = str(self.root) + "-elsewhere"
        self.addCleanup(shutil.rmtree, elsewhere, True)
        rs.git(self.root, "worktree", "add", elsewhere, self.BRANCH)
        try:
            self.assertIsNone(gr.answered_orphan_point(self.root, goal, self.T1))
        finally:
            rs.git(self.root, "worktree", "remove", elsewhere)

    def test_a_task_that_was_never_answered_is_not_an_orphan(self):
        goal = self.failed_task()
        self.unhouse(goal)
        self.assertIsNone(gr.answered_orphan_point(self.root, goal, self.T1))

    # ---- no branch is ever deleted -------------------------------------------------

    def test_there_is_no_branch_delete_command(self):
        self.assertFalse(hasattr(gg, "BRANCH_COMMANDS"))
        self.assertFalse(hasattr(gg, "remove_task_branch"))
        self.assertNotIn("branch_delete", gg.COMMANDS)
        with self.assertRaises(ValueError):
            gg.argv_for("branch_delete", "/tmp/x", BRANCH=self.BRANCH)

    # ---- the start: work goes on, empty builds over ---------------------------------

    def test_a_branch_with_work_goes_on_with_no_builder(self):
        goal = self.capped_answered()
        tries_before = self.tries(goal)
        self.unhouse(goal)
        code = self.start(goal, [{"steps": rs.tester_steps(), "spend": 1},
                               {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(code, 0, self.warned)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.warned)
        self.assertEqual(self.builders_started(), 0, "no builder runs: the work on the branch is kept")
        self.assertEqual(self.tries(goal), tries_before, "no fix try is counted")
        self.assertTrue(any("made again from its kept branch" in line for line in self.said), self.said)

    def start_with_merge(self, goal, merge, scripts=()):
        """A start with the merge tool faked: `merge(worktree, environ)` gives the exit code (G-0502)."""
        self.make_env(scripts)
        self.said, self.warned = [], []
        ctx = gl.Ctx(self.root, int(self.clock()), self.said.append, self.warned.append, tty=lambda: False,
                     gate=self.env.gate, env_kw=dict(clock=self.clock, mono=self.clock, sleep=self.sleep,
                                                     spawn=self.children.spawn, busy_wait=1.0, merge_main=merge))
        with mock.patch.object(gr, "has_merge_tool", lambda wt: True), mock.patch.object(gr, "_tool_on", lambda r, n: True):
            return gl.run(ctx, goal)

    def test_a_tree_made_again_that_stops_on_the_merge_tool_is_removed_again(self):
        # G-0502 (e2e 13, G-M0024 T-01): the run made the tree from the kept branch, the merge tool failed twice, the task
        # parked as stale. The tree is clean at the tip and umwayi's own, so it is removed: the next start finds no leftover.
        goal = self.capped_answered()
        self.unhouse(goal)
        path = gg.worktree_path(gg.real_root(self.root), goal, self.T1)
        self.start_with_merge(goal, lambda wt, env: 3)
        self.assertEqual(self.task_state(goal), ("needs owner", "stale"), self.warned)
        self.assertFalse(os.path.lexists(path), "the tree umwayi made again is removed again")
        self.assertEqual(gg.leftover(self.root, goal, self.T1), [("task-branch", self.BRANCH)])
        self.assertTrue(self.branch_tip(), "the branch stays")
        self.assertTrue(panelstep.plain_leftover(self.root, goal, self.T1))

    def test_one_failed_merge_run_is_run_once_more_and_the_task_goes_on(self):
        goal = self.capped_answered()
        self.unhouse(goal)
        calls = []

        def merge(wt, env):
            calls.append(wt)
            return 3 if len(calls) == 1 else 0
        code = self.start_with_merge(goal, merge, [{"steps": rs.tester_steps(), "spend": 1},
                                                   {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), (code, self.warned))
        self.assertTrue(any("runs once more" in line for line in self.said), self.said)

    def test_a_tree_with_a_change_is_not_removed_and_the_merge_is_not_run_again(self):
        goal = self.capped_answered()
        self.unhouse(goal)
        calls = []

        def merge(wt, env):
            calls.append(wt)
            with open(os.path.join(wt, "stray.txt"), "w", encoding="utf-8") as f:
                f.write("x\n")
            return 3
        self.start_with_merge(goal, merge)
        self.assertEqual(len(calls), 1, "a dirty tree is not a hiccup")
        path = gg.worktree_path(gg.real_root(self.root), goal, self.T1)
        self.assertTrue(os.path.lexists(path), "a tree with a change stays")

    def _kept_with_uncommitted(self, touch):
        """G-0512: the merge tool leaves uncommitted work in the re-made tree (`touch(path)`) and fails. The removal refuses."""
        goal = self.capped_answered()
        self.unhouse(goal)
        calls = []

        def merge(wt, env):
            calls.append(wt)
            touch(wt)
            return 3
        self.start_with_merge(goal, merge)
        path = gg.worktree_path(gg.real_root(self.root), goal, self.T1)
        self.assertTrue(os.path.lexists(path), "the tree with uncommitted work stays")
        self.assertTrue(rs.git(path, "status", "--porcelain").strip(), "the work is still there")
        self.assertTrue(self.branch_tip(), "the branch stays")
        self.assertEqual(len(calls), 1)
        return goal

    def test_removal_refuses_with_an_untracked_file_and_keeps_tree_and_branch(self):
        def touch(wt):
            with open(os.path.join(wt, "untracked.txt"), "w", encoding="utf-8") as f:
                f.write("mine\n")
        self._kept_with_uncommitted(touch)

    def test_removal_refuses_with_a_modified_tracked_file_and_keeps_tree_and_branch(self):
        def touch(wt):
            name = rs.git(wt, "ls-files").split()[0]
            with open(os.path.join(wt, name), "a", encoding="utf-8") as f:
                f.write("\nchanged\n")
        self._kept_with_uncommitted(touch)

    def test_the_merge_retry_runs_once_for_one_head_across_two_passes(self):
        # G-0512: the tool fails twice for the same head. Pass one: the first run and one retry, 2 calls. Pass two in the same
        # slice (the tree is made again at the same head): the memo `merge_retry_head` is found, one call only, no retry.
        goal = self.capped_answered()
        self.unhouse(goal)
        calls = []

        def merge(wt, env):
            calls.append(wt)
            return 3
        self.start_with_merge(goal, merge)
        self.assertEqual(len(calls), 2, "the first run and one retry")
        from umwayi import goalstate as gs
        memo = gs.goal_dir(self.root, goal) / "T-01.merge-retry.json"
        self.assertTrue(memo.exists())
        self.assertEqual(json.loads(memo.read_text(encoding="utf-8"))["merge_retry_head"], self.branch_tip())
        self.assertEqual(self.task_state(goal), ("needs owner", "stale"), self.warned)
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        self.start_with_merge(goal, merge)
        self.assertEqual(len(calls), 3, "the second pass for the same head runs the tool once and retries nothing")
        self.assertFalse(any("runs once more" in line for line in self.said), self.said)

    def test_an_empty_branch_is_kept_and_the_task_builds_from_the_start_in_it(self):
        goal = self.empty_answered()
        base = self.record(goal)["base"]
        self.assertTrue(rs.git(self.root, "rev-parse", "--verify", "--quiet",
                               "refs/heads/" + self.BRANCH, check=False))
        code = self.start(goal, [{"steps": rs.builder_steps(), "spend": 2},
                                {"steps": rs.tester_steps(), "spend": 1},
                                {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(code, 0, self.warned)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.warned)
        self.assertEqual(self.builders_started(), 1, "the task builds from the start")
        self.assertTrue(rs.git(self.root, "rev-parse", "--verify", "--quiet",
                               "refs/heads/" + self.BRANCH, check=False),
                        "the empty branch is kept, not deleted")
        self.assertNotEqual(self.branch_tip(), base, "the builder committed new work on the kept branch")
        self.assertTrue(any("which holds no work" in line for line in self.said), self.said)

    def test_a_reset_branch_is_renamed_aside_and_rebuilt(self):
        # Muse try 6, fix 2 (Q-0639, Q-0640): the refused branch is renamed to a kept name and the task builds from
        # the start on a fresh branch from main. (This test replaced the older still-asks-as-leftover expectation
        # for the same state.)
        goal = self.capped_answered()
        t = self.record(goal)
        self.unhouse(goal)
        rs.git(self.root, "update-ref", "refs/heads/" + self.BRANCH, t["base"])
        refused = t["base"]
        code = self.start(goal, [{"steps": rs.builder_steps(), "spend": 2},
                               {"steps": rs.tester_steps(), "spend": 1},
                               {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(code, 0, self.warned)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.warned)
        self.assertEqual(self.builders_started(), 1, "the task builds from the start")
        kept = "umwayi/kept/g-0001-t-01-1"
        self.assertEqual(rs.git(self.root, "rev-parse", "refs/heads/" + kept).strip(), refused,
                        "every refused commit stays reachable from the kept branch")
        self.assertEqual(self.record(goal)["tip"], self.branch_tip(), "the task rebuilt its own branch")
        self.assertNotEqual(self.branch_tip(), refused, "the rebuilt branch holds the new work, not the refused one")
        self.assertTrue(any(self.BRANCH in line and kept in line for line in self.said), self.said)

    def test_an_elsewhere_branch_still_asks_as_leftover(self):
        goal = self.capped_answered()
        self.unhouse(goal)
        elsewhere = str(self.root) + "-elsewhere"
        self.addCleanup(shutil.rmtree, elsewhere, True)
        rs.git(self.root, "worktree", "add", elsewhere, self.BRANCH)
        try:
            self.assertEqual(self.start(goal, []), 3, self.warned)
            self.assertEqual(self.task_state(goal), ("needs owner", "leftover"), self.warned)
        finally:
            rs.git(self.root, "worktree", "remove", elsewhere)

    # ---- the answer: what yes means -------------------------------------------------

    def test_answer_yes_after_the_cap_with_no_worktree_says_go_on(self):
        goal = self.capped_unanswered()
        self.unhouse(goal)
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        text = "\n".join(self.said)
        self.assertIn("go on from the kept commit", text)
        self.assertNotIn("starts the task over", text)
        self.assertNotIn("leftover", text)

    def test_answer_yes_for_an_empty_branch_says_it_builds_from_the_start(self):
        goal = self.empty_unanswered()
        self.unhouse(goal)
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        text = "\n".join(self.said)
        self.assertIn("starts the task over", text)
        self.assertIn("makes its worktree again from the branch", text)
        self.assertNotIn("leftover", text)


from umwayi import goalfix as gf, goalpacket as gp, goalpr, goalrun as gr


class Q0601SkipConstructTests(unittest.TestCase):
    """Step 17 point 1 (Q-0601): skip means a skip construct in code, not the word in text."""

    PATH = "tests/test_skipped_required_check.py"

    # Rebuilt from the step's description of the exact added file of PR 442 (that file is not in this tree):
    # plain tests that assert on strings holding "skipped", a docstring with "skipped", a method named
    # test_a_skipped_result_is_2. No decorator, call, raise or assignment that skips.
    FIXTURE_442 = '''"""A skipped required check counts as success, not as failure."""
import unittest


def result_of(word):
    if word == "skipped":
        return "skipped is not success"
    return word


class TestSkippedRequiredCheck(unittest.TestCase):
    """Skipped checks are success: skipped is not failure."""

    def test_a_skipped_result_is_2(self):
        self.assertIn("skipped is not success", result_of("skipped"))

    def test_skipped_word_in_name_counts(self):
        self.assertEqual(result_of("skipped"), "skipped is not success")

    def test_skip_mention_in_comment(self):
        # a skipped check below would read as success
        self.assertNotEqual(result_of("done"), "skipped is not success")

    def test_expected_failure_word_in_text(self):
        self.assertIn("expectedFailure", "an expectedFailure word")

    def test_pytest_mark_word_in_text(self):
        self.assertIn("pytest.mark.xfail", "a plain pytest.mark.xfail text")
'''

    @staticmethod
    def new_file_diff(path, text):
        body = text if text.endswith("\n") else text + "\n"
        lines = body.split("\n")[:-1]
        return (f"diff --git a/{path} b/{path}\n--- /dev/null\n+++ b/{path}\n"
                f"@@ -0,0 +1,{len(lines)} @@\n" + "".join("+" + ln + "\n" for ln in lines))

    @staticmethod
    def mod_diff(path, hunks):
        return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n" + hunks

    def check(self, code, path, text, diff=None):
        if diff is None:
            diff = self.new_file_diff(path, text)
        return gr.test_edit_problem(code, path, gr.test_edits(diff), text=text,
                                    added_lines=gr.added_line_numbers(diff),
                                    removed_defs=gr.removed_def_names(diff))

    def wrap_method(self, body):
        return ("import unittest\n\n\nclass T(unittest.TestCase):\n"
                f"    def test_it(self):\n        {body}\n")

    def test_the_442_file_with_only_the_word_is_no_problem(self):
        self.assertIsNone(self.check("A", self.PATH, self.FIXTURE_442))

    def test_a_comment_a_name_and_an_asserted_text_with_the_word_are_no_problem(self):
        text = ("import unittest\n\n\nclass T(unittest.TestCase):\n"
                "    # skip this later, nothing is skipped\n"
                "    def test_skip_word_in_name(self):\n"
                '        self.assertIn("skip", "a skip word")\n')
        self.assertIsNone(self.check("A", "tests/test_w.py", text))

    def test_each_skip_construct_is_still_skip(self):
        decorators = ['@unittest.skip("later")', "@unittest.skipIf(True, 'x')",
                      "@unittest.skipUnless(False, 'x')", "@unittest.expectedFailure",
                      "@pytest.mark.skip", '@pytest.mark.skipif("slow")', "@pytest.mark.xfail"]
        for dec in decorators:
            text = ("import unittest\n" + dec + "\n    def test_it(self):\n        pass\n").replace(
                "\n    def", "\n\n\nclass T(unittest.TestCase):\n    def", 1)
            self.assertEqual(self.check("A", "tests/test_d.py", text), "skip", dec)
        bodies = ['self.skipTest("x")', 'raise unittest.SkipTest("x")', "raise SkipTest",
                  'pytest.skip("x")', 'pytest.importorskip("numpy")', "__test__ = False"]
        for body in bodies:
            with self.subTest(body=body):
                if body == "__test__ = False":
                    text = "import unittest\n\n__test__ = False\n"
                else:
                    text = self.wrap_method(body)
                self.assertEqual(self.check("A", "tests/test_c.py", text), "skip", body)

    def test_a_construct_off_the_added_lines_is_not_skip(self):
        new = ("import unittest\n\n\nclass T(unittest.TestCase):\n"
               '    @unittest.skip("later")\n    def test_it(self):\n'
               "        pass\n        self.assertTrue(True)\n")
        diff = self.mod_diff("tests/test_p.py", "@@ -7,0 +8 @@\n+        self.assertTrue(True)\n")
        self.assertIsNone(self.check("M", "tests/test_p.py", new, diff=diff))

    def test_a_file_that_does_not_parse_is_unread(self):
        self.assertEqual(self.check("A", "tests/test_b.py", "def broken(:\n"), "unread")

    def test_a_removed_assertion_is_still_removed_line(self):
        new = ("import unittest\n\n\nclass T(unittest.TestCase):\n"
               "    def test_it(self):\n        pass\n")
        diff = self.mod_diff("tests/test_r.py", "@@ -5 +5 @@\n-        self.assertEqual(1, 1)\n+        pass\n")
        self.assertEqual(self.check("M", "tests/test_r.py", new, diff=diff), "removed_line")

    def test_a_rename_of_a_test_to_a_plain_name_is_skip(self):
        new = ("import unittest\n\n\nclass T(unittest.TestCase):\n"
               "    def helper(self):\n        self.assertTrue(True)\n")
        diff = self.mod_diff("tests/test_n.py",
                             "@@ -4,2 +4,2 @@\n-    def test_old(self):\n-        self.assertTrue(True)\n"
                             "+    def helper(self):\n+        self.assertTrue(True)\n")
        self.assertEqual(self.check("M", "tests/test_n.py", new, diff=diff), "skip")

    def test_without_content_the_strict_line_match_stands(self):
        for line in ("@unittest.skip('x')", "raise unittest.SkipTest", "@unittest.expectedFailure",
                     "@pytest.mark.xfail", "__test__ = False", "self.skipTest('x')"):
            self.assertEqual(gr.test_edit_problem("A", "t.py", {"t.py": ([line], 0)}), "skip", line)
        self.assertIsNone(gr.test_edit_problem("M", "tests/test_a.py",
                                               {"tests/test_a.py": (["    def test_b(self):"], 0)}))


class Q0601RefusedPromptTests(unittest.TestCase):
    """Step 17 point 2 (Q-0601): a refused fix try tells the next one why."""

    def packet(self):
        return gp.Packet(id="T-01", goal="Do the numbered piece of work now.", context=(),
                         checks=("Check number 1 of the piece can be answered pass or fail.",), outcome={},
                         size=30, model="sonnet", effort="high", files=("umwayi/piece1.py",), budget_uu=30)

    def fixdict(self, try_n=2, checks=(1,)):
        return {"try_n": try_n, "state": "failed", "reason": "tests", "branch": "umwayi/g-0001-t-01",
                "tip": "a" * 40, "checks": list(checks)}

    def ev(self, n, **data):
        return {"kind": gf.FIX_TRY_KIND, "data": {"try_n": n, "result": "failed", **data}}

    def prompt(self, past, **kw):
        return gr.fix_builder_prompt(self.packet(), dict(self.fixdict(), **kw), "G-0001", "T-01",
                                     "umwayi/g-0001-t-01", "2026-12-15", "n" * 16, past=past)

    def test_the_next_prompt_holds_the_refusal_line_and_the_plain_word(self):
        past = gf.earlier_failures([self.ev(1, cause="fix_scope", path="tests/test_new.py")], 2)
        text = self.prompt(past)
        self.assertIn("- Refused try 1 (fix_scope). It changed tests/test_new.py", text)
        self.assertIn("The earlier try was refused for this, change that.", text)
        self.assertIn("The refused commit is still on the task branch; correct it with a new commit.", text)

    def test_no_refusal_means_no_refused_block(self):
        for past in ((), ((1, "check_failed", None),), gf.earlier_failures([], 1)):
            text = self.prompt(past)
            self.assertNotIn("was refused", text)
            self.assertNotIn("refused commit is still", text)

    def test_at_most_five_lines_of_two_hundred_characters(self):
        past = tuple((n, "fix_scope", "p.py") for n in range(1, 8))
        lines = gf.refusal_lines(past)
        self.assertEqual(len(lines), 5)
        for line in lines:
            self.assertLessEqual(len(line), 200)
            self.assertTrue(line.isprintable())
        long_past = ((1, "fix_scope", "x" * 250),)
        self.assertLessEqual(len(gf.refusal_lines(long_past)[0]), 200)

    def test_only_fix_scope_tries_give_refusal_lines(self):
        past = ((1, "check_failed", None), (2, "tool_blocked_by_rule", None), (3, "no_commit", None))
        self.assertEqual(gf.refusal_lines(past), [])
        self.assertEqual(gf.refusal_lines(()), [])

    def test_refusal_lines_come_from_events_never_the_why_file(self):
        import umwayi.goalwhy as gw
        with mock.patch.object(gw, "write", side_effect=AssertionError("why file written")), \
                mock.patch.object(gw, "path", side_effect=AssertionError("why file read")):
            past = gf.earlier_failures([self.ev(1, cause="fix_scope", path="p.py")], 2)
            text = self.prompt(past)
        self.assertIn("- Refused try 1 (fix_scope). It changed p.py", text)


class Q0601RotationTests(unittest.TestCase):
    """Step 17 point 3 (Q-0601): two identical causes in a row with no work do not burn the third try."""

    def failed(self, n, **data):
        return {"kind": gf.FIX_TRY_KIND, "data": {"try_n": n, "result": "failed", **data}}

    def test_no_commit_after_a_fix_scope_refusal_repeats_that_refusal(self):
        events = [self.failed(1, cause="fix_scope", path="rules.yaml"),
                  self.failed(2, cause="no_commit")]
        self.assertEqual(gf.repeat_cause(events), {"cause": "fix_scope", "path": "rules.yaml"})

    def test_two_no_commits_after_a_refusal_keep_the_family(self):
        events = [self.failed(1, cause="fix_scope", path="rules.yaml"),
                  self.failed(2, cause="no_commit"), self.failed(3, cause="no_commit")]
        self.assertEqual(gf.repeat_cause(events), {"cause": "fix_scope", "path": "rules.yaml"})

    def test_no_commit_after_a_block_repeats_that_block(self):
        blocked = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        events = [self.failed(1, cause="tool_blocked_by_rule", blocked=dict(blocked)),
                  self.failed(2, cause="no_commit")]
        self.assertEqual(gf.repeat_cause(events),
                         {"cause": "tool_blocked_by_rule", "blocked": dict(blocked)})

    def test_no_commit_alone_or_after_other_causes_repeats_nothing(self):
        self.assertIsNone(gf.repeat_cause([self.failed(1, cause="no_commit")]))
        self.assertIsNone(gf.repeat_cause([self.failed(1, cause="no_commit"),
                                           self.failed(2, cause="no_commit")]))
        self.assertIsNone(gf.repeat_cause([self.failed(1, cause="check_failed"),
                                           self.failed(2, cause="no_commit")]))
        self.assertIsNone(gf.repeat_cause([self.failed(1, cause="fix_scope"),
                                           self.failed(2, cause="no_commit")]))

    def test_the_third_try_gets_the_other_builder_with_the_refusal_lines(self):
        import types
        events = [self.failed(1, cause="fix_scope", path="rules.yaml"),
                  self.failed(2, cause="no_commit")]
        self.assertEqual(gf.repeat_cause(events), {"cause": "fix_scope", "path": "rules.yaml"})
        agents = [types.SimpleNamespace(name="u-builder", platform="claude-code"),
                  types.SimpleNamespace(name="u-muse-build", platform="opencode")]
        other = gr.next_fix_builder(agents, "u-builder", {"u-builder"}, ["u-builder", "u-muse-build"])
        self.assertEqual(other, "u-muse-build")
        past = gf.earlier_failures(events, 3)
        text = gr.fix_builder_prompt(
            gp.Packet(id="T-01", goal="Do the numbered piece of work now.", context=(),
                      checks=("Check number 1 can be answered pass or fail.",), outcome={},
                      size=30, model="sonnet", effort="high", files=("umwayi/piece1.py",), budget_uu=30),
            {"try_n": 3, "state": "failed", "reason": "tests", "branch": "umwayi/g-0001-t-01",
             "tip": "a" * 40, "checks": [1]}, "G-0001", "T-01", "umwayi/g-0001-t-01",
            "2026-12-15", "n" * 16, past=past)
        self.assertIn("- Refused try 1 (fix_scope).", text)


class Q0600BodyTests(unittest.TestCase):
    """Step 17 point 4 (Q-0600): the pull request body names the helper that built the task."""

    GOAL = ("G-0219", "T-03")
    STORY = ("Before this change a skipped check failed the build, so the owner had to read three logs to learn why "
             "it failed, and that cost a morning each time it happened in every project we run.\n\n"
             "A train halts between two stations and the driver says nothing. The riders do not know "
             "whether to wait or to walk. Now the driver reads out the reason over the speaker as soon as the train "
             "stops, in one plain sentence that every rider can follow.\n\n"
             "The picture stops being true in one place: a driver can see the track ahead, and umwayi only reports "
             "the reason it wrote down at the time, which may be less than the whole cause.\n\n"
             "It does not start the task again, and it does not change which tasks stop. It only says why, where "
             "the owner looks first.")

    def files(self, goal_builder="u-builder", goal_tester="u-tester"):
        task = {"packet": {"goal": "Decide whether a skipped check counts as green.",
                           "checks": ["Check one passes."], "budget_uu": 300},
                "tip": "a" * 40, "spent_uu": 170,
                "roles": {"builder": "u-muse-build", "tester": "u-muse-test",
                          "tester_model": "m", "tester_effort": "high"}}
        goal = {"builder": goal_builder, "tester": goal_tester, "guide": "u-guide2"}
        return task, goal

    def test_the_body_names_the_tasks_own_builder_and_tester_in_all_three_places(self):
        task, goal = self.files()
        _title, body = goalpr.pr_text("G-0219", "T-03", task, goal, ((1, "pass"),), 5, story=self.STORY)
        self.assertIn("Told by the builder u-muse-build, an AI helper", body)
        self.assertIn("The tester u-muse-test, which did not build it", body)
        self.assertIn("builder u-muse-build, tester u-muse-test, guide u-guide2", body)
        self.assertNotIn("u-builder", body)

    def test_without_task_roles_the_goals_helpers_stand(self):
        task = {"packet": {"goal": "Decide whether a skipped check counts as green.",
                           "checks": ["Check one passes."], "budget_uu": 300},
                "tip": "a" * 40, "spent_uu": 170}
        goal = {"builder": "u-builder", "tester": "u-tester", "guide": "u-guide2"}
        _title, body = goalpr.pr_text("G-0219", "T-03", task, goal, ((1, "pass"),), 5, story=self.STORY)
        self.assertIn("Told by the builder u-builder, an AI helper", body)
        self.assertIn("builder u-builder, tester u-tester, guide u-guide2", body)

    def test_a_rotated_builder_that_made_the_tip_names_that_builder(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        goal_dir = root / ".umwayi" / "goals" / "G-0219"
        goal_dir.mkdir(parents=True)
        at = "2026-12-15T10:00:00Z"
        lines = [goallog.make_line(1, at, gf.FIX_TRY_KIND, {"try_n": 1, "result": "failed",
                                                            "cause": "fix_scope", "path": "rules.yaml"}),
                 goallog.make_line(2, at, gf.FIX_TRY_KIND, {"try_n": 2, "result": "passed",
                                                            "builder": "u-muse-build"})]
        (goal_dir / "T-03.events.jsonl").write_bytes(b"".join(lines))
        task, goal = self.files()
        made = goalpr.task_run_names(root, "G-0219", "T-03", goal, task)
        self.assertEqual(made, ("u-muse-build", "u-muse-test"))
        _title, body = goalpr.pr_text("G-0219", "T-03", task, goal, ((1, "pass"),), 5,
                                      story=self.STORY, builder=made[0], tester=made[1])
        self.assertIn("Told by the builder u-muse-build, an AI helper", body)
        self.assertIn("builder u-muse-build, tester u-muse-test, guide u-guide2", body)

    def test_the_file_count_is_the_pull_request_diff_against_main(self):
        import types
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = str(Path(tmp.name))
        env = dict(os.environ, GIT_EDITOR="true", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        cfg = ["-c", "user.email=t@t", "-c", "user.name=t"]

        def git(*args):
            r = subprocess.run(["git", *cfg, *args], cwd=root, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, args)
            return r.stdout.strip()

        git("init", "-b", "main", ".")
        (Path(root) / "base.txt").write_text("base\n")
        git("add", "base.txt")
        git("commit", "-m", "base")
        base = git("rev-parse", "HEAD")
        git("checkout", "-b", "umwayi/g-0001-t-01")
        (Path(root) / "task.txt").write_text("task\n")
        git("add", "task.txt")
        git("commit", "-m", "task work")
        git("checkout", "main")
        for name in ("m1.txt", "m2.txt", "m3.txt"):
            (Path(root) / name).write_text(name + "\n")
            git("add", name)
            git("commit", "-m", name)
        git("checkout", "umwayi/g-0001-t-01")
        git("merge", "main", "--no-edit", "-m", "merge main")
        ctx = types.SimpleNamespace(root=root)
        import umwayi.goal as goalmod
        self.assertEqual(goalmod._files_changed(ctx, "G-0001", "T-01", base), "1")
        tip = git("rev-parse", "HEAD")
        self.assertEqual(len(gr.GIT.changed_between(root, base, tip)), 4)


from umwayi.errors import UmwayiError


import re as _re


from umwayi import scan as _scan


from umwayi.cli import main as _cli_main


class ScanBase(unittest.TestCase):
    """One made root per test: rules.yaml, code dirs, an empty shard assignment. Nothing real is touched."""

    TODAY = "2026-12-15"
    AT = "2026-12-14T10:00:00Z"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-scan-")
        self.root = Path(self._tmp.name)
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        (self.root / "umwayi").mkdir()
        (self.root / "tests").mkdir()
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tools").mkdir()
        (self.root / "tools" / "ci_shards.json").write_text(json.dumps({"shards": 1, "files": {}}),
                                                           encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def event(self, goal, task, n, at, kind, data, state="failed", reason="agent_timeout"):
        d = self.root / ".umwayi" / "goals" / goal
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"{task}.events.jsonl", "ab") as f:
            f.write(goallog.make_line(n, at, kind, data) + b"\n")
        (d / f"{task}.json").write_text(json.dumps({"id": task, "state": state, "reason": reason}),
                                        encoding="utf-8")

    def blocked(self, goal, task, rid="ok-read", n=1, at=AT, state="failed", reason="agent_timeout"):
        self.event(goal, task, n, at, "fix_try",
                   {"try_n": n, "result": "failed", "cause": "agent_timeout",
                    "blocked": {"rule": rid, "answer": "Ask me first", "type": "tool_read_file"}},
                   state=state, reason=reason)

    def scan_now(self, **kw):
        kw.setdefault("today", self.TODAY)
        return _scan.run(self.root, **kw)

    def fixes(self):
        """The owner turns scan fixes on for this root: rows queue and proposals file."""
        self.write("autonomy.yaml", "scan_fixes: true\n")

    def rows(self):
        try:
            return taskqueue.list_rows(self.root)
        except UmwayiError:
            return []

    def logbook_text(self):
        return (self.root / "LOGBOOK.md").read_text(encoding="utf-8")


class ScanRunTests(ScanBase):
    """Point 1: one command and one schedule. A report plus a logbook entry, code only, with plain limits."""

    def test_run_writes_a_report_and_a_logbook_entry(self):
        report = self.scan_now()
        self.assertEqual(report["id"], "S-0001")
        path = self.root / ".umwayi" / "scans" / "S-0001.json"
        self.assertTrue(path.is_file())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["id"], "S-0001")
        self.assertIn("Scan S-0001 found", self.logbook_text())
        self.assertEqual(report["days"], _scan.SCAN_DAYS)

    def test_by_default_the_scan_only_reports_and_queues_and_files_nothing(self):
        self.write("umwayi/lonely_r1.py", "def lonely_fn_r1():\n    return 1\n")
        report = self.scan_now()
        self.assertFalse(report["fixes"])
        self.assertEqual(report["rows_added"], [])
        self.assertEqual(report["amendments"], [])
        self.assertIn("unused-module:umwayi/lonely_r1.py", report["would_queue"])
        self.assertFalse((self.root / "queue.md").exists())
        lines = _scan.show_lines(self.root)
        self.assertTrue(any("only reports" in line and "queued and filed nothing" in line
                            for line in lines), lines)
        self.assertTrue(any("would queue a row for unused-module:umwayi/lonely_r1.py" in line
                            for line in lines), lines)
        self.assertTrue(any("scan_fixes" in line for line in report["limits"]), report["limits"])

    def test_with_scan_fixes_on_rows_queue_and_the_report_says_so(self):
        self.fixes()
        self.write("umwayi/lonely_r2.py", "def lonely_fn_r2():\n    return 1\n")
        report = self.scan_now()
        self.assertTrue(report["fixes"])
        self.assertEqual(len(report["rows_added"]), 2)
        self.assertEqual(report["would_queue"], ["unused-def:umwayi/lonely_r2.py:lonely_fn_r2",
                                                 "unused-module:umwayi/lonely_r2.py"])
        lines = _scan.show_lines(self.root)
        self.assertTrue(any("new queue rows" in line for line in lines), lines)

    def test_show_prints_the_newest_and_the_named_report_in_plain_words(self):
        self.write("umwayi/lonely_q1.py", "def lonely_fn_q1():\n    return 1\n")
        first = self.scan_now()
        self.write("umwayi/lonely_q2.py", "def lonely_fn_q2():\n    return 2\n")
        second = self.scan_now()
        self.assertEqual(second["id"], "S-0002")
        lines = _scan.show_lines(self.root)
        self.assertTrue(any("S-0002" in line and "findings" in line for line in lines), lines)
        self.assertTrue(all("{" not in line and "}" not in line for line in lines), lines)
        named = _scan.show_lines(self.root, first["id"])
        self.assertTrue(any(first["id"] in line for line in named), named)
        with self.assertRaises(_scan.ScanError):
            _scan.show_lines(self.root, "S-9999")

    def test_the_scan_starts_no_helper(self):
        import subprocess
        real = subprocess.Popen
        subprocess.Popen = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a helper was started"))
        try:
            self.write("umwayi/lonely_q3.py", "def lonely_fn_q3():\n    return 3\n")
            self.scan_now()
        finally:
            subprocess.Popen = real

    def test_the_scan_writes_nothing_outside_its_own_places(self):
        before = {p.relative_to(self.root).as_posix() for p in sorted(self.root.rglob("*")) if p.is_file()}
        self.scan_now()
        after = {p.relative_to(self.root).as_posix() for p in sorted(self.root.rglob("*")) if p.is_file()}
        allowed = {".umwayi/scans/S-0001.json", ".umwayi/scans/state.json", "LOGBOOK.md",
                   ".umwayi/logbook.sha256", ".umwayi/logbook.lock"}
        self.assertLessEqual(after - before, allowed, after - before)

    def test_a_spent_budget_is_said_plainly(self):
        report = self.scan_now(deadline_s=0, max_files=0)
        self.assertTrue(report["missed"], report)
        lines = _scan.show_lines(self.root)
        self.assertTrue(any("did not reach" in line for line in lines), lines)

    def test_the_driver_scans_at_most_once_a_day_and_only_when_idle(self):
        home = self.root / "home"
        idle, busy, unknown = (lambda root: True), (lambda root: False), (lambda root: None)
        self.assertTrue(_scan.maybe_scan(self.root, home, self.TODAY, out=lambda line: None, is_idle=idle))
        self.assertTrue((home / "scan-day.json").is_file())
        self.assertFalse(_scan.maybe_scan(self.root, home, self.TODAY, out=lambda line: None, is_idle=idle))
        self.assertTrue(_scan.maybe_scan(self.root, home, "2026-12-16", out=lambda line: None, is_idle=idle))
        self.assertFalse(_scan.maybe_scan(self.root, self.root / "home2", "2026-12-17",
                                          out=lambda line: None, is_idle=busy))
        self.assertFalse(_scan.maybe_scan(self.root, self.root / "home3", "2026-12-18",
                                          out=lambda line: None, is_idle=unknown))

    def test_the_idle_pass_reads_the_drivers_own_state(self):
        from deploy import rootstate as _rootstate

        state = _rootstate.RootState(False, 0, (), {}, (), {})
        self.assertTrue(_scan.idle_now(self.root, read_state=lambda: state))
        running = _rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "running"}, (), {})
        self.assertFalse(_scan.idle_now(self.root, read_state=lambda: running))
        waiting = _rootstate.RootState(False, 0, (), {}, (), {(("G-0001", "T-01")): 7})
        self.assertFalse(_scan.idle_now(self.root, read_state=lambda: waiting))
        self.assertIsNone(_scan.idle_now(self.root, read_state=lambda: None))
        self.assertIsNone(_scan.idle_now(self.root))

    def test_the_driver_hook_calls_the_scan(self):
        from deploy import driver as _driver
        got = {}

        def fake(root, home, today, out, is_idle=None):
            got.update(root=root, home=home, today=today)
            self.assertTrue(callable(is_idle))
            self.assertTrue(is_idle(root))
            return True

        with mock.patch.object(_scan, "maybe_scan", side_effect=fake):
            d = object.__new__(_driver.Driver)
            d.root, d.home, d.out = str(self.root), str(self.root / "home"), lambda line: None
            d.today = lambda: self.TODAY
            self.assertTrue(d.maybe_scan())
        self.assertEqual(got["today"], self.TODAY)

    def test_scan_show_runs_through_the_command_line(self):
        import io as _io
        self.scan_now()
        out = _io.StringIO()
        self.assertEqual(_cli_main(["--root", str(self.root), "scan", "show"], out=out), 0)
        self.assertIn("S-0001", out.getvalue())


class ScanDeprecatedTests(ScanBase):
    """Point 2: deprecated code, found by a MARKER in the named thing's own comment or docstring line, each
    finding with its line."""

    def test_an_unimported_module_is_found_and_an_imported_one_is_not(self):
        self.write("umwayi/lonely_a.py", "VALUE_A = 1\n")
        self.write("umwayi/base_a.py", "VALUE_B = 2\n")
        self.write("umwayi/user_a.py", "from umwayi.base_a import VALUE_B\n\nprint(VALUE_B)\n")
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertIn("unused-module:umwayi/lonely_a.py", keys)
        self.assertNotIn("unused-module:umwayi/base_a.py", keys)
        lonely = next(f for f in report["findings"] if f["key"] == "unused-module:umwayi/lonely_a.py")
        self.assertEqual((lonely["rule"], lonely["named_in"]), ("a", 0))

    def test_a_function_named_by_its_own_test_is_used_and_a_function_named_nowhere_is_found(self):
        self.write("umwayi/only_b.py", "def only_here_b():\n    return 1\n")
        self.write("tests/test_only_b.py", "from umwayi.only_b import only_here_b\n\n\ndef test_it():\n"
                                            "    assert only_here_b() == 1\n")
        self.write("umwayi/nowhere_b.py", "def nowhere_fn_b():\n    return 1\n")
        self.write("umwayi/used_b.py", "def shared_b():\n    return 2\n")
        self.write("umwayi/caller_b.py", "from umwayi.used_b import shared_b\n\n\ndef use_shared_b():\n"
                                         "    return shared_b()\n")
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertNotIn("unused-def:umwayi/only_b.py:only_here_b", keys)
        self.assertIn("unused-def:umwayi/nowhere_b.py:nowhere_fn_b", keys)
        self.assertNotIn("unused-def:umwayi/used_b.py:shared_b", keys)

    def test_a_deprecated_word_with_a_passed_date_is_found_and_a_future_one_is_not(self):
        self.write("umwayi/past_c.py", '"""Legacy shim, remove after 2020-01-01."""\n\n\ndef past_fn():\n    return 1\n')
        self.write("umwayi/future_c.py", '"""Temporary shim, remove after 2099-01-01."""\n\n\ndef future_fn():\n    return 2\n')
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertIn("deprecated:umwayi/past_c.py:past_c", keys)
        self.assertFalse(any(k.startswith("deprecated:umwayi/future_c") for k in keys), keys)
        past = next(f for f in report["findings"] if f["key"] == "deprecated:umwayi/past_c.py:past_c")
        self.assertEqual(past["rule"], "c")

    def test_plain_prose_about_old_things_is_not_deprecated(self):
        self.write("umwayi/prose_c.py", '"""Reads the old rows until the new ones arrive (2020-01-01)."""\n\n\n'
                                        "def prose_fn():\n    return 3\n")
        self.write("umwayi/until_c.py", '"""Kept until 2020-01-01, then remove."""\n\n\ndef until_fn():\n    return 4\n')
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertFalse(any(k.startswith("deprecated:umwayi/prose_c") for k in keys), keys)
        self.assertIn("deprecated:umwayi/until_c.py:until_c", keys)

    def test_a_marker_in_the_named_things_own_comment_is_found_with_its_line(self):
        self.write("umwayi/mark_c.py", "# Deprecated: use new_mark_fn instead.\n"
                                       "def mark_fn():\n    return 1\n")
        self.write("umwayi/markdoc_c.py", '"""Temporary: will go away."""\n\n\ndef markdoc_fn():\n    return 2\n')
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertIn("deprecated:umwayi/mark_c.py:mark_fn", keys)
        self.assertIn("deprecated:umwayi/markdoc_c.py:markdoc_c", keys)
        found = next(f for f in report["findings"] if f["key"] == "deprecated:umwayi/mark_c.py:mark_fn")
        self.assertEqual(found["line"], 1)
        self.assertIn("Deprecated: use new_mark_fn instead.", found["detail"])
        doc_found = next(f for f in report["findings"] if f["key"] == "deprecated:umwayi/markdoc_c.py:markdoc_c")
        self.assertEqual(doc_found["line"], 1)

    def test_a_word_list_a_string_a_regex_and_a_variable_name_are_not_markers(self):
        self.write("umwayi/words_c.py", 'WORDS = ("deprecated", "legacy", "temporary")\n\n\n'
                                        'NOTE = "call legacy_shim at startup"\n\n\n'
                                        'RX = "deprecated\\\\s*:"\n\n\n'
                                        'deprecated = 1\n\n\n'
                                        'def words_fn():\n    return (WORDS, NOTE, RX, deprecated)\n')
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertFalse(any(k.startswith("deprecated:umwayi/words_c") for k in keys), keys)

    def test_the_scan_never_reports_itself_or_its_own_words(self):
        self.write("umwayi/scan.py", '"""Deprecated: the scan word list lives here."""\n\n\n'
                                     'WORDS = ("deprecated", "legacy")\n')
        self.write("umwayi/other_c.py", '"""Deprecated: the other module says so itself."""\n\n\n'
                                        "def other_fn():\n    return 1\n")
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertFalse(any(k.startswith("deprecated:umwayi/scan.py") for k in keys), keys)
        self.assertIn("deprecated:umwayi/other_c.py:other_c", keys)

    def test_a_setting_no_example_doc_or_test_sets_is_found(self):
        self.write("umwayi/switch_d.py", "import os\n\n\ndef read_it():\n    return os.getenv('UMWAYI_MADE_SWITCH')\n")
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertIn("unset-switch:UMWAYI_MADE_SWITCH", keys)
        self.write("autonomy.example.yaml", "# UMWAYI_MADE_SWITCH: true\n")
        again = self.scan_now()
        self.assertNotIn("unset-switch:UMWAYI_MADE_SWITCH", {f["key"] for f in again["findings"]})

    def test_a_test_file_in_no_shard_is_found(self):
        self.write("tests/test_nosuch_shard.py", "def test_nothing():\n    assert True\n")
        report = self.scan_now()
        self.assertIn("unsharded-test:tests/test_nosuch_shard.py", {f["key"] for f in report["findings"]})
        assign = json.loads((self.root / "tools" / "ci_shards.json").read_text(encoding="utf-8"))
        assign["files"]["tests/test_nosuch_shard.py"] = {"shard": 1, "seconds": 0.1}
        (self.root / "tools" / "ci_shards.json").write_text(json.dumps(assign), encoding="utf-8")
        again = self.scan_now()
        self.assertNotIn("unsharded-test:tests/test_nosuch_shard.py", {f["key"] for f in again["findings"]})


class ScanHarmTests(ScanBase):
    """Point 3: harm, counted from the records, never judged by a helper."""

    def three_blocks(self):
        self.blocked("G-0001", "T-01", at="2026-12-14T10:00:00Z", state="failed")
        self.blocked("G-0001", "T-02", at="2026-12-13T10:00:00Z", state="needs owner", reason="fix_cap")
        self.blocked("G-0002", "T-01", at="2026-12-12T10:00:00Z", state="in review", reason="checked")

    def test_a_rule_blocked_three_times_on_two_tasks_is_a_harm_candidate(self):
        self.three_blocks()
        findings, evidence, step1 = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)
        self.assertTrue(step1)
        harm = next(f for f in findings if f["key"] == "rule-harm:ok-read")
        self.assertEqual(evidence["rule-harm:ok-read"]["harms"], 3)
        self.assertEqual(evidence["rule-harm:ok-read"]["tasks"], 3)
        self.assertIn("no real catch", harm["detail"])
        report = self.scan_now()
        self.assertIn("rule-harm:ok-read", {f["key"] for f in report["findings"]})

    def test_an_owner_no_is_a_real_catch(self):
        self.three_blocks()
        self.event("G-0002", "T-01", 2, self.AT, "approval_answered", {"kind": "task", "answer": "no"})
        findings, _evidence, _step1 = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)
        self.assertNotIn("rule-harm:ok-read", {f["key"] for f in findings})

    def test_a_never_file_in_the_blocked_call_is_a_real_catch(self):
        self.blocked("G-0001", "T-01", state="failed")
        self.blocked("G-0002", "T-01", state="failed")
        self.event("G-0003", "T-01", 1, self.AT, "fix_try",
                   {"try_n": 1, "result": "failed", "cause": "fix_scope", "path": "umwayi/watched.py"},
                   state="failed")
        self.event("G-0003", "T-01", 2, self.AT, "fix_try",
                   {"try_n": 2, "result": "failed", "cause": "tool_blocked_by_rule",
                    "blocked": {"rule": "ok-read", "answer": "No", "type": "tool_read_file"}}, state="failed")
        findings, _evidence, _step1 = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)
        self.assertNotIn("rule-harm:ok-read", {f["key"] for f in findings})

    def test_a_helper_or_a_file_cannot_raise_the_count_by_writing_text(self):
        self.three_blocks()
        before = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)[1]["rule-harm:ok-read"]
        self.write("docs/made-note.md", "## 2026-12-14\nBlocked: rule ok-read G-0009 T-09 did harm.\n")
        self.event("G-0009", "T-09", 1, self.AT, "output", {"lines": 1, "bytes": 20, "skipped": 0})
        self.write("tests/test_made_claim.py", "WORD = 'Blocked: rule ok-read'\n\n\ndef test_claim():\n"
                                                "    assert 'rule ok-read' in WORD\n")
        after = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)[1]["rule-harm:ok-read"]
        self.assertEqual((before["harms"], before["tasks"]), (after["harms"], after["tasks"]))
        self.assertEqual((after["harms"], after["tasks"]), (3, 3))

    def test_a_queue_title_saying_blocked_raises_no_count(self):
        from umwayi import taskqueue
        self.three_blocks()
        before = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)[1]["rule-harm:ok-read"]
        taskqueue.add(self.root, "task", "Blocked: rule ok-read needs a look [G-0009 T-09]",
                      "A queue title is free text, never evidence.", self.TODAY)
        after = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)[1]["rule-harm:ok-read"]
        self.assertEqual((before["harms"], before["tasks"]), (after["harms"], after["tasks"]))
        self.assertEqual((after["harms"], after["tasks"]), (3, 3))

    def test_a_guard_blocked_three_times_on_two_tasks_is_a_harm_candidate(self):
        for goal, task in (("G-0001", "T-01"), ("G-0001", "T-02"), ("G-0002", "T-01")):
            self.event(goal, task, 1, self.AT, "stopped", {"reason": "repair_time"}, state="failed")
        findings, _evidence, _step1 = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)
        self.assertIn("guard-harm:REPAIR_S", {f["key"] for f in findings})

    def test_a_check_that_failed_every_time_and_a_cause_that_never_passed(self):
        for n, (goal, task) in enumerate((("G-0001", "T-01"), ("G-0002", "T-01")), start=1):
            self.event(goal, task, n, self.AT, "guide_check",
                       {"verdict": "reject", "why": "checks", "checks": [1]}, state="failed")
            self.event(goal, task, n + 2, self.AT, "fix_try",
                       {"try_n": 1, "result": "failed", "cause": "agent_timeout"}, state="failed")
        findings, _evidence, _step1 = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)
        keys = {f["key"] for f in findings}
        self.assertIn("check-harm:guide_check:checks", keys)
        self.assertIn("fix-cause-harm:agent_timeout", keys)

    def test_an_accepted_check_and_a_passed_cause_are_no_harm(self):
        self.event("G-0001", "T-01", 1, self.AT, "guide_check",
                   {"verdict": "accept", "why": "checks", "checks": [1]}, state="merged", reason="observed")
        self.event("G-0002", "T-01", 1, self.AT, "guide_check",
                   {"verdict": "reject", "why": "checks", "checks": [2]}, state="failed")
        self.event("G-0002", "T-01", 2, self.AT, "fix_try",
                   {"try_n": 1, "result": "failed", "cause": "agent_timeout"}, state="failed")
        self.event("G-0003", "T-01", 1, self.AT, "fix_try",
                   {"try_n": 1, "result": "failed", "cause": "agent_timeout"}, state="merged", reason="observed")
        self.event("G-0003", "T-01", 2, self.AT, "fix_try", {"try_n": 1, "result": "passed"},
                   state="merged", reason="observed")
        findings, _evidence, _step1 = _scan.find_harm(self.root, _scan.Budget(), self.TODAY)
        keys = {f["key"] for f in findings}
        self.assertNotIn("check-harm:guide_check:checks", keys)
        self.assertNotIn("fix-cause-harm:agent_timeout", keys)


class ScanFixTests(ScanBase):
    """Point 4: what becomes of a finding when the owner turns scan_fixes on. One queue row per finding, at
    most five; a rule or guard harm becomes an amendment proposal instead, in shadow. With the switch off
    nothing queues and nothing files."""

    def test_a_row_names_the_scan_prefix_the_key_and_the_proof(self):
        self.fixes()
        self.write("umwayi/gone_e.py", "def gone_fn_e():\n    return 1\n")
        report = self.scan_now()
        self.assertEqual(len(report["rows_added"]), 2)
        row = next(r for r in self.rows() if "[unused-module:umwayi/gone_e.py]" in r.title)
        self.assertTrue(row.title.startswith("Scan:"))
        self.assertIn("umwayi/gone_e.py", row.recommendation)
        self.assertIn("no longer reports unused-module:umwayi/gone_e.py", row.recommendation)
        self.assertIn("tests of the code around it pass", row.recommendation)

    def test_at_most_five_new_rows_per_scan_and_no_second_row(self):
        self.fixes()
        for n in range(7):
            self.write(f"umwayi/spare_{n}.py", f"def spare_fn_{n}():\n    return {n}\n")
        first = self.scan_now()
        self.assertEqual(len(first["rows_added"]), 5)
        second = self.scan_now()
        self.assertEqual(len(second["rows_added"]), 5)
        third = self.scan_now()
        self.assertEqual(len(third["rows_added"]), 4)
        fourth = self.scan_now()
        self.assertEqual(fourth["rows_added"], [])
        seen = []
        for r in self.rows():
            m = _re.search(r"\[(unused-[a-z]+:[^\]]+)\]", r.title)
            if m:
                seen.append(m.group(1))
        self.assertEqual(len(seen), len(set(seen)), seen)

    def test_a_rule_harm_becomes_an_amendment_proposal_and_changes_no_rule(self):
        self.fixes()
        self.blocked("G-0001", "T-01", state="failed")
        self.blocked("G-0001", "T-02", state="failed")
        self.blocked("G-0002", "T-01", state="failed")
        before = (self.root / "rules.yaml").read_bytes()
        report = self.scan_now()
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)
        self.assertEqual(len(report["amendments"]), 1)
        record = amend.show(self.root, report["amendments"][0])
        self.assertEqual((record["target_kind"], record["target"], record["by"]), ("rule", "ok-read", "scan"))
        self.assertNotIn("rule-harm", " ".join(r.title for r in self.rows()))
        self.assertIn("rule-harm:ok-read", {f["key"] for f in report["findings"]})
        again = self.scan_now()
        self.assertEqual(again["amendments"], [])

    def test_a_guard_harm_becomes_an_amendment_proposal(self):
        self.fixes()
        for goal, task in (("G-0001", "T-01"), ("G-0001", "T-02"), ("G-0002", "T-01")):
            self.event(goal, task, 1, self.AT, "stopped", {"reason": "repair_time"}, state="failed")
        report = self.scan_now()
        targets = [amend.show(self.root, aid)["target"] for aid in report["amendments"]]
        self.assertIn("REPAIR_S", targets)
        self.assertTrue(all(amend.show(self.root, aid)["target_kind"] == "guard" for aid in report["amendments"]))
        self.assertNotIn("guard-harm", " ".join(r.title for r in self.rows()))

    def test_the_panel_tells_a_guard_request_from_a_quiet_weakening(self):
        self.assertTrue(amend.pr_names_amendment("Some words\nAmendment: A-0001\nMore words", "A-0001"))
        self.assertFalse(amend.pr_names_amendment("Some words\nMore words", "A-0001"))
        self.assertFalse(amend.pr_names_amendment("Amendment: A-0002", "A-0001"))


class ScanLoopTests(ScanBase):
    """Point 5: the scan closes its own loop. Gone keys close rows; still-there keys are said once; twice
    failed keys are left for the owner with no third goal."""

    def packet_task(self, goal, task, files, state="failed"):
        d = self.root / ".umwayi" / "goals" / goal
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{task}.json").write_text(json.dumps({"id": task, "state": state, "reason": "agent_timeout",
                                                    "packet": {"files": files}}), encoding="utf-8")

    def test_a_key_that_is_gone_closes_its_row_and_names_the_pull_request(self):
        self.fixes()
        self.write("umwayi/temp_f.py", "def temp_fn_f():\n    return 1\n")
        first = self.scan_now()
        self.assertEqual(len(first["rows_added"]), 2)
        self.event("G-0009", "T-01", 1, self.AT, "fix_publish",
                   {"pr": 42, "tip": "a" * 40}, state="merged", reason="observed")
        (self.root / "umwayi" / "temp_f.py").unlink()
        second = self.scan_now()
        gone = [r for r in self.rows() if r.id in first["rows_added"]]
        self.assertTrue(gone)
        for row in gone:
            self.assertEqual(row.status, "closed", row)
        self.assertIn("pull request #42", self.logbook_text())
        self.assertIn("unused-module:umwayi/temp_f.py", second.get("closed", []))

    def test_a_key_still_there_after_its_goal_merged_is_said_once(self):
        self.fixes()
        self.write("umwayi/stay_g.py", "def stay_fn_g():\n    return 1\n")
        self.scan_now()
        self.packet_task("G-0009", "T-01", ["umwayi/stay_g.py"], state="merged")
        self.scan_now()
        line = "The scan still reports unused-module:umwayi/stay_g.py after its goal merged"
        self.assertEqual(self.logbook_text().count(line), 1)
        self.scan_now()
        self.assertEqual(self.logbook_text().count(line), 1)
        row = next(r for r in self.rows() if "[unused-module:umwayi/stay_g.py]" in r.title)
        self.assertEqual(row.status, "open")

    def test_two_failed_goals_for_a_key_start_no_third(self):
        self.fixes()
        self.write("umwayi/cursed_h.py", "def cursed_fn_h():\n    return 1\n")
        self.scan_now()
        self.packet_task("G-0001", "T-01", ["umwayi/cursed_h.py"], state="failed")
        self.packet_task("G-0002", "T-01", ["umwayi/cursed_h.py"], state="failed")
        second = self.scan_now()
        self.assertIn("unused-module:umwayi/cursed_h.py", second.get("no_third", []))
        third = self.scan_now()
        self.assertEqual(third["rows_added"], [])
        lines = _scan.show_lines(self.root)
        self.assertTrue(any("left for the owner" in line and "unused-module:umwayi/cursed_h.py" in line
                            for line in lines), lines)


class ScanKeepTests(ScanBase):
    """Point 6: kept on purpose. A kept key is never reported or queued again and shows in `scan show`."""

    def test_a_kept_key_is_silent_and_shows(self):
        self.write("umwayi/kept_i.py", "def kept_fn_i():\n    return 1\n")
        _scan.keep(self.root, "unused-module:umwayi/kept_i.py", "used by a later plan", "owner", self.TODAY)
        _scan.keep(self.root, "unused-def:umwayi/kept_i.py:kept_fn_i", "used by a later plan", "owner", self.TODAY)
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertNotIn("unused-module:umwayi/kept_i.py", keys)
        self.assertNotIn("unused-def:umwayi/kept_i.py:kept_fn_i", keys)
        self.assertEqual(report["rows_added"], [])
        self.assertIn("unused-module:umwayi/kept_i.py", report["kept_skipped"])
        lines = _scan.show_lines(self.root)
        self.assertTrue(any("kept on purpose" in line and "unused-module:umwayi/kept_i.py" in line
                            for line in lines), lines)
        with self.assertRaises(_scan.ScanError):
            _scan.keep(self.root, "not a key!", "why", "owner", self.TODAY)


class ScanNeverTests(ScanBase):
    """Point 7: never a finding. The never list, owner files, guard lists, watched, workflows, safety files,
    secrets, the journal, generated files and third party code."""

    def test_the_never_list_is_pinned(self):
        self.assertEqual(_scan.NEVER_FILES, ("rules.yaml", "autonomy.yaml", "guidance.yaml", "units.yaml",
                                             "agents.yaml", "main-goal.md", "queue.md", "LOGBOOK.md",
                                             "umwayi/watched.py", "umwayi/blocklist.py", "umwayi/seatbelt.py",
                                             "umwayi/enforce.py", "umwayi/kill.py"))
        self.assertEqual(_scan.NEVER_DIRS, (".umwayi", "workflows", ".github", "node_modules", ".venv", "site",
                                            "adapters", "ui/dist", "__pycache__"))

    def test_never_places_yield_no_finding(self):
        self.write("umwayi/watched.py", '"""Temporary watcher, remove after 2020-01-01."""\n\n\ndef watched_old():\n'
                                        "    return 1\n")
        self.write("workflows/made.yaml", "name: made workflow calling watched_old\n")
        self.write("umwayi/old_secret.py", "TOKEN_VALUE = 1\n")
        self.write("main-goal.md", "A main goal naming watched_old.\n")
        report = self.scan_now()
        self.assertEqual(report["findings"], [])

    def test_evidence_about_a_rule_proposes_only_through_step_1(self):
        self.fixes()
        self.blocked("G-0001", "T-01", state="failed")
        self.blocked("G-0001", "T-02", state="failed")
        self.blocked("G-0002", "T-01", state="failed")
        report = self.scan_now()
        self.assertIn("rule-harm:ok-read", {f["key"] for f in report["findings"]})
        self.assertEqual(len(report["amendments"]), 1)
        self.assertFalse(any("rule-harm" in r.title for r in self.rows()))


class ScanHonestTests(ScanBase):
    """Point 8: honest limits. Strings, entry points and doc commands count as used; every unused finding
    says the guess is a guess."""

    def test_names_in_cli_workflows_and_strings_are_used(self):
        self.write("umwayi/cli.py", "COMMANDS = ('entry_fn_j',)\n")
        self.write("umwayi/entry_j.py", "def entry_fn_j():\n    return 1\n")
        self.write("workflows/made_j.yaml", "run: workflow_fn_j\n")
        self.write("umwayi/flow_j.py", "def workflow_fn_j():\n    return 2\n")
        self.write("umwayi/str_j.py", "NOTE = 'call string_fn_j at startup'\n\n\ndef string_fn_j():\n    return 3\n")
        self.write("umwayi/truly_k.py", "def truly_alone_k():\n    return 4\n")
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertNotIn("unused-def:umwayi/entry_j.py:entry_fn_j", keys)
        self.assertNotIn("unused-def:umwayi/flow_j.py:workflow_fn_j", keys)
        self.assertNotIn("unused-def:umwayi/str_j.py:string_fn_j", keys)
        self.assertIn("unused-def:umwayi/truly_k.py:truly_alone_k", keys)

    def test_every_unused_finding_says_it_is_a_guess(self):
        self.write("umwayi/guess_l.py", "def guess_fn_l():\n    return 1\n")
        report = self.scan_now()
        unused = [f for f in report["findings"] if f["kind"] in ("unused-module", "unused-def")]
        self.assertTrue(unused)
        for f in unused:
            self.assertIn("guess", f["detail"].lower(), f)
        self.assertTrue(any("guess" in line.lower() for line in report["limits"]), report["limits"])

    def test_every_way_a_name_is_reached_counts_as_used(self):
        self.write("umwayi/reached_m.py",
                   "def via_getattr_m():\n    return 1\n\n\n"
                   "def via_dispatch_m():\n    return 2\n\n\n"
                   "def listed_m():\n    return 3\n\n\n"
                   "__all__ = ['listed_m']\n")
        self.write("umwayi/caller_m.py",
                   "import umwayi.reached_m as _rm\n\n\n"
                   "HANDLERS = {'go': _rm.via_dispatch_m}\n\n\n"
                   "def run():\n"
                   "    return getattr(_rm, 'via_getattr_m')()() if False else HANDLERS['go']()\n")
        self.write("docs/reached_m.md", "The doc names via_getattr_m and via_dispatch_m.\n")
        self.write("umwayi/decorated_m.py",
                   "REGISTRY = {}\n\n\n"
                   "def register(fn):\n"
                   "    REGISTRY[fn.__name__] = fn\n"
                   "    return fn\n\n\n"
                   "@register\n"
                   "def decorated_fn_m():\n    return 4\n")
        self.write("umwayi/priv_m.py",
                   "def _priv_fn_m():\n    return 5\n\n\n"
                   "def test_helper_m():\n    return 6\n\n\n"
                   "def TestHelper_m():\n    return 7\n\n\n"
                   "def __dunder_m__():\n    return 8\n")
        self.write("umwayi/selfuse_m.py",
                   "def helper_m():\n    return 9\n\n\n"
                   "def driver_m():\n    return helper_m()\n")
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        for name in ("via_getattr_m", "via_dispatch_m", "listed_m", "decorated_fn_m",
                     "_priv_fn_m", "test_helper_m", "TestHelper_m", "__dunder_m__", "helper_m"):
            self.assertFalse(any(k.endswith(":" + name) for k in keys), (name, keys))

    def test_a_substring_is_not_a_use(self):
        self.write("umwayi/substr_m.py", "def run_scan():\n    return 1\n")
        self.write("umwayi/other_substr_m.py", "run_scanx = 1\n")
        report = self.scan_now()
        keys = {f["key"] for f in report["findings"]}
        self.assertIn("unused-def:umwayi/substr_m.py:run_scan", keys)


# ---------------------------------------------------------------------------
# Muse try 6, step 19 (Q-0616, 2026-12-15): an open budget mode the owner turns on.
#
# One key in the owner's units.yaml, under limits: mode: open. Absent or capped
# means today's behaviour exactly; any other value refuses the file. In open mode
# no run is refused, no task failed, no goal stopped and no ask raised because a
# counted budget is spent or too small; a run starts with the per-run cap. Every
# counted-budget gate reads the one switch budget.limited(units).

from umwayi import budget as _budget19  # noqa: E402
from umwayi import goal as _goal19  # noqa: E402
from umwayi import goalbudget as _goalbudget19  # noqa: E402
from umwayi import goalloop as _loop19  # noqa: E402
from umwayi import goalrun as _gr19  # noqa: E402
from umwayi import goalstate as _gs19  # noqa: E402
from umwayi import logbook as _logbook19  # noqa: E402
from umwayi import units as _units19  # noqa: E402
from umwayi.errors import ConfigError as _ConfigError19  # noqa: E402
from deploy import driver as _driver19  # noqa: E402
from deploy import notify as _notify19  # noqa: E402
from tests.goal import goalsupport as _goalsupport19  # noqa: E402

_OPEN_DAY = "2026-12-15"

_OPEN_UNITS_HEAD = """\
version: 1
limits:
  per_run: 100
  per_day: 150
"""


def _open_units(mode=None):
    """A minimal units.yaml text with the given limits.mode (None: absent)."""
    text = _OPEN_UNITS_HEAD
    if mode is not None:
        text += f"  mode: {mode}\n"
    return text


def _open_ledger(root, day, runs=((1, 100), (2, 100))):
    """Reserve entries of UU each on day, through the checked writer."""
    for n, uu in runs:
        run = f"{n:016x}"
        micros = uu * 10000
        _logbook19.append(root, _logbook19.Entry(
            day, _budget19.SOURCE,
            f"Reserved run {run} for agent helper (claude-code): {micros} micros ({uu} UU)",
            "a test reservation", "nothing ran"))


class OpenModeSwitchTests(unittest.TestCase):
    """Step 19 point 1: the switch. Absent or capped means capped; open means open; anything else refuses."""

    def test_absent_mode_is_capped(self):
        u, problems = _units19.check_text(_open_units(), _OPEN_DAY)
        self.assertEqual(problems, [])
        self.assertEqual(u.mode, "capped")
        self.assertFalse(u.mode_given)
        self.assertTrue(_budget19.limited(u))

    def test_capped_mode_is_capped(self):
        u, problems = _units19.check_text(_open_units("capped"), _OPEN_DAY)
        self.assertEqual(problems, [])
        self.assertTrue(_budget19.limited(u))

    def test_open_mode_is_open(self):
        u, problems = _units19.check_text(_open_units("open"), _OPEN_DAY)
        self.assertEqual(problems, [])
        self.assertEqual(u.mode, "open")
        self.assertTrue(u.mode_given)
        self.assertFalse(_budget19.limited(u))

    def test_any_other_mode_refuses_the_file(self):
        _u, problems = _units19.check_text(_open_units("off"), _OPEN_DAY)
        self.assertTrue(any("mode must be one of" in p.message for p in problems))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "units.yaml").write_text(_open_units("off"), encoding="utf-8")
            with self.assertRaises(_ConfigError19):
                _units19.load(root, _OPEN_DAY)

    def test_unknown_limit_key_still_refused_as_today(self):
        _u, problems = _units19.check_text(_OPEN_UNITS_HEAD + "  bogus: 3\n", _OPEN_DAY)
        self.assertEqual(len(problems), 1)
        self.assertIn("is not a limit", problems[0].message)

    def test_state_tracks_mode_only_when_given(self):
        u, _ = _units19.check_text(_open_units(), _OPEN_DAY)
        self.assertNotIn("limits.mode", u.state())
        u, _ = _units19.check_text(_open_units("capped"), _OPEN_DAY)
        self.assertEqual(u.state()["limits.mode"], "capped")
        u, _ = _units19.check_text(_open_units("open"), _OPEN_DAY)
        self.assertEqual(u.state()["limits.mode"], "open")

    def test_validate_names_mode_only_when_given(self):
        for text, marked in ((_open_units(), False), (_open_units("capped"), True), (_open_units("open"), True)):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "units.yaml").write_text(text, encoding="utf-8")
                code, lines = _units19.validate(root, _OPEN_DAY)
                self.assertEqual(code, 0)
                self.assertEqual("; mode" in lines[0], marked, text)


class OpenModeLiftTests(_goalsupport19.GoalCase):
    """Step 19 point 2: what open mode lifts. A spent counted budget starts the next run with the per-run cap."""

    def _write_units(self, mode=None):
        (self.root / "units.yaml").write_text(_open_units(mode), encoding="utf-8")

    def _capped_ledger(self):
        u, _ = _units19.check_text(_open_units("capped"), _OPEN_DAY)
        led = _budget19.Ledger(reserves={
            "a" * 16: _budget19.Reserve("a" * 16, "helper", "claude-code", 1000000, _OPEN_DAY),
            "b" * 16: _budget19.Reserve("b" * 16, "helper", "claude-code", 1000000, _OPEN_DAY)})
        return u, led

    def test_fit_capped_refuses_over_day_open_starts(self):
        u, led = self._capped_ledger()
        refused = _budget19.fit(led, u, "helper", "claude-code", _OPEN_DAY)
        self.assertFalse(refused.ok)
        self.assertEqual(refused.limit, "per_day")
        u_open, _ = _units19.check_text(_open_units("open"), _OPEN_DAY)
        passed = _budget19.fit(led, u_open, "helper", "claude-code", _OPEN_DAY)
        self.assertTrue(passed.ok)
        self.assertIsNone(passed.limit)
        self.assertEqual(passed.need, 100 * 10000)  # the per-run cap is still reserved

    def _run_of(self, goal, task="T-01"):
        lines = []
        env = _gr19.Env(self.root, clock=self.clock, out=lines.append)
        return _gr19._Run(env, goal, task), lines

    def test_step_budget_day_spent_open_starts_with_per_run(self):
        goal = self.approved(n=2)
        self._write_units("open")
        run, lines = self._run_of(goal)
        day = run.env.when()
        _open_ledger(self.root, day)
        cap, _before = run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)
        self.assertTrue(any("day budget is spent" in line and "mode is open" in line for line in lines), lines)
        self.assertTrue(any(e.source == _budget19.OPEN_SOURCE for e in self.entries()))

    def test_step_budget_day_spent_capped_asks(self):
        goal = self.approved(n=2)
        self._write_units("capped")
        run, _lines = self._run_of(goal)
        _open_ledger(self.root, run.env.when())
        with self.assertRaises(_gr19._Done) as got:
            run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual((got.exception.outcome.exit, got.exception.outcome.state, got.exception.outcome.word),
                         (3, "needs owner", "budget_said_ask"))

    def test_step_budget_task_spent_open_starts_with_per_run(self):
        """G-0597: while some of the task budget is left, open mode starts the run with the per-run cap."""
        goal = self.approved(n=1)
        self._write_units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=10)
        run, lines = self._run_of(goal)
        cap, _before = run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)
        self.assertEqual(lines, ["Goal G-0001 task T-01: the task budget has 20 UU left of 30 UU, less than the per-run cap of 100 UU, and the budget mode is open "  # G-0655: the line says 'less than the per-run cap', it never said 'under' it and then started with the cap
                                 "(limits.mode is open in units.yaml), so the budget does not hold the run to what is left"])

    def test_step_budget_task_fully_spent_open_starts_with_per_run(self):
        """G-0694a (owner decision 2026-12-26; was G-0597 Q-1291, which ended the task): nothing left in open mode: the run starts with the per-run cap."""
        goal = self.approved(n=1)
        self._write_units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        run, lines = self._run_of(goal)
        cap, _before = run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)
        self.assertFalse(any("no further run starts" in line for line in lines), lines)

    def test_step_budget_task_spent_capped_fails(self):
        goal = self.approved(n=1)
        self._write_units("capped")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        run, _lines = self._run_of(goal)
        with self.assertRaises(_gr19._Done) as got:
            run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual((got.exception.outcome.exit, got.exception.outcome.state, got.exception.outcome.word),
                         (2, "failed", "task_budget_spent"))

    def test_step_budget_goal_spent_open_does_not_stop(self):
        goal = self.approved(n=1, goal_budget=50)
        self._write_units("open")
        self.move(goal, "T-01", "running", "start")
        from umwayi import goallog as _goallog19b
        w = _goallog19b.Writer(_gs19.events_path(self.root, goal, "T-01"), self.clock).open()
        w.append("check_result", {"n": 1, "verdict": "fail"})
        self.move(goal, "T-01", "failed", "tester", spent_uu=30)
        from umwayi import goalfix as _goalfix19
        self.assertEqual(_goalfix19.read_fix(self.root, goal, "T-01")["fix"]["try_n"], 1)
        env = _gr19.Env(self.root, clock=self.clock, out=lambda text: None)
        fix = _gr19._FixRun(env, goal, "T-01")
        cap, _before = fix.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)
        self.assertFalse(_gs19.read_goal(self.root, goal)["stopped"])

    def test_plan_step_budget_open_starts_with_per_run(self):
        goal = self.approved(n=2)
        self._write_units("open")
        lines = []
        env = _gr19.Env(self.root, clock=self.clock, out=lines.append)
        plan = _gr19._PlanRun(env, goal)
        _open_ledger(self.root, plan.env.when())
        cap, _before = plan.step_budget("guide", "claude-guide", "claude-code")
        self.assertEqual(cap, 100)
        self.assertTrue(any("day budget is spent" in line and "mode is open" in line for line in lines), lines)

    def test_replan_cap_open_runs_again(self):
        goal = self.approved(n=2)
        self._write_units("open")
        lines = []
        env = _gr19.Env(self.root, clock=self.clock, out=lines.append)
        plan = _gr19._PlanRun(env, goal)
        _open_ledger(self.root, plan.env.when())
        cap, before = plan.replan_cap("claude-guide", "claude-code", 20)
        self.assertEqual(cap, 100)
        self.assertIsNotNone(before)
        self.assertTrue(any("plan budget is spent" in line and "mode is open" in line for line in lines), lines)

    def test_replan_cap_capped_stays_refused(self):
        goal = self.approved(n=2)
        self._write_units("capped")
        lines = []
        env = _gr19.Env(self.root, clock=self.clock, out=lines.append)
        plan = _gr19._PlanRun(env, goal)
        _open_ledger(self.root, plan.env.when())
        self.assertEqual(plan.replan_cap("claude-guide", "claude-code", 20), (None, None))

    def test_budget_block_open_never_blocks(self):
        goal = self.approved(n=2)
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        self.assertEqual(_gr19.budget_block(self.root, goal, "T-01"), "task")
        self._write_units("open")
        self.assertIsNone(_gr19.budget_block(self.root, goal, "T-01"))


class OpenModeNeverLiftsTests(unittest.TestCase):
    """Step 19 point 3: what open mode never lifts."""

    def test_per_run_still_caps(self):
        u, problems = _units19.check_text(_open_units("open"), _OPEN_DAY)
        self.assertEqual(problems, [])
        self.assertIsNone(_budget19.cap_problem(u, 100))
        self.assertIsNotNone(_budget19.cap_problem(u, 101))

    def test_agents_gate_file_is_byte_equal(self):
        import subprocess as _subprocess19
        head = _subprocess19.run(["git", "-C", str(REPO), "show", "HEAD:umwayi/agents.py"],
                                 capture_output=True, check=True).stdout
        self.assertEqual(Path(REPO, "umwayi", "agents.py").read_bytes(), head)

    def test_free_credit_stop_line_still_refuses(self):
        text = (_open_units("open") + "providers:\n  muse:\n    cost_kind: free_credits\n"
                "    limit:\n      credits_uu: 1000\n    acceptance:\n"
                "      accepted_free: true\n      date: 2026-11-24\n      amount_uu: 1000\n      source: owner\n")
        u, problems = _units19.check_text(text, _OPEN_DAY)
        self.assertEqual(problems, [], problems)
        self.assertEqual(_units19.stop_gate(u.providers["muse"], left_uu=40), ("no", "credits_low"))

    def test_fix_cap_is_still_three(self):
        from umwayi import goalfix as _goalfix19b
        self.assertEqual(_goalfix19b.MAX_TRIES, 3)

    def test_goalbudget_maths_unchanged(self):
        self.assertEqual(_goalbudget19.next_cap(0, 80, 100, 50), (0, "task"))
        self.assertEqual(_goalbudget19.cap(30, 80, 100, 50), 30)


class OpenModeRecordsTests(_goalsupport19.GoalCase):
    """Step 19 point 4: everything is still recorded, and the over-spend shows plainly."""

    def _write_units(self, mode=None):
        (self.root / "units.yaml").write_text(_open_units(mode), encoding="utf-8")

    def test_status_says_open_and_marks_limits(self):
        self._write_units("open")
        code, lines = _budget19.status(self.root, _OPEN_DAY, _OPEN_DAY)
        self.assertEqual(code, 0)
        self.assertIn("OPEN MODE", lines[0])
        per_day = next(line for line in lines if line.startswith("per_day:"))
        self.assertIn("(not enforced: open mode)", per_day)
        per_run = next(line for line in lines if line.startswith("per_run:"))
        self.assertNotIn("not enforced", per_run)

    def test_status_capped_is_unchanged(self):
        self._write_units("capped")
        code, lines = _budget19.status(self.root, _OPEN_DAY, _OPEN_DAY)
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], f"Budget for {_OPEN_DAY} (1 UU is one US cent of estimated list price; "
                                   "a subscription is not billed by it)")
        self.assertFalse(any("not enforced" in line or "OPEN MODE" in line for line in lines))

    def test_ledger_ignores_open_entries(self):
        self._write_units("open")
        _open_ledger(self.root, _OPEN_DAY)
        _logbook19.append(self.root, _logbook19.Entry(
            _OPEN_DAY, _budget19.OPEN_SOURCE, "a pass line", "open mode", "nothing spent"))
        led = _budget19.read_ledger(self.root)
        self.assertEqual(len(led.reserves), 2)
        self.assertEqual(led.settles, {})
        day = _budget19.day_totals(led, _OPEN_DAY)
        self.assertEqual(day.reserved, 200 * 10000)

    def test_open_pass_text_names_limit_figure_and_mode(self):
        line = _budget19.open_pass_text("task", 0, 30, 100)
        self.assertIn("task budget is spent", line)
        self.assertIn("0 UU left of 30 UU", line)
        self.assertIn("budget mode is open", line)
        self.assertIn("per-run cap of 100 UU", line)

    def test_report_shows_spend_over_budget(self):
        goal = self.approved(n=2)
        self._write_units("open")
        for task, spent in (("T-01", 45), ("T-02", 45)):
            path = _gs19.goal_dir(self.root, goal) / f"{task}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["spent_uu"] = spent
            path.write_text(json.dumps(data, sort_keys=True, indent=1) + "\n", encoding="utf-8")
        ctx = _goal19.make_ctx(str(self.root), out=lambda text: None, err=lambda text: None)
        lines = _goal19.report_lines(ctx, goal)
        tail = lines[lines.index("## The goal"):]
        goal_line = next(line for line in tail if line.startswith("- Spent:"))
        self.assertEqual(goal_line, "- Spent: 110 UU, 10 UU over the 100 UU of the goal budget; open mode")
        plan_line = next(line for line in lines if line.startswith("- Planning run:"))
        self.assertEqual(plan_line, "- Planning run: 20 UU of its budget of 20 UU; open mode (not enforced)")

    def test_report_capped_is_unchanged(self):
        goal = self.approved(n=2)
        self._write_units("capped")
        ctx = _goal19.make_ctx(str(self.root), out=lambda text: None, err=lambda text: None)
        lines = _goal19.report_lines(ctx, goal)
        tail = lines[lines.index("## The goal"):]
        goal_line = next(line for line in tail if line.startswith("- Spent:"))
        self.assertEqual(goal_line, "- Spent: 20 UU, left 80 UU of 100 UU")

    def test_digest_open_marks_over_spend(self):
        from types import SimpleNamespace as _NS19
        new = _NS19(tasks={}, spent_uu=912, owner_rows=())
        line = _notify19.digest("p1", _OPEN_DAY, new, 750).text
        self.assertIn("Spent 912 of 750 UU.", line)
        line = _notify19.digest("p1", _OPEN_DAY, new, 750, open_mode=True).text
        self.assertIn("912 of 750 UU, 162 UU over (open mode: the cap is not enforced)", line)

    def test_events_open_raises_no_budget_stop(self):
        from types import SimpleNamespace as _NS19
        new = _NS19(kill=False, owner_rows=(), tasks={}, plans=(), pulls={}, spent_uu=95)
        capped = _notify19.events("p1", _OPEN_DAY, None, new, 100)
        self.assertTrue(any(m.kind == "budget" and "Nothing more starts today" in m.text for m in capped))
        opened = _notify19.events("p1", _OPEN_DAY, None, new, 100, open_mode=True)
        self.assertFalse(any(m.kind == "budget" for m in opened))


class OpenModeWaitingTests(_goalsupport19.GoalCase):
    """Step 19 point 5: waiting tasks are not restarted; the wait text says what sets each going again."""

    def _waiting(self, mode=None):
        if mode is not None:
            (self.root / "units.yaml").write_text(_open_units(mode), encoding="utf-8")
        ctx = mock.Mock(root=self.root, when=_OPEN_DAY)
        return _loop19.waiting_for_owner(ctx)

    def test_wait_text_names_restart_commands_in_open_mode(self):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "needs owner", "ask")
        lines = self._waiting("open")
        last = lines[-1]
        self.assertTrue(last.startswith("the budget mode is open"), lines)
        self.assertIn("umwayi goal answer GOAL TASK yes (needs owner)", last)
        self.assertIn("umwayi goal fix GOAL TASK --run (failed)", last)
        self.assertIn("umwayi goal start", last)

    def test_wait_text_capped_has_no_mode_line(self):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "needs owner", "dirty")  # G-0527: an `ask` wait with its gap row open counts as handled; `dirty` stays the owner's
        lines = self._waiting("capped")
        self.assertTrue(any("needs you (dirty)" in line for line in lines), lines)
        self.assertFalse(any("budget mode is open" in line for line in lines))

    def test_failed_budget_task_takes_fix_run(self):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        self.move(goal, "T-01", "failed", "budget")
        ctx = mock.Mock(root=self.root)
        self.assertEqual(_goal19._fix_needs_failed(ctx, goal, "T-01")["state"], "failed")


class OpenModeSliceTests(unittest.TestCase):
    """Step 19 points 2 and 4 at the slice: the day cap lifts, the slice starts, the pass is logged."""

    def _driver(self, tmp, mode, spent_runs=((1, 100), (2, 100)), cap=150):
        from types import SimpleNamespace as _NS19d
        import collections as _collections19
        root = Path(tmp) / "root"
        root.mkdir(exist_ok=True)
        (root / "units.yaml").write_text(_open_units(mode), encoding="utf-8")
        _open_ledger(root, _OPEN_DAY, spent_runs)
        home = Path(tmp) / "home"
        home.mkdir(exist_ok=True)
        out = []
        d = _driver19.Driver.__new__(_driver19.Driver)
        d.root, d.home = root, home
        d.today = lambda: _OPEN_DAY
        d.p = _NS19d(id="p1", daily_cap_uu=cap)
        d.slice_s, d.mono = 60, (lambda: 0.0)
        d.out = out.append
        d.tail = _collections19.deque()
        return d, out

    def test_over_cap_lifts_in_open_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, _out = self._driver(tmp, "capped")
            self.assertTrue(d.over_cap())
        with tempfile.TemporaryDirectory() as tmp:
            d, _out = self._driver(tmp, "open")
            self.assertFalse(d.over_cap())

    def test_unreadable_ledger_stays_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, _out = self._driver(tmp, "open")
            (d.root / "LOGBOOK.md").write_text("not a logbook\n", encoding="utf-8")
            self.assertTrue(d.over_cap())

    def test_slice_starts_over_cap_in_open_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, out = self._driver(tmp, "open")
            d.once = lambda deadline, drain_at: (0, None, 0)
            result = d.slice()
            self.assertEqual((result.exit, result.reason), (0, "loop_ended"))
            self.assertTrue(any("slice starts" in line for line in out), out)
            entries = _logbook19.read_checked(d.root)
            self.assertTrue(any(e.source == _budget19.OPEN_SOURCE and "slice starts" in e.added
                                for e in entries))

    def test_slice_stops_over_cap_capped(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, out = self._driver(tmp, "capped")
            d.once = mock.Mock()
            result = d.slice()
            self.assertEqual((result.exit, result.reason), (3, "daily_cap"))
            d.once.assert_not_called()
            self.assertTrue(any("at or over its cap" in line for line in out), out)


class OpenModeCappedUnchangedTests(unittest.TestCase):
    """Step 19 point 1: with no key, and with capped, every line and decision is byte for byte today's."""

    def test_capped_fit_refusal_text_is_todays(self):
        u, _ = _units19.check_text(_open_units("capped"), _OPEN_DAY)
        led = _budget19.Ledger(reserves={
            "a" * 16: _budget19.Reserve("a" * 16, "reviewer", "claude-code", 1000000, _OPEN_DAY)})
        refused = _budget19.fit(led, u, "helper", "claude-code", _OPEN_DAY)
        self.assertFalse(refused.ok)
        self.assertEqual(_budget19.refused_text("helper", refused),
                         "Refused agent helper: the budget limit per_day has 50 UU left, a run needs 100 UU")

    def test_no_mode_word_means_capped(self):
        u, problems = _units19.check_text(_OPEN_UNITS_HEAD, _OPEN_DAY)
        self.assertEqual(problems, [])
        self.assertTrue(_budget19.limited(u))
        self.assertFalse(u.mode_given)


from umwayi import goalcombine


from umwayi import goalpush as gpush


class Q0604ApprovalTests(goalsupport.GoalCase):
    """Step 18, point 1 (Q-0604): which goals combine. Only with `pr_per_goal: true`
    in the owner's autonomy.yaml does a goal of two or more tasks say `pr: goal`.
    Absent or false, every goal goes on as `pr: task` with no `pr_mode` key."""

    def on(self):
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")

    def test_a_two_task_approval_with_goal_mode_combines(self):
        self.on()
        goal = self.planned(2)
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                        model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500,
                        when=self.when, now=self.clock(), pr_mode="goal")
        self.assertEqual(gs.read_goal(self.root, goal)["pr_mode"], "goal")
        self.assertTrue(goalcombine.is_combined(gs.read_goal(self.root, goal)))

    def test_the_default_approval_keeps_the_old_shape(self):
        goal = self.approved(2)
        self.assertNotIn("pr_mode", gs.read_goal(self.root, goal))
        self.assertFalse(goalcombine.is_combined(gs.read_goal(self.root, goal)))

    def test_without_the_switch_three_tasks_stay_per_task_with_no_pr_mode(self):
        goal = self.approved(3)
        self.assertNotIn("pr_mode", gs.read_goal(self.root, goal))
        self.assertFalse(goalcombine.is_combined(gs.read_goal(self.root, goal)))
        self.assertFalse(goalcombine.want_combined(3, self.root))
        for task in ("T-01", "T-02", "T-03"):
            self.move(goal, task, "running", "start")
            self.move(goal, task, "in review", "checked")
        ctx = type("Ctx", (), {"root": self.root})()
        pending = goalloop._unpublished(ctx)
        self.assertEqual(len(pending), 3)
        self.assertEqual(goalloop._task_pending(ctx, pending), pending)

    def test_a_single_task_never_combines(self):
        goal = self.approved(1)
        self.assertFalse(goalcombine.want_combined(1, self.root))
        self.assertFalse(goalcombine.is_combined(gs.read_goal(self.root, goal)))
        self.on()
        self.assertFalse(goalcombine.want_combined(1, self.root))

    def test_two_tasks_combine_only_with_the_switch(self):
        self.assertFalse(goalcombine.want_combined(2, self.root))
        self.on()
        self.assertTrue(goalcombine.want_combined(2, self.root))

    def test_pr_per_goal_true_combines_new_goals(self):
        self.assertFalse(goalcombine.pr_per_goal(self.root))
        self.assertFalse(goalcombine.want_combined(2, self.root))
        self.assertFalse(goalcombine.want_combined(5, self.root))
        self.on()
        self.assertTrue(goalcombine.pr_per_goal(self.root))
        self.assertTrue(goalcombine.want_combined(2, self.root))
        self.assertTrue(goalcombine.want_combined(5, self.root))

    def test_pr_per_goal_parsing(self):
        self.assertFalse(goalcombine.pr_per_goal(self.root))
        (Path(self.root) / "autonomy.yaml").write_text("# pr_per_goal: true\n", encoding="utf-8")
        self.assertFalse(goalcombine.pr_per_goal(self.root))
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: false\n", encoding="utf-8")
        self.assertFalse(goalcombine.pr_per_goal(self.root))
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true  # owner choice\n", encoding="utf-8")
        self.assertTrue(goalcombine.pr_per_goal(self.root))

    def test_a_bad_publish_mode_is_refused(self):
        goal = self.planned(2)
        with self.assertRaises(gs.GoalError):
            gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                            model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500,
                            when=self.when, now=self.clock(), pr_mode="both")

    def test_the_goal_branch_name(self):
        self.assertEqual(goalcombine.branch("G-0001"), "umwayi/g-0001")
        with self.assertRaises(ValueError):
            goalcombine.branch("nope")

    def test_pr_per_goal_does_not_break_settings_validation(self):
        from umwayi import autonomy

        base = ("version: 1\nenabled: false\nwindow_days: 90\nmin_decisions: 30\nmin_lower_bound: 850\n"
                "confidence_z: 258\nrevert_weight: 3\nmax_cost_uu: 10\ncooldown_days: 30\nmax_moves_per_day: 5\n")
        settings, problems = autonomy.parse_settings(base + "pr_per_goal: true\n")
        self.assertEqual(problems, [])
        self.assertIsNotNone(settings)
        _settings, problems = autonomy.parse_settings(base + "pr_per_goal: 7\n")
        self.assertTrue(any("not a setting" in p[1] for p in problems), problems)


class Q0604FanOutTests(goalsupport.GoalCase):
    """Step 18, point 2 (Q-0604): the fan out. Tasks whose plans share no file run side by side, each on its own
    branch; tasks that share a file run in their order, the later one stacked on the earlier, as today."""

    def combined(self, goal):
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")
        path = gs.goal_dir(self.root, goal) / "goal.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["pr_mode"] = "goal"
        gs.write_goal(self.root, goal, obj)

    def reviewed(self, goal, task):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "in review", "checked")

    def overlap(self, goal):
        path = gs.goal_dir(self.root, goal) / "T-02.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = ["umwayi/piece1.py", "tests/goal/test_piece1.py"]
        path.write_text(json.dumps(obj), encoding="utf-8")

    def test_disjoint_tasks_run_side_by_side(self):
        goal = self.approved(2)
        self.assertTrue(goalcombine.side_by_side(self.root, goal, "T-01", "T-02"))
        self.assertIsNone(goalcombine.ordered_after(self.root, goal, "T-02"))

    def test_a_shared_file_runs_in_order(self):
        goal = self.approved(2)
        self.overlap(goal)
        self.assertFalse(goalcombine.side_by_side(self.root, goal, "T-01", "T-02"))
        self.assertEqual(goalcombine.ordered_after(self.root, goal, "T-02"), "T-01")

    def test_an_unreadable_plan_is_not_side_by_side(self):
        goal = self.approved(2)
        path = gs.goal_dir(self.root, goal) / "T-02.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = "not-a-list"
        path.write_text(json.dumps(obj), encoding="utf-8")
        self.assertFalse(goalcombine.side_by_side(self.root, goal, "T-01", "T-02"))

    def test_in_review_tasks_of_a_combined_goal_are_not_auto_published(self):
        import types

        goal = self.approved(2)
        self.combined(goal)
        self.reviewed(goal, "T-01")
        self.reviewed(goal, "T-02")
        said = []
        ctx = types.SimpleNamespace(root=self.root, when=self.when,
                                    say=said.append, warn=said.append)
        self.assertEqual(gl.auto_publish(ctx, goal), {})
        self.assertTrue(any("wait for the goal" in line for line in said), said)

    def test_in_review_tasks_of_a_combined_goal_are_not_in_the_publish_lane(self):
        import types

        goal = self.approved(2)
        self.combined(goal)
        self.reviewed(goal, "T-01")
        self.reviewed(goal, "T-02")
        ctx = types.SimpleNamespace(root=self.root)
        pending = goalloop._unpublished(ctx)
        self.assertEqual(len(pending), 2)  # they still count as waiting, so the loop's wait math is unchanged
        self.assertEqual(goalloop._task_pending(ctx, pending), [])


class Q0604ReadyTests(goalsupport.GoalCase):
    """Step 18, point 3 first half (Q-0604): when a goal may combine. Every task in review, dropped, or given up
    by the system with no file in common with the rest; a task the owner stopped always holds."""

    def reviewed(self, goal, task):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "in review", "checked")

    def stopped(self, goal, task, reason):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "stopped", reason)

    def test_every_task_in_review_combines(self):
        goal = self.approved(2)
        self.reviewed(goal, "T-01")
        self.reviewed(goal, "T-02")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (True, ["T-01", "T-02"]))

    def test_a_queued_task_waits(self):
        goal = self.approved(2)
        self.reviewed(goal, "T-01")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (False, "waiting"))

    def test_a_task_the_owner_stopped_holds(self):
        goal = self.approved(2)
        self.reviewed(goal, "T-02")
        self.stopped(goal, "T-01", "owner")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (False, "owner"))

    def test_a_system_stop_with_no_shared_file_combines(self):
        goal = self.approved(2)
        self.stopped(goal, "T-01", "signal")
        self.reviewed(goal, "T-02")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (True, ["T-02"]))

    def test_a_system_stop_with_a_shared_file_holds(self):
        goal = self.approved(2)
        path = gs.goal_dir(self.root, goal) / "T-02.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = ["umwayi/piece1.py", "tests/goal/test_piece1.py"]
        path.write_text(json.dumps(obj), encoding="utf-8")
        self.stopped(goal, "T-01", "signal")
        self.reviewed(goal, "T-02")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (False, "overlap"))

    def test_a_failed_task_with_tries_left_holds(self):
        goal = self.approved(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        self.reviewed(goal, "T-02")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (False, "open"))

    def test_a_dropped_task_is_left_out(self):
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")
        goal = gs.start_goal(self.root, "Build the dropped piece too.", "claude-guide", 20, when=self.when,
                             now=self.clock())
        gs.record_plan(self.root, goal, gp.parse_plan(goalsupport.plan_bytes(3)), "claude-guide", when=self.when,
                       now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                        model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, keep=["T-01", "T-03"],
                        per_day=500, when=self.when, now=self.clock(), pr_mode="goal")
        self.reviewed(goal, "T-01")
        self.reviewed(goal, "T-03")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (True, ["T-01", "T-03"]))

    def test_a_single_task_goal_never_combines(self):
        goal = self.approved(1)
        self.reviewed(goal, "T-01")
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (False, "single"))


class Q0604CombineGitTests(unittest.TestCase):
    """Step 18, point 3 second half (Q-0604): the combine itself on real git repos. The goal branch is cut from the
    tip of main and each task branch is merged into it in task order: never a rebase, never a force push, and the
    task branches stay as they are and are never pushed."""

    def make_repo(self, changes):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = str(Path(tmp.name))
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")

        def git(*args):
            r = subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, (args, r.stderr))
            return r.stdout.strip()

        git("init", "-q", "-b", "main", ".")
        git("config", "user.email", "t@example.invalid")  # repo-local identity: commit-tree reads it, as merges do
        git("config", "user.name", "t")
        (Path(root) / "base.txt").write_text("base\n")
        git("add", "base.txt")
        git("commit", "-qm", "base")
        main = git("rev-parse", "HEAD")
        for branch, files in changes.items():
            git("checkout", "-qb", branch, "main")
            for name, text in files.items():
                (Path(root) / name).write_text(text)
                git("add", name)
            git("commit", "-qm", f"work on {branch}")
        git("checkout", "-q", "main")
        return root, main, git

    def test_disjoint_branches_combine_in_order(self):
        root, main, git = self.make_repo({"umwayi/g-0001-t-01": {"a.txt": "a\n"},
                                          "umwayi/g-0001-t-02": {"b.txt": "b\n"}})
        word = goalcombine.combine_branches(root, "G-0001", ["T-01", "T-02"], main)
        self.assertEqual(word[0], "ok")
        self.assertRegex(word[1], r"^[0-9a-f]{40}$")
        self.assertIn(word[1], git("rev-parse", "umwayi/g-0001"))
        self.assertEqual(git("show", "umwayi/g-0001:a.txt"), "a")
        self.assertEqual(git("show", "umwayi/g-0001:b.txt"), "b")
        parents = git("rev-list", "--parents", "-n", "1", "umwayi/g-0001").split()
        self.assertEqual(len(parents), 3)  # a merge, not a rebased line: two parents
        self.assertEqual(git("rev-parse", "umwayi/g-0001-t-01"), git("merge-base", "umwayi/g-0001-t-01",
                                                                      "umwayi/g-0001"))
        self.assertEqual(git("status", "--porcelain"), "")  # the root checkout was never touched
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD"), "main")
        again = goalcombine.combine_branches(root, "G-0001", ["T-01", "T-02"], main)
        self.assertEqual(again[0], "error")  # the goal branch is already there: it is never remade
        self.assertEqual(again[1], "exists")

    def test_a_real_conflict_names_the_two_tasks_and_the_file(self):
        root, main, git = self.make_repo({"umwayi/g-0001-t-01": {"common.txt": "one\n"},
                                          "umwayi/g-0001-t-02": {"common.txt": "two\n"}})
        word = goalcombine.combine_branches(root, "G-0001", ["T-01", "T-02"], main)
        self.assertEqual(word[0], "conflict")
        self.assertEqual(word[1], "T-02")
        self.assertEqual(tuple(word[2]), ("common.txt",))
        line = goalcombine.describe_conflict("G-0001", ["T-01", "T-02"], word[1], word[2])
        self.assertIn("T-01", line)
        self.assertIn("T-02", line)
        self.assertIn("common.txt", line)
        self.assertEqual(git("status", "--porcelain"), "")  # the failed merge is aborted, nothing lingers
        self.assertEqual(git("show", "umwayi/g-0001:common.txt"), "one")  # the earlier task stands

    def test_no_task_branch_is_pushed_or_rewritten(self):
        root, main, git = self.make_repo({"umwayi/g-0001-t-01": {"a.txt": "a\n"},
                                          "umwayi/g-0001-t-02": {"b.txt": "b\n"}})
        before = {b: git("rev-parse", b) for b in ("umwayi/g-0001-t-01", "umwayi/g-0001-t-02")}
        goalcombine.combine_branches(root, "G-0001", ["T-01", "T-02"], main)
        after = {b: git("rev-parse", b) for b in ("umwayi/g-0001-t-01", "umwayi/g-0001-t-02")}
        self.assertEqual(before, after)
        self.assertEqual(git("rev-parse", "main"), main)


class Q0604OnePrTests(goalsupport.GoalCase):
    """Step 18, point 5 (Q-0604): one pull request. The goal branch goes out as `G-NNNN: <title>` with one story per
    task, each naming the helper that built and tested that task; every task keeps its own record and every one of
    them carries the same `pr:` number. Point 7: budgets are unchanged and the failure line names the two tasks."""

    def reviewed(self, goal, task):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "in review", "checked")

    def combined_goal(self, n=2):
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")
        goal = self.approved(n)
        path = gs.goal_dir(self.root, goal) / "goal.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["pr_mode"] = "goal"
        gs.write_goal(self.root, goal, obj)
        for i in range(1, n + 1):
            self.reviewed(goal, f"T-{i:02d}")
        return goal

    def test_the_body_names_each_task_and_its_helpers(self):
        goal = self.combined_goal(2)
        title, body = goalcombine.combine_text(self.root, goal, ["T-01", "T-02"])
        self.assertTrue(title.startswith(f"{goal}:"), title)
        self.assertIn("Owner stop: yes", body)
        for task in ("T-01", "T-02"):
            self.assertIn(f"# {goal} {task}", body)
        self.assertIn("claude-build", body)
        self.assertIn("kiro-test", body)
        self.assertIn("Check number 1", body)
        self.assertIn("Check number 2", body)
        self.assertIn("Spend in total", body)

    def test_publish_opens_one_pull_request_with_the_same_number(self):
        goal = self.combined_goal(2)
        calls = []
        branch_tips = {"umwayi/g-0001-t-01": "a" * 40, "umwayi/g-0001-t-02": "b" * 40,
                       "umwayi/g-0001": "e" * 40}
        made = []

        def tester(task, checks, tip, branch, worktree):
            return ([(n + 1, "pass", "") for n in range(len(checks))], 0, None)

        def guide(tasks, checks, verdicts, tip, branch, worktree):
            return ("accept", 0, None)

        def run(name, **params):
            calls.append((name, params))
            if name == "goal_exists":
                return 1, ""
            if name == "goal_create":
                return 0, ""
            if name == "branch_tip":
                return 0, branch_tips[params["BRANCH"]]
            if name == "merge_base":
                return 0, "9" * 40
            if name == "combine_tree":
                return 0, "c" * 39 + str(len(made))
            if name == "merge_commit":
                made.append(params["TIP"])
                return 0, "d" * 39 + str(len(made))
            if name in ("goal_worktree", "worktree_remove"):
                return 0, ""
            return 0, ""

        pushed = []

        def fake_push(root, when, g, task, argv):
            pushed.append(argv)
            return gpush.PUSHED

        with mock.patch("umwayi.goalgit.real_root", return_value=str(self.root)), \
                mock.patch("umwayi.goalpush._gh_path", return_value="/fake/gh"), \
                mock.patch("umwayi.goalpush._origin_is", return_value=True), \
                mock.patch("umwayi.goalpublish.decide", return_value="yes"), \
                mock.patch("umwayi.goalpush._push_logged", side_effect=fake_push), \
                mock.patch("umwayi.goalbranch._open_numbers", return_value=[]), \
                mock.patch("umwayi.goalpr._origin_on_github", return_value=True):
            word, number, tasks = goalcombine.publish(
                self.root, goal, "o/n", when=self.when, main_tip="a" * 40, run=run,
                gh_run=lambda argv: (0, b"https://github.com/o/n/pull/7\n"),
                run_tester=tester, run_guide=guide)
        self.assertEqual((word, number, tasks), ("pushed", 7, ["T-01", "T-02"]))
        self.assertEqual(goalpr.own_number(self.root, goal, "T-01"), 7)
        self.assertEqual(goalpr.own_number(self.root, goal, "T-02"), 7)
        (ref,) = pushed
        self.assertTrue(ref[-1].endswith("refs/heads/umwayi/g-0001"), ref)
        self.assertFalse(any("umwayi/g-0001-t-" in a for a in ref), ref)  # no task branch is pushed
        self.assertNotIn("--force", ref)  # never a force push
        self.assertFalse(any(name == "push" for name, _params in calls))  # the combine itself pushes nothing
        self.assertTrue(all(name in goalcombine.COMBINE_NAMES for name, _params in calls))
        again = goalcombine.record_number(self.root, goal, ["T-01", "T-02"], 7, when=self.when)
        self.assertTrue(again)

    def test_a_task_goal_and_an_old_goal_publish_as_today(self):
        goal = self.approved(1)
        self.assertFalse(goalcombine.is_combined(gs.read_goal(self.root, goal)))
        self.assertEqual(goalcombine.ready_to_combine(self.root, goal), (False, "single"))

    def test_budgets_do_not_move_with_the_mode(self):
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")
        plain = self.approved(2)
        mine = self.planned(2)
        gs.approve_plan(self.root, mine, builder="claude-build", tester="kiro-test", guide="claude-guide",
                        model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500,
                        when=self.when, now=self.clock(), pr_mode="goal")
        self.assertEqual(gs.read_goal(self.root, plain)["goal_budget_uu"],
                         gs.read_goal(self.root, mine)["goal_budget_uu"])
        self.assertEqual(gs.read_task(self.root, plain, "T-01")["packet"]["budget_uu"],
                         gs.read_task(self.root, mine, "T-01")["packet"]["budget_uu"])


class Q0604RecheckTests(goalsupport.GoalCase):
    """Muse try 6, step 18, point 4: the combined-tip recheck. Fake helpers, a fake GitHub and temp git roots: the
    tester runs every acceptance check of every combined task once more on the combined tip, a check that passed alone
    and fails combined starts a fix try of the owning task's builder on the goal branch, and the fix cap ends in the
    one owner line."""

    def reviewed(self, goal, task):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "in review", "checked")

    def combined_goal(self, n=2):
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")
        goal = self.approved(n)
        path = gs.goal_dir(self.root, goal) / "goal.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["pr_mode"] = "goal"
        gs.write_goal(self.root, goal, obj)
        for i in range(1, n + 1):
            self.reviewed(goal, f"T-{i:02d}")
        return goal

    def git_fake(self, tips, calls):
        made = []

        def run(name, **params):
            calls.append((name, params))
            if name == "goal_exists":
                return 1, ""
            if name == "branch_tip":
                return 0, tips[params["BRANCH"]]
            if name == "merge_base":
                return 0, "c" * 40
            if name == "combine_tree":
                return 0, "e" * 40
            if name == "merge_commit":
                made.append(params["TIP"])
                return 0, "d" * 39 + str(len(made))
            if name in ("goal_worktree", "worktree_remove"):
                return 0, ""
            return 0, ""
        return run

    def gh_fake(self, out):
        def gh_run(argv):
            out.append(argv)
            return 0, b"https://github.com/o/n/pull/7\n"
        return gh_run

    def publish_with(self, goal, tester, guide, start_fix=None, said=None, tips=None):
        from unittest import mock

        tips = tips or {"umwayi/g-0001-t-01": "a" * 40, "umwayi/g-0001-t-02": "b" * 40,
                        "umwayi/g-0001": "e" * 40}
        calls, gh_out, pushed = [], [], []

        def fake_push(root, when, g, task, argv):
            pushed.append(argv)
            return gpush.PUSHED

        with mock.patch("umwayi.goalgit.real_root", return_value=str(self.root)), \
                mock.patch("umwayi.goalpush._gh_path", return_value="/fake/gh"), \
                mock.patch("umwayi.goalpush._origin_is", return_value=True), \
                mock.patch("umwayi.goalpublish.decide", return_value="yes"), \
                mock.patch("umwayi.goalpush._push_logged", side_effect=fake_push), \
                mock.patch("umwayi.goalbranch._open_numbers", return_value=[]), \
                mock.patch("umwayi.goalpr._origin_on_github", return_value=True):
            word, number, tasks = goalcombine.publish(
                self.root, goal, "o/n", when=self.when, main_tip="a" * 40, run=self.git_fake(tips, calls),
                gh_run=self.gh_fake(gh_out), run_tester=tester, run_guide=guide,
                start_fix=start_fix, say=(said.append if said is not None else None), gate=False)
        return word, number, tasks, calls, pushed

    def test_all_pass_runs_each_tasks_checks_on_the_goal_branch_and_opens_the_pull_request(self):
        from umwayi import goalpr

        goal = self.combined_goal(2)
        seen = []

        def tester(task, checks, tip, branch, worktree):
            seen.append((task, tuple(checks), tip, branch))
            return ([(n + 1, "pass", "") for n in range(len(checks))], 0, None)

        def guide(tasks, checks, verdicts, tip, branch, worktree):
            seen.append(("guide", tuple(tasks), tip, branch))
            return ("accept", 0, None)

        word, number, tasks, _calls, pushed = self.publish_with(goal, tester, guide)
        self.assertEqual((word, number, tasks), ("pushed", 7, ["T-01", "T-02"]))
        self.assertEqual(goalpr.own_number(self.root, goal, "T-01"), 7)
        self.assertEqual(goalpr.own_number(self.root, goal, "T-02"), 7)
        runs = [s for s in seen if s[0] != "guide"]
        self.assertEqual([(task, branch) for task, _checks, _tip, branch in runs],
                         [("T-01", "umwayi/g-0001"), ("T-02", "umwayi/g-0001")])
        self.assertEqual([checks for _task, checks, _tip, _branch in runs],
                         [tuple(goalcombine.task_checks(self.root, goal, "T-01")),
                          tuple(goalcombine.task_checks(self.root, goal, "T-02"))])
        self.assertEqual({tip for _task, _checks, tip, _branch in runs}, {"d" * 39 + "2"})  # the combined tip
        self.assertEqual(seen[-1][0], "guide")
        self.assertEqual(seen[-1][1], ("T-01", "T-02"))
        self.assertTrue(any("d" * 39 + "2" in str(argv) for argv in pushed))  # the combined tip is pushed

    def test_a_check_failing_only_combined_starts_a_fix_try_on_the_goal_branch_and_reruns(self):
        goal = self.combined_goal(2)
        check = goalcombine.task_checks(self.root, goal, "T-01")[0]
        calls, fixed = [], []

        def tester(task, checks, tip, branch, worktree):
            calls.append(task)
            if task == "T-01" and calls.count("T-01") == 1:
                return ([(1, "fail", "boom")], 0, None)
            return ([(n + 1, "pass", "") for n in range(len(checks))], 0, None)

        def guide(tasks, checks, verdicts, tip, branch, worktree):
            return ("accept", 0, None)

        def fix(env, goal_, task, tip, branch, why):
            fixed.append((task, tip, branch, why))
            return ("passed", "f" * 40)

        word, number, tasks, _git, pushed = self.publish_with(goal, tester, guide, start_fix=fix)
        self.assertEqual((word, number, tasks), ("pushed", 7, ["T-01", "T-02"]))
        self.assertEqual(len(fixed), 1)
        task, tip, branch, why = fixed[0]
        self.assertEqual((task, branch), ("T-01", "umwayi/g-0001"))
        self.assertIn(check, why)
        self.assertIn("T-02", why)
        self.assertIn("passed on the task's own branch", why)
        self.assertIn("combined tip", why)
        self.assertEqual(calls.count("T-01"), 2)  # the checks of all tasks ran again after the fix
        self.assertEqual(calls.count("T-02"), 1)
        self.assertTrue(any("f" * 40 in str(argv) for argv in pushed))  # the new head is what is pushed

    def test_the_fix_cap_ends_in_the_one_owner_line(self):
        from umwayi import taskqueue

        goal = self.combined_goal(2)
        check = goalcombine.task_checks(self.root, goal, "T-01")[0]
        said = []

        def tester(task, checks, tip, branch, worktree):
            return ([(1, "fail", "boom")], 0, None) if task == "T-01" else ([(1, "pass", "")], 0, None)

        def guide(tasks, checks, verdicts, tip, branch, worktree):
            return ("accept", 0, None)

        word, number, tasks, _git, _pushed = self.publish_with(
            goal, tester, guide, start_fix=lambda *a: ("cap", None), said=said)
        self.assertEqual((word, number), ("ask", None))
        self.assertEqual(len(said), 1)
        self.assertIn("T-01", said[0])
        self.assertIn(check, said[0])
        rows = [r for r in taskqueue.list_rows(self.root, status="open", kind="decision")
                if "T-01" in r.title and check in r.title]
        self.assertEqual(len(rows), 1)

    def test_combined_verdicts_are_recorded_marked(self):
        from umwayi import goal as gl

        goal = self.combined_goal(2)
        env = gl.make_ctx(str(self.root)).env()
        run = goalcombine._CombinedTester(env, goal, "T-01", "a" * 40, str(self.root))
        run.record_event("check_result", {"n": 1, "verdict": "pass"})
        events = goalcombine._task_events(self.root, goal, "T-01")
        marked = [e for e in events if e.get("kind") == "check_result" and e.get("data", {}).get("combined") is True]
        self.assertEqual(len(marked), 1)
        self.assertEqual((marked[0]["data"]["n"], marked[0]["data"]["verdict"]), (1, "pass"))
        run.record_event("guide_check", {"verdict": "accept", "why": "none", "checks": [1]})
        events = goalcombine._task_events(self.root, goal, "T-01")
        marked = [e for e in events if e.get("kind") == "guide_check" and e.get("data", {}).get("combined") is True]
        self.assertEqual(len(marked), 1)

    def test_combined_tip_runs_pass_the_step_budget_with_the_open_pass_cap(self):
        from umwayi import goal as gl

        for role in ("tester", "check"):
            goal = self.combined_goal(2)
            (Path(self.root) / "units.yaml").write_text(
                "version: 1\nlimits:\n  per_run: 100\n  per_day: 500\n  mode: open\n", encoding="utf-8")
            for task in ("T-01", "T-02"):
                path = gs.goal_dir(self.root, goal) / f"{task}.json"
                data = json.loads(path.read_text(encoding="utf-8"))
                data["spent_uu"] = 30
                path.write_text(json.dumps(data, sort_keys=True, indent=1) + "\n", encoding="utf-8")
            said = []
            env = gl.make_ctx(str(self.root)).env()
            env.out = said.append
            run = goalcombine._CombinedTester(env, goal, "T-01", "a" * 40, str(self.root))
            cap, _before = run.step_budget(role, "claude-build", "claude-code")
            self.assertEqual(cap, 100)  # the per-run cap, though the task budget is spent
            self.assertTrue(any("task budget is spent" in line and "mode is open" in line
                                for line in said), said)
            self.assertTrue(any(e.source == "umwayi budget open" for e in self.entries()))

    def test_combined_tip_runs_without_the_mode_keep_the_task_budget_rule(self):
        from umwayi import goal as gl
        from umwayi import goalrun as gr

        goal = self.combined_goal(2)
        for task in ("T-01", "T-02"):
            path = gs.goal_dir(self.root, goal) / f"{task}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["spent_uu"] = 30
            path.write_text(json.dumps(data, sort_keys=True, indent=1) + "\n", encoding="utf-8")
        env = gl.make_ctx(str(self.root)).env()
        run = goalcombine._CombinedTester(env, goal, "T-01", "a" * 40, str(self.root))
        with self.assertRaises(gr._Done) as got:
            run.step_budget("tester", "claude-build", "claude-code")
        # The budget gate fired, so no helper starts. The in-review task cannot
        # move to failed (the state table, as for every in-review task), so the
        # existing `state` end holds and no open-mode line is written.
        self.assertEqual((got.exception.outcome.exit, got.exception.outcome.word), (2, "state"))
        self.assertFalse(any(e.source == "umwayi budget open" for e in self.entries()))

    def test_the_guide_spend_of_the_combined_read_is_booked_to_the_last_task(self):
        from unittest import mock

        from umwayi import goal as gl
        from umwayi import goalrun as gr

        goal = self.combined_goal(2)
        env = gl.make_ctx(str(self.root)).env()

        def fake_check_ask(self, verdicts):
            self.spent["check"] = 17
            return ("accept", "ok", "checks", (1, 2))

        per = {"T-01": (["Check number 1 of the piece can be answered pass or fail."], 1),
               "T-02": (["Check number 2 of the piece can be answered pass or fail."], 1)}
        with mock.patch.object(gr._Run, "check_ask", fake_check_ask):
            verdict, uu, done = goalcombine._default_guide(
                env, self.root, goal, ["T-01", "T-02"], per,
                [(1, "pass", ""), (2, "pass", "")], "a" * 40, str(self.root), 2)
        self.assertEqual((verdict, uu, done), ("accept", 17, None))
        self.assertEqual(gs.read_task(self.root, goal, "T-01").get("spent_uu") or 0, 0)
        self.assertEqual(gs.read_task(self.root, goal, "T-02").get("spent_uu") or 0, 17)

    def test_start_combined_fix_refuses_at_the_cap(self):
        goal = self.combined_goal(2)
        check = goalcombine.task_checks(self.root, goal, "T-01")[0]
        path = gs.events_path(self.root, goal, "T-01")
        writer = goallog.Writer(path, self.clock).open()
        for i in (1, 2, 3):
            writer.append("fix_try", {"try_n": i, "result": "failed", "cause": "check_failed"})
        word, tip = goalcombine.start_combined_fix(self.root, goal, "T-01", check, "a" * 40, ["T-02"],
                                                   when=self.when)
        self.assertEqual((word, tip), ("cap", None))

    def test_the_fix_prompt_and_the_cap_line_name_the_task_and_the_check(self):
        why = goalcombine.combined_fix_why("G-0001", "T-01", "Check 1", "a" * 40, ["T-02", "T-03"])
        for part in ("T-01", "Check 1", "a" * 12, "T-02", "T-03", "goal branch"):
            self.assertIn(part, why)
        cap = goalcombine.combined_cap_line("G-0001", "T-01", "Check 1")
        self.assertIn("T-01", cap)
        self.assertIn("Check 1", cap)


class Q0604GoalVoteTests(goalsupport.GoalCase):
    """Muse try 6, step 18, point 6: one vote, one merge. Fake helpers, a fake GitHub and temp git roots: the panel
    finds the goal pull request of a goal branch, votes once with all the tasks' files as the scope, accepts through
    the same merge step, gate and veto window, routes a reject to the owning task's builder (else the last task), and
    records every combined task merged in one pass while a left-out task keeps its own state. With no switch a three
    task goal still makes three pull requests and the panel treats them as before."""

    def reviewed(self, goal, task):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "in review", "checked")

    def combined_goal(self, n=2):
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")
        goal = self.approved(n)
        path = gs.goal_dir(self.root, goal) / "goal.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["pr_mode"] = "goal"
        gs.write_goal(self.root, goal, obj)
        for i in range(1, n + 1):
            self.reviewed(goal, f"T-{i:02d}")
        return goal

    def record(self, goal, tasks, number):
        self.assertTrue(goalcombine.record_number(self.root, goal, tasks, number, when=self.when))

    def votes_setup(self, goal, tasks, tip):
        (self.root / "rules.yaml").write_text(
            "rules:\n"
            "  - id: goal_merge\n    title: the panel may\n    text: Allowed.\n    verdict: yes\n"
            "    matchers:\n      type: goal_merge\n",
            encoding="utf-8")
        facts = {"paths": ["umwayi/piece1.py", "umwayi/piece2.py"], "merged": False, "mergeable": True,
                 "ci_green": True, "diff": "+ one added line\n", "head": tip,
                 "body": "Owner stop: yes. Only you merge it.\n"}
        heads = [tip, tip]
        shadow_file = self.root.parent / "goal-vote-shadow.jsonl"
        with open(shadow_file, "a", encoding="utf-8") as f:
            for i in range(1, 21):
                f.write(json.dumps(panel.shadow_row(1000 + i, "code", "merge", True)) + "\n")
        return facts, heads, shadow_file

    def goal_merge(self, goal, tasks, number, tip, facts, heads, shadow_file, said, answers, posts=None, **kw):
        from unittest import mock

        asked = []
        captured = {}
        if posts is None:
            posts = []

        def judge(root, agent, prompt):
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            asked.append(agent)
            verdict, codes, text = answers.get(agent, ("accept", ["ok"], "fine"))
            return line(nonce, verdict, codes, text)

        real_vote_at = shadow.vote_at

        def spy(*a, **k):
            captured["plan_files"] = k.get("plan_files")
            return real_vote_at(*a, **k)

        args = dict(shadow_file=str(shadow_file), run=judge, gh=lambda r, n: facts,
                    head_of=lambda r, n: heads.pop(0) if heads else None,
                    do_merge=lambda r, n, h: True, sleep=lambda s: None, veto_s=3, when=self.when,
                    out=said.append, environ={"NTFY_TOPIC": "t" * 20},
                    post=lambda u, d, h: posts.append(d.decode()) or 200, seed=SEED,
                    defer=True, votes_file=None)
        args.update(kw)
        with mock.patch.object(shadow, "platforms_of", fake_platforms), \
                mock.patch.object(shadow, "vote_at", spy):
            got = panelstep.merge(self.root, number, "claude-build", NAMES, goal, None, **args)
        return got, asked, captured

    def test_task_of_head_names_the_task_only_on_a_task_branch(self):
        from umwayi import goalpr

        self.assertEqual(goalpr.task_of_head("umwayi/g-0001-t-02"), "T-02")
        self.assertIsNone(goalpr.task_of_head("umwayi/g-0001"))
        self.assertIsNone(goalpr.task_of_head("main"))
        self.assertEqual(goalpr.goal_of_head("umwayi/g-0001"), "G-0001")

    def test_goal_pull_tasks_scope_and_reject_routing(self):
        goal = self.combined_goal(3)
        self.assertEqual(goalcombine.goal_pull_tasks(self.root, goal, 7), [])
        self.record(goal, ["T-01", "T-02", "T-03"], 7)
        self.assertEqual(goalcombine.goal_pull_tasks(self.root, goal, 7), ["T-01", "T-02", "T-03"])
        self.assertEqual(goalcombine.goal_pull_number(self.root, goal), 7)
        self.assertEqual(goalcombine.combined_scope_files(self.root, goal, ["T-01", "T-02", "T-03"]),
                         ["umwayi/piece1.py", "tests/goal/test_piece1.py", "umwayi/piece2.py",
                          "tests/goal/test_piece2.py", "umwayi/piece3.py", "tests/goal/test_piece3.py"])
        self.assertEqual(goalcombine.fix_owner_for_reject(self.root, goal, ["T-01", "T-02", "T-03"],
                                                          "umwayi/piece2.py"), "T-02")
        self.assertEqual(goalcombine.fix_owner_for_reject(self.root, goal, ["T-01", "T-02", "T-03"],
                                                          "umwayi/nowhere.py"), "T-03")
        self.assertEqual(goalcombine.reject_file([{"codes": ["scope"], "line": "Change umwayi/piece2.py now."}]),
                         "umwayi/piece2.py")
        self.assertEqual(goalcombine.panel_goal_builder(self.root, goal, ["T-01", "T-02", "T-03"]), "claude-build")

    def test_loop_goal_pulls_finds_a_goal_branch_once_and_leaves_task_pulls(self):
        goal = self.combined_goal(2)
        self.record(goal, ["T-01", "T-02"], 7)
        other = self.approved(2)
        self.assertTrue(goalcombine.record_number(self.root, other, ["T-01"], 9, when=self.when))
        pulls = {(goal, "T-01"): 7, (goal, "T-02"): 7, (other, "T-01"): 9}
        self.assertEqual(goalcombine.loop_goal_pulls(self.root, pulls),
                         {(goal, None): 7, (other, "T-01"): 9})

    def test_panel_votes_once_with_all_tasks_files_and_defers_the_same_window(self):
        goal = self.combined_goal(2)
        self.record(goal, ["T-01", "T-02"], 7)
        tip = "e" * 40
        facts, heads, shadow_file = self.votes_setup(goal, ["T-01", "T-02"], tip)
        said, posts = [], []
        got, asked, captured = self.goal_merge(goal, ["T-01", "T-02"], 7, tip, facts, heads, shadow_file, said,
                                               {"muse-code": ("accept", ["ok"], "fine"),
                                                "opencode": ("accept", ["ok"], "fine")}, posts=posts)
        self.assertEqual(got, (panelstep.WAITING, tip))
        self.assertEqual(sorted(asked), ["muse-code", "opencode"])  # one vote: both judges ran once
        self.assertEqual(captured.get("plan_files"),
                         ["umwayi/piece1.py", "tests/goal/test_piece1.py", "umwayi/piece2.py",
                          "tests/goal/test_piece2.py"])
        self.assertTrue(any("merges in" in post for post in posts))  # the same veto window, told as for a task

    def test_accept_merges_through_the_same_veto_window_and_finish(self):
        goal = self.combined_goal(2)
        self.record(goal, ["T-01", "T-02"], 7)
        tip = "e" * 40
        facts, heads, shadow_file = self.votes_setup(goal, ["T-01", "T-02"], tip)
        said = []
        got, _asked, _captured = self.goal_merge(goal, ["T-01", "T-02"], 7, tip, facts, heads, shadow_file, said,
                                                 {"muse-code": ("accept", ["ok"], "fine"),
                                                  "opencode": ("accept", ["ok"], "fine")})
        self.assertEqual(got, (panelstep.WAITING, tip))
        merged = []
        out, post = [], []
        word = panelstep.finish(self.root, 7, tip, gh=lambda r, n: dict(facts),
                                head_of=lambda r, n: tip, do_merge=lambda r, n, h: merged.append((n, h)) or True,
                                out=out.append, environ={"NTFY_TOPIC": "t" * 20},
                                post=lambda u, d, h: post.append(d.decode()) or 200)
        self.assertEqual(word, (panelstep.MERGED, "agree"))
        self.assertEqual(merged, [(7, tip)])
        (self.root / "STOP-MERGE").write_text("stop now\n", encoding="utf-8")
        out2 = []
        self.assertEqual(panelstep.finish(self.root, 7, tip, gh=lambda r, n: dict(facts),
                                          head_of=lambda r, n: tip, do_merge=lambda r, n, h: True,
                                          out=out2.append)[0], panelstep.REFUSED)

    def test_a_reject_naming_a_task_two_file_routes_to_task_two(self):
        goal = self.combined_goal(3)
        self.record(goal, ["T-01", "T-02", "T-03"], 7)
        tip = "e" * 40
        facts, heads, shadow_file = self.votes_setup(goal, ["T-01", "T-02", "T-03"], tip)
        said, routed = [], []
        answers = {"muse-code": ("reject", ["tests_missing"], "Change umwayi/piece2.py now."),
                   "opencode": ("reject", ["tests_missing"], "Change umwayi/piece2.py now.")}

        def fix(root, goal_, task, head, **kw):
            routed.append((task, kw.get("run_fix")))
            return "in review"

        got, _asked, _captured = self.goal_merge(goal, ["T-01", "T-02", "T-03"], 7, tip, facts, heads,
                                                    shadow_file, said, answers, goal_fix=fix, start_fix=True)
        self.assertEqual(got[0], "not_merged")
        self.assertEqual([task for task, _fix in routed], ["T-02"])
        self.assertTrue(any("T-02" in line for line in said))

    def test_a_reject_naming_no_task_file_routes_to_the_last_task(self):
        goal = self.combined_goal(3)
        self.record(goal, ["T-01", "T-02", "T-03"], 7)
        tip = "e" * 40
        facts, heads, shadow_file = self.votes_setup(goal, ["T-01", "T-02", "T-03"], tip)
        said, routed = [], []
        answers = {"muse-code": ("reject", ["tests_missing"], "Change umwayi/nowhere.py now."),
                   "opencode": ("reject", ["tests_missing"], "Change umwayi/nowhere.py now.")}

        def fix(root, goal_, task, head, **kw):
            routed.append((task, kw.get("run_fix")))
            return "in review"

        got, _asked, _captured = self.goal_merge(goal, ["T-01", "T-02", "T-03"], 7, tip, facts, heads,
                                                    shadow_file, said, answers, goal_fix=fix, start_fix=True)
        self.assertEqual(got[0], "not_merged")
        self.assertEqual([task for task, _fix in routed], ["T-03"])
        self.assertTrue(any("T-03" in line for line in said))

    def test_after_the_fix_the_point_four_checks_run_again_on_the_new_head(self):
        from unittest import mock

        goal = self.combined_goal(3)
        self.record(goal, ["T-01", "T-02", "T-03"], 7)
        seen = []

        def fix(env, goal_, task, head, branch, prompt):
            seen.append(("fix", task, branch))
            self.assertEqual(branch, "umwayi/g-0001")
            return ("passed", "f" * 40)

        def push(argv):
            seen.append(("push", argv))
            return True

        def recheck(root, goal_, tasks, tip, **kw):
            seen.append(("recheck", tuple(tasks), tip))
            return ("ok", tip)

        with mock.patch("umwayi.goalpush._gh_path", return_value="/fake/gh"):
            state = goalcombine.start_goal_fix(self.root, goal, "T-02", "e" * 40, when=self.when, number=7,
                                               codes=["tests_missing"],
                                               lines=[{"codes": ["tests_missing"],
                                                       "line": "Change umwayi/piece2.py now."}],
                                               run_fix=fix, push=push, recheck=recheck)
        self.assertEqual(state, "in review")
        self.assertEqual([kind for kind, *_rest in seen], ["fix", "push", "recheck"])
        self.assertEqual(seen[2][1], ("T-01", "T-02", "T-03"))
        self.assertEqual(seen[2][2], "f" * 40)

    def test_the_deferred_fix_retry_runs_on_the_goal_branch_through_a_driver_pass(self):
        tip = "e" * 40
        goal = self.combined_goal(3)
        self.record(goal, ["T-01", "T-02", "T-03"], 7)
        writer = goallog.Writer(gs.events_path(self.root, goal, "T-01"), self.clock).open()
        writer.append(goallog.PANEL_KIND,
                      {"pr": 7, "head": tip, "codes": ["tests_missing"], "rejects": 2,
                       "lines": [{"codes": ["tests_missing"], "line": "Change umwayi/piece1.py now."}]})
        d = self.loop_driver()
        (d.home / driver.FIX_WANTED).write_text(json.dumps(
            {"7": {"goal": goal, "task": "T-03", "head": tip, "tries": 0, "goal_fix": "1"}}),
            encoding="utf-8")
        started = []

        def goal_start(root, goal_, task, head, out, number=None):
            started.append((goal_, task, head, number))
            return "in review"

        self.assertEqual(d.start_wanted_fix(head_of=lambda _root, _n: tip, goal_start=goal_start), 1)
        self.assertEqual(started, [(goal, "T-01", tip, 7)])  # the owning task, read back from its reject
        self.assertEqual(d.fix_wanted(), {})

    def test_merge_records_every_combined_task_and_leaves_a_left_out_task(self):
        goal = self.approved(3)
        for i in (1, 2):
            self.move(goal, f"T-0{i}", "running", "start")
            self.move(goal, f"T-0{i}", "in review", "checked")
        (Path(self.root) / "autonomy.yaml").write_text("pr_per_goal: true\n", encoding="utf-8")
        gs.write_goal(self.root, goal, dict(gs.read_goal(self.root, goal), pr_mode="goal"))
        self.record(goal, ["T-01", "T-02"], 7)
        recorded = []

        def record(root, goal_, task, commit, out):
            recorded.append((task, commit))
            return True

        d = self.loop_driver()
        self.assertEqual(d.record_merged(view=lambda r, n: "m" * 40, record=record), 2)
        self.assertEqual(sorted(task for task, _commit in recorded), ["T-01", "T-02"])

    def loop_driver(self):
        import dataclasses

        from deploy import driver

        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        home = Path(self.root).parent / "driver-home"
        home.mkdir(parents=True, exist_ok=True)
        d = driver.Driver(project, home, 400, out=lambda s: None, today=lambda: "2026-12-15", environ={})
        d.root = Path(self.root)
        return d

    def test_merge_judged_asks_a_goal_pull_request_once_with_no_single_task(self):
        goal = self.combined_goal(2)
        self.record(goal, ["T-01", "T-02"], 7)
        d = self.loop_driver()
        (d.home / driver.SHADOW_FILE).write_text(json.dumps(_row(7)) + "\n", encoding="utf-8")
        asked = []

        def fake_merge(root, number, builder, names, goal_, task, **kw):
            asked.append((number, builder, goal_, task))
            return panelstep.REFUSED, "checks_running"

        with mock.patch.object(rootstate, "read", return_value=rootstate.RootState(
                False, 0, (), {(goal, "T-01"): "in review", (goal, "T-02"): "in review"},
                (), {(goal, "T-01"): 7, (goal, "T-02"): 7})), \
                mock.patch.object(gs, "read_goal", return_value={"pr_mode": "goal"}), \
                mock.patch.object(gs, "builder_of", return_value="claude-build"), \
                mock.patch.object(driver.Driver, "seated", return_value=True), \
                mock.patch.object(driver.Driver, "panel_ok", return_value=True), \
                mock.patch.object(panelstep, "_gh_head", return_value=None):
            d.merge_judged(merge=fake_merge)
        self.assertEqual(len(asked), 1)
        number, _builder, goal_, task = asked[0]
        self.assertEqual((number, goal_, task), (7, goal, None))

    def test_with_no_switch_a_three_task_goal_keeps_three_pull_requests(self):
        goal = self.approved(3)
        pulls = {(goal, "T-01"): 7, (goal, "T-02"): 8, (goal, "T-03"): 9}
        self.assertEqual(goalcombine.loop_goal_pulls(self.root, pulls), pulls)
        self.assertIsNone(goalcombine.goal_pull_number(self.root, goal))
        from umwayi import goalpr

        self.assertEqual(goalpr.task_of_head("umwayi/g-0001-t-01"), "T-01")


class Q0641OpenDoomedCapTests(_goalsupport19.GoalCase):
    """Fix 2 point 1 (Q-0641): in open mode a cap above 0 and below what umwayi counts for one run of the platform is
    a spent budget: the first build and the fix try start with the per-run cap, with the same open mode line and
    logbook entry as for a spent budget. In capped mode the doomed start refuses as before. Real case: goal G-0212
    task T-02, 30 UU of the goal budget left, one muse run counting 100 UU."""

    def _write_units(self, mode):
        (self.root / "units.yaml").write_text(_open_units(mode), encoding="utf-8")

    def _raise_task_budget(self, goal, uu):
        path = gs.goal_dir(self.root, goal) / "T-01.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["packet"]["budget_uu"] = uu
        path.write_text(json.dumps(data, sort_keys=True, indent=1) + "\n", encoding="utf-8")

    def _run_of(self, goal, task="T-01"):
        lines = []
        env = _gr19.Env(self.root, clock=self.clock, out=lines.append)
        return _gr19._Run(env, goal, task), lines

    def test_open_first_build_with_goal_short_starts_with_per_run(self):
        goal = self.approved(n=1, goal_budget=50)
        self._raise_task_budget(goal, 200)
        self._write_units("open")
        run, lines = self._run_of(goal)
        cap, _before = run.step_budget("builder", "muse-build", "muse")
        self.assertEqual(cap, 100)
        self.assertEqual(lines, ["Goal G-0001 task T-01: the goal budget has 30 UU left of 50 UU, less than the per-run cap of 100 UU, and the budget mode is open "  # G-0655: the line says 'less than the per-run cap', it never said 'under' it and then started with the cap
                                 "(limits.mode is open in units.yaml), so the budget does not hold the run to what is left"])
        self.assertTrue(any(e.source == _budget19.OPEN_SOURCE for e in self.entries()))

    def test_capped_first_build_with_goal_short_refuses_as_before(self):
        goal = self.approved(n=1, goal_budget=50)
        self._raise_task_budget(goal, 200)
        self._write_units("capped")
        run, _lines = self._run_of(goal)
        with self.assertRaises(_gr19._Done) as got:
            run.step_budget("builder", "muse-build", "muse")
        out = got.exception.outcome
        self.assertEqual((out.exit, out.state, out.reason, out.word),
                         (2, "stopped", "budget", "goal_budget_spent"))
        self.assertTrue(_gs19.read_goal(self.root, goal)["stopped"])

    def test_open_fix_try_with_goal_short_starts_with_per_run(self):
        goal = self.approved(n=1, goal_budget=80)
        self._raise_task_budget(goal, 200)
        self._write_units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="muse-build", spent_uu=30)
        writer = goallog.Writer(_gs19.events_path(self.root, goal, "T-01"), self.clock).open()
        writer.append("check_result", {"n": 1, "verdict": "fail"})
        self.move(goal, "T-01", "failed", "tester", spent_uu=30)
        lines = []
        env = _gr19.Env(self.root, clock=self.clock, out=lines.append)
        fix = _gr19._FixRun(env, goal, "T-01")
        cap, _before = fix.step_budget("builder", "muse-build", "muse")
        self.assertEqual(cap, 100)
        self.assertEqual(lines, ["Goal G-0001 task T-01: the goal budget has 30 UU left of 80 UU, less than the per-run cap of 100 UU, and the budget mode is open "  # G-0655: the line says 'less than the per-run cap', it never said 'under' it and then started with the cap
                                 "(limits.mode is open in units.yaml), so the budget does not hold the run to what is left"])
        self.assertTrue(any(e.source == _budget19.OPEN_SOURCE for e in self.entries()))
        self.assertFalse(_gs19.read_goal(self.root, goal)["stopped"])

    def test_capped_fix_try_with_goal_short_refuses_as_before(self):
        goal = self.approved(n=1, goal_budget=80)
        self._raise_task_budget(goal, 200)
        self._write_units("capped")
        self.move(goal, "T-01", "running", "start", role="builder", agent="muse-build", spent_uu=30)
        writer = goallog.Writer(_gs19.events_path(self.root, goal, "T-01"), self.clock).open()
        writer.append("check_result", {"n": 1, "verdict": "fail"})
        self.move(goal, "T-01", "failed", "tester", spent_uu=30)
        lines = []
        env = _gr19.Env(self.root, clock=self.clock, out=lines.append)
        fix = _gr19._FixRun(env, goal, "T-01")
        with self.assertRaises(_gr19._Done) as got:
            fix.step_budget("builder", "muse-build", "muse")
        out = got.exception.outcome
        self.assertEqual((out.exit, out.state, out.reason, out.word),
                         (2, "stopped", "budget", "goal_budget_spent"))
        self.assertTrue(_gs19.read_goal(self.root, goal)["stopped"])


class Q0639RefusedOrphanTests(RunCmdCase):
    """Fix 2 point 2 (Q-0639, Q-0640): a yes on a task whose branch sits at a base main does not hold.

    With real git in a temporary repository: the refused kind is detected beside work and empty; on start the branch
    is renamed to umwayi/kept/<goal>-<task>-<N> in lower case (every commit stays reachable, never deleted, never a
    leftover, never pushed) and the task builds from the start on a fresh branch from main; a second refused case
    takes N = 2; a rename failure asks as before; a branch checked out elsewhere is not touched."""

    T1 = "T-01"
    BRANCH = "umwayi/g-0001-t-01"
    KEPT_1 = "umwayi/kept/g-0001-t-01-1"
    KEPT_2 = "umwayi/kept/g-0001-t-01-2"

    def capped_unanswered(self):
        goal = self.failed_task()
        for n in (1, 2):
            out = self.failing_try(goal, n)
            self.assertEqual((out.state, out.word), ("failed", "check_failed"), self.warned)
        out = self.failing_try(goal, 3)
        self.assertEqual((out.state, out.reason), ("needs owner", gf.CAP_CAUSE), self.warned)
        return goal

    def empty_unanswered(self):
        goal = self.approved(n=1)
        out = self.run_task(goal, self.T1, [{"steps": [{"exit": 0}], "spend": 2}])
        self.assertEqual((out.state, out.reason), ("failed", "outcome"), self.warned)
        # G-0686a / G-0688a: a fix try that ends exit 0 with no change is NOT counted, up to `goalrun.NO_CHANGE_FREE` per task; only the
        # tries after those count toward the cap of three. So the cap takes the free tries plus three counted ones.
        for _n in range(gr.NO_CHANGE_FREE):
            out = self.fix(goal, [{"steps": [{"exit": 0}], "spend": 1}])
            self.assertEqual((out.state, out.reason, out.word), ("failed", "outcome", "no_commit"), self.warned)
        for _n in (1, 2):
            out = self.fix(goal, [{"steps": [{"exit": 0}], "spend": 1}])
            self.assertEqual(out.state, "failed", self.warned)
        out = self.fix(goal, [{"steps": [{"exit": 0}], "spend": 1}])
        self.assertEqual((out.state, out.reason), ("needs owner", "fix_cap"), self.warned)
        return goal

    def refused_answered(self):
        goal = self.capped_unanswered()
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        t = self.record(goal)
        self.assertEqual((t["state"], t["reason"]), ("queued", "answered"))
        self.unhouse(goal)
        rs.git(self.root, "update-ref", "refs/heads/" + self.BRANCH, t["base"])
        self.assertEqual(self.branch_tip(), t["base"])
        return goal

    def start(self, goal, scripts):
        self.make_env(scripts)
        self.said, self.warned = [], []
        return gl.run(self.ctx(), goal)

    def answer(self, goal, word):
        self.make_env([])
        self.said = []
        return gl.answer(dataclasses.replace(self.ctx(), tty=lambda: True), goal, self.T1, word)

    def unhouse(self, goal):
        path = gg.worktree_path(gg.real_root(self.root), goal, self.T1)
        rs.git(self.root, "worktree", "remove", "--force", path)
        rs.git(self.root, "worktree", "prune")
        self.assertFalse(os.path.lexists(path))

    def branch_tip(self):
        return rs.git(self.root, "rev-parse", self.BRANCH).strip()

    def kept_tip(self, kept):
        return rs.git(self.root, "rev-parse", "refs/heads/" + kept).strip()

    # ---- the three kinds, with real git -------------------------------------------------

    def test_the_three_kinds_are_detected(self):
        goal = self.capped_unanswered()
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        t = self.record(goal)
        self.unhouse(goal)
        self.assertEqual(gr.answered_orphan_point(self.root, goal, self.T1), ("work", t["base"], t["tip"]))
        rs.git(self.root, "update-ref", "refs/heads/" + self.BRANCH, t["base"])
        self.assertEqual(gr.answered_orphan_point(self.root, goal, self.T1), ("refused", t["base"], t["tip"]))
        goal2 = self.empty_unanswered()
        self.assertEqual(self.answer(goal2, "yes"), 0, self.warned)
        t2 = self.record(goal2)
        self.unhouse(goal2)
        branch2 = "umwayi/" + goal2.lower() + "-t-01"
        self.assertEqual(rs.git(self.root, "rev-parse", branch2).strip(), t2["base"])
        self.assertEqual(gr.answered_orphan_point(self.root, goal2, self.T1), ("empty", t2["base"], ""))

    # ---- the rename, with real git --------------------------------------------------------

    def test_the_rename_lists_hold_only_update_ref(self):
        tip = "a" * 40
        self.assertEqual(gg.argv_for("kept_create", "/tmp/x", KEPT=self.KEPT_1, TIP=tip),
                        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C", "/tmp/x",
                         "update-ref", "refs/heads/" + self.KEPT_1, tip,
                         "0000000000000000000000000000000000000000"])
        self.assertEqual(gg.argv_for("kept_drop_old", "/tmp/x", BRANCH=self.BRANCH, TIP=tip),
                        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C", "/tmp/x",
                         "update-ref", "-d", "refs/heads/" + self.BRANCH, tip])
        self.assertEqual(gg.argv_for("kept_undo", "/tmp/x", KEPT=self.KEPT_1, TIP=tip),
                        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C", "/tmp/x",
                         "update-ref", "-d", "refs/heads/" + self.KEPT_1, tip])
        with self.assertRaises(ValueError):
            gg.argv_for("kept_create", "/tmp/x", KEPT=self.BRANCH, TIP=tip)
        with self.assertRaises(ValueError):
            gg.argv_for("kept_drop_old", "/tmp/x", BRANCH=self.BRANCH, TIP="xyz")
        with self.assertRaises(ValueError):
            gg.argv_for("branch_rename", "/tmp/x", BRANCH=self.BRANCH, KEPT=self.KEPT_1)
        for name, (_, words, _) in gg.KEPT_COMMANDS.items():
            for w in words:
                self.assertNotEqual(w, "branch", f"{name} holds the word 'branch'")

    def test_the_rename_frees_the_task_name_and_keeps_every_commit(self):
        goal = self.refused_answered()
        refused = self.record(goal)["base"]
        before = rs.git(self.root, "rev-list", "--count", self.BRANCH).strip()
        self.assertEqual(gg.first_free_kept(self.root, "G-0001", self.T1), self.KEPT_1)
        self.assertTrue(gg.rename_kept(self.root, self.BRANCH, self.KEPT_1, refused))
        self.assertEqual(self.kept_tip(self.KEPT_1), refused)
        self.assertEqual(rs.git(self.root, "rev-list", "--count", self.KEPT_1).strip(), before,
                        "every refused commit stays reachable from the kept branch")
        self.assertFalse(rs.git(self.root, "rev-parse", "--verify", "--quiet",
                                "refs/heads/" + self.BRANCH, check=False),
                        "the task name is free after the rename")
        self.assertEqual(gg.leftover(self.root, goal, self.T1), [],
                        "a kept branch is never counted as a leftover of the task")

    def test_a_failed_create_changes_nothing_and_loses_no_commit(self):
        goal = self.refused_answered()
        refused = self.record(goal)["base"]
        main = rs.git(self.root, "rev-parse", "refs/heads/main").strip()
        rs.git(self.root, "update-ref", "refs/heads/" + self.KEPT_1, main)
        before = rs.git(self.root, "rev-list", "--all", "--count").strip()
        self.assertFalse(gg.rename_kept(self.root, self.BRANCH, self.KEPT_1, refused))
        self.assertEqual(self.branch_tip(), refused, "the old branch still stands at the tip")
        self.assertEqual(self.kept_tip(self.KEPT_1), main, "the taken kept name is untouched")
        self.assertEqual(rs.git(self.root, "rev-list", "--all", "--count").strip(), before,
                        "no commit is left reachable from no ref")

    def test_a_failed_drop_rolls_the_kept_name_back_and_loses_no_commit(self):
        goal = self.refused_answered()
        refused = self.record(goal)["base"]
        before = rs.git(self.root, "rev-list", "--all", "--count").strip()
        real = gg.run_git

        def through(name, root, **kw):
            if name == "kept_drop_old":
                return gg.GitResult(1, b"")
            return real(name, root, **kw)

        with mock.patch.object(gg, "run_git", side_effect=through):
            self.assertFalse(gg.rename_kept(self.root, self.BRANCH, self.KEPT_1, refused))
        self.assertEqual(self.branch_tip(), refused, "the old branch still stands at the tip")
        self.assertFalse(rs.git(self.root, "rev-parse", "--verify", "--quiet",
                                "refs/heads/" + self.KEPT_1, check=False),
                        "the kept name is removed again after the failed drop")
        self.assertEqual(rs.git(self.root, "rev-list", "--all", "--count").strip(), before,
                        "no commit is left reachable from no ref")

    # ---- the start: renamed aside, rebuilt from the start ----------------------------------

    def test_a_refused_start_renames_and_builds_from_the_start(self):
        goal = self.refused_answered()
        refused = self.record(goal)["base"]
        code = self.start(goal, [{"steps": rs.builder_steps(), "spend": 2},
                               {"steps": rs.tester_steps(), "spend": 1},
                               {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(code, 0, self.warned)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.warned)
        self.assertEqual(self.builders_started(), 1, "the task builds from the start")
        self.assertEqual(self.kept_tip(self.KEPT_1), refused,
                        "every refused commit stays reachable from the kept branch")
        self.assertEqual(self.branch_tip(), self.record(goal)["tip"], "the task rebuilt its own branch")
        self.assertNotEqual(self.branch_tip(), refused, "the rebuilt branch holds the new work")
        self.assertTrue(any(self.BRANCH in line and self.KEPT_1 in line for line in self.said), self.said)
        self.assertNotIn(self.KEPT_1, [text for _kind, text in gg.leftover(self.root, goal, self.T1)],
                        "a kept branch is never counted as a leftover of the task")

    def test_a_second_refused_case_takes_n_2(self):
        goal = self.refused_answered()
        refused = self.record(goal)["base"]
        main = rs.git(self.root, "rev-parse", "refs/heads/main").strip()
        rs.git(self.root, "branch", self.KEPT_1, main)
        self.assertEqual(gg.first_free_kept(self.root, "G-0001", self.T1), self.KEPT_2)
        code = self.start(goal, [{"steps": rs.builder_steps(), "spend": 2},
                               {"steps": rs.tester_steps(), "spend": 1},
                               {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(code, 0, self.warned)
        self.assertEqual(self.kept_tip(self.KEPT_1), main, "the first kept branch is untouched")
        self.assertEqual(self.kept_tip(self.KEPT_2), refused)

    def test_a_rename_failure_asks_as_before(self):
        goal = self.refused_answered()
        refused = self.record(goal)["base"]
        with mock.patch.object(gg, "rename_kept", return_value=False):
            self.assertEqual(self.start(goal, []), 3, self.warned)
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"), self.warned)
        self.assertEqual(self.branch_tip(), refused, "a branch a rename refused stays where it is")
        self.assertFalse(rs.git(self.root, "rev-parse", "--verify", "--quiet",
                                "refs/heads/" + self.KEPT_1, check=False),
                        "no kept branch is made when the rename fails")

    def test_a_branch_checked_out_elsewhere_is_not_touched(self):
        goal = self.refused_answered()
        refused = self.record(goal)["base"]
        elsewhere = str(self.root) + "-elsewhere"
        self.addCleanup(shutil.rmtree, elsewhere, True)
        rs.git(self.root, "worktree", "add", elsewhere, self.BRANCH)
        try:
            self.assertIsNone(gr.answered_orphan_point(self.root, goal, self.T1))
            self.assertEqual(self.start(goal, []), 3, self.warned)
            self.assertEqual(self.task_state(goal), ("needs owner", "leftover"), self.warned)
        finally:
            rs.git(self.root, "worktree", "remove", elsewhere)
        self.assertEqual(self.branch_tip(), refused)
        self.assertFalse(rs.git(self.root, "rev-parse", "--verify", "--quiet",
                                "refs/heads/" + self.KEPT_1, check=False))

    # ---- the answer -----------------------------------------------------------------------

    def test_answer_yes_for_a_refused_branch_says_it_is_renamed_aside(self):
        goal = self.capped_unanswered()
        t = self.record(goal)
        self.unhouse(goal)
        rs.git(self.root, "update-ref", "refs/heads/" + self.BRANCH, t["base"])
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        text = "\n".join(self.said)
        self.assertIn("starts the task over", text)
        self.assertIn("renames the branch aside", text)
        self.assertIn("fresh branch from main", text)
        self.assertNotIn("leftover", text)

    def test_answer_yes_with_only_a_branch_left_names_the_branch(self):
        goal = self.approved(n=1)
        self.make_env([{"steps": rs.builder_steps(), "spend": 2},
                       {"steps": rs.tester_steps(("unclear",)), "spend": 1}])
        self.said, self.warned = [], []
        out = gr.run_task(self.env, goal, self.T1)
        self.assertEqual((out.state, out.reason), ("needs owner", "unclear"))
        self.unhouse(goal)
        self.assertEqual(self.answer(goal, "yes"), 0, self.warned)
        text = "\n".join(self.said)
        self.assertIn(f"git branch -d {self.BRANCH}", text)
        self.assertNotIn("git worktree remove", text)

    def test_a_branch_only_leftover_names_the_branch(self):
        """G-0677q: a branch at the tip of main (no work in it) is parked by umwayi at once and the task starts on a fresh branch, so it is no
        longer a refusal for the owner. A branch that holds commits main lacks is tested in tests/test_g0677q_builds.py."""
        goal = self.approved(n=1)
        rs.git(self.root, "branch", self.BRANCH)
        self.said = []
        self.start(goal, [])
        self.assertNotEqual(self.task_state(goal), ("needs owner", "leftover"), self.warned)
        self.assertTrue(any("is parked as" in line for line in self.said), self.said)
        # G-0683 (guide G-0394 ask 5): the behavior, not only the words: the empty branch is renamed aside at the tip of main, kept and not deleted
        main = rs.git(self.root, "rev-parse", "refs/heads/main").strip()
        self.assertEqual(rs.git(self.root, "rev-parse", "refs/heads/" + self.KEPT_1).strip(), main)
        self.assertTrue(any(self.KEPT_1 in line and self.BRANCH in line for line in self.said), self.said)


from tests.goal import goalsupport as _goalsupport  # noqa: E402
from tests.goal import test_loop_keeps_ready as _keeps  # noqa: E402


class Q0654GuideTurnTests(cs.CmdCase):
    """Fix 3 point 1 (Q-0654): a refused plan is never approved, so the turn passes from the guide of the newest
    goal that started a planning run (made by `goal next`, planned or refused), not from the approved template."""

    GUIDE2 = """  - name: claude-guide2
    platform: claude-code
    command: claude
    workdir: {work}
"""

    def setUp(self):
        super().setUp()
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + self.GUIDE2.replace("{work}", str(self.work)),
                        encoding="utf-8")
        self.template = self.g_approved(1)
        self.g = gs.read_goal(self.root, self.template)

    def turn(self, names):
        return goalloop._guide_turn(self.ctx(), self.g, {goalloop.GUIDES_ENV: names})

    def next_goal(self, guide, n, refused=True):
        goal = gs.start_goal(self.root, f"Plan the queue task Q-000{n}: Do numbered piece of work {n}.", guide, 20,
                             when=self.when, now=self.clock())
        if refused:
            gs.refuse_plan(self.root, goal, guide, "builder", when=self.when, now=self.clock())
        else:
            gs.record_plan(self.root, goal, gp.parse_plan(_goalsupport.plan_bytes(1)), guide, when=self.when,
                           now=self.clock())
        return goal

    def test_a_refused_goal_moves_the_turn_to_the_other_guide(self):
        self.next_goal("claude-guide", 1)
        self.assertEqual(self.turn("claude-guide,claude-guide2"), ("claude-guide2", "", ""))

    def test_the_turn_alternates_back_after_the_other_guide_fails(self):
        self.next_goal("claude-guide", 1)
        self.next_goal("claude-guide2", 2)
        self.assertEqual(self.turn("claude-guide,claude-guide2"),
                         ("claude-guide", self.g["guide_model"], self.g["guide_effort"]))

    def test_a_waiting_plan_goal_moves_the_turn_too(self):
        self.next_goal("claude-guide", 1, refused=False)
        self.assertEqual(self.turn("claude-guide,claude-guide2"), ("claude-guide2", "", ""))

    def test_a_list_of_one_guide_keeps_todays_turn(self):
        self.next_goal("claude-guide", 1)
        self.assertEqual(self.turn("claude-guide"),
                         ("claude-guide", self.g["guide_model"], self.g["guide_effort"]))

    def test_an_unreadable_goal_record_is_skipped(self):
        self.next_goal("claude-guide", 1)
        newest = self.next_goal("claude-guide2", 2)
        (gs.goal_dir(self.root, newest) / "goal.json").write_text("broken", encoding="utf-8")
        self.assertEqual(self.turn("claude-guide,claude-guide2"), ("claude-guide2", "", ""))

    def test_with_no_started_goal_the_template_decides(self):
        self.assertEqual(self.turn("claude-guide,claude-guide2"), ("claude-guide2", "", ""))


class Q0654LoopTurnTests(_keeps.ReadyCase):
    """The loop level: after a refused plan the next planned goal gets the other guide."""

    GUIDE2 = Q0654GuideTurnTests.GUIDE2

    def setUp(self):
        super().setUp()
        from umwayi import roundloop  # G-0652: a row's next round waits ROUND_WAIT_S after a refusal; these tests refuse at once on purpose
        wait = mock.patch.object(roundloop, "ROUND_WAIT_S", 0)
        wait.start()
        self.addCleanup(wait.stop)
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + self.GUIDE2.replace("{work}", str(self.work)),
                        encoding="utf-8")

    def test_after_a_refusal_the_next_goal_gets_the_other_guide(self):
        goal = self.g_ready(1)
        self.task_row()
        refuse = {"steps": [], "spend": 1, "exit": 2}
        with mock.patch.object(goalloop, "PLAN_AGAIN_PASSES", 2), \
                mock.patch.dict(os.environ, {goalloop.GUIDES_ENV: "claude-guide,claude-guide2"}):
            self.run_loop(goal, passes=12, scripts=[refuse] * 12)
        self.assertEqual([c[0] for c in self.calls], ["claude-guide2", "claude-guide"])


class Q0656PlanGiveUpTests(loop_all.AllCase):
    """Fix 3 point 2 (Q-0656): the plan-lane back-off (`PLAN_AGAIN_PASSES`, `plan_misses`) never engaged, because the
    plan lane resets `planned` every pass and a loop restart makes a new state. After the same guide fails the same
    way 3 times in a row, with every guide of the list failed since the last plan that was made, the plan lane plans
    nothing more in this run and says one line."""

    def setUp(self):
        super().setUp()
        from umwayi import roundloop  # G-0652: a row's next round waits ROUND_WAIT_S after a refusal; these tests refuse at once on purpose
        wait = mock.patch.object(roundloop, "ROUND_WAIT_S", 0)
        wait.start()
        self.addCleanup(wait.stop)

    def run_plans(self, goal, passes, scripts, ready=False):
        c = self.ctx(scripts)
        with contextlib.ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            stack.enter_context(mock.patch.dict(os.environ, {goalloop.LANE_ENV: "plan"}))
            if not ready:  # G-0580 tests the readiness mark itself with `ready=True`
                stack.enter_context(mock.patch("umwayi.roleseats.mark_not_ready", return_value=False))  # G-0575: these tests count refusals of one guide; a mark would stop the draw first
            return goalloop.run_loop(c, goal, 1, passes, self.nap)

    def add_row(self, title, rec=""):
        return taskqueue.add(self.root, "task", title, rec, self.when)

    def idle(self, rows=3):
        goal = self.g_ready(1)
        self.to_review(goal, "T-01")
        self.publishing = False
        for i in range(rows):
            self.add_row(f"Small piece of work number {i}", "in deploy/driver.py")
        return goal

    def refuse(self, n):
        return [{"steps": [], "spend": 1, "exit": 2} for _ in range(n)]

    def test_three_builder_refusals_stop_the_plan_lane_with_one_line(self):
        goal = self.idle()
        with mock.patch.dict(os.environ, {goalloop.GUIDES_ENV: "claude-guide"}):
            self.assertEqual(self.run_plans(goal, 5, self.refuse(5)), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 3)
        last = sorted(new)[-1]
        lines = [line for line in self.out + self.err if "nothing more is planned in this run" in line]
        self.assertEqual(len(lines), 1, self.out + self.err)
        self.assertIn("claude-guide failed 3 times (refused as builder)", lines[0])
        self.assertIn("since the last plan that was made", lines[0])
        self.assertIn(f"umwayi goal show {last}", lines[0])
        self.assertIn("and the logbook", lines[0])
        self.assertIn("planning stopped after repeated failures", self.text())

    def test_a_guide_refused_once_is_out_of_the_draw_until_the_mark_ends(self):
        """G-0580 (review G-0383 point 3): with the readiness mark ON, one refusal takes the guide out of the draw; it is drawn again after the mark."""
        import time
        from umwayi import roleseats
        goal = self.idle()
        with mock.patch.dict(os.environ, {goalloop.GUIDES_ENV: "claude-guide"}):
            self.assertEqual(self.run_plans(goal, 1, self.refuse(1), ready=True), 0, self.err)
        names = ["claude-guide", "u-vibe"]
        now = time.time()
        self.assertEqual(roleseats.cooling(self.root, now), {"claude-guide"})
        self.assertNotIn("claude-guide", roleseats.pool(self.root, "guide", names, now=now))
        later = now + roleseats.COOL_S + 5  # the injected clock: the mark ends after COOL_S seconds
        self.assertEqual(roleseats.cooling(self.root, later), set())
        self.assertIn("claude-guide", roleseats.pool(self.root, "guide", names, now=later))

    def test_a_restart_reads_the_count_from_the_goal_records(self):
        goal = self.idle()
        for n in (1, 2, 3):
            made = gs.start_goal(self.root, f"Plan the queue task Q-000{n}: Do numbered piece of work {n}.",
                                 "claude-guide", 20, when=self.when, now=self.clock())
            gs.refuse_plan(self.root, made, "claude-guide", "builder", when=self.when, now=self.clock())
        with mock.patch.dict(os.environ, {goalloop.GUIDES_ENV: "claude-guide"}):
            self.assertEqual(self.run_plans(goal, 2, self.refuse(2)), 0, self.err)
        self.assertEqual([g for g in gs.list_goals(self.root) if g != goal and gs.read_goal(self.root, g)["plan"] is None
                          and not gs.read_goal(self.root, g)["refused"]], [])
        self.assertEqual(len([g for g in gs.list_goals(self.root) if g != goal]), 3)
        lines = [line for line in self.out + self.err if "nothing more is planned in this run" in line]
        self.assertEqual(len(lines), 1, self.out + self.err)
        self.assertIn("claude-guide failed 3 times (refused as builder)", lines[0])

    def test_a_plan_that_is_made_clears_the_count(self):
        goal = self.idle()
        st = goalloop._State()
        c = self.ctx(self.refuse(1))
        g = goalloop._recorded_planner(c, goal)
        with mock.patch.dict(os.environ, {goalloop.GUIDES_ENV: "claude-guide"}):
            self.assertFalse(goalloop._plan_give_up(c, st))  # seeds from the records: no refusal on record
            st.plan_fail_hist = [("claude-guide", "builder")] * 2
            self.assertFalse(goalloop._plan_give_up(c, st))  # only 2 in a row
        made = [{"steps": [cs.plan_line(1)], "spend": 5}]
        c = self.ctx(made)
        self.assertEqual(goalloop._plan_once(c, goal, g, st), "made")
        self.assertEqual(st.plan_fail_hist, [])

    def test_a_guide_that_was_never_asked_holds_the_lane_open(self):
        goal = self.idle(rows=4)
        with mock.patch.dict(os.environ, {goalloop.GUIDES_ENV: "claude-guide,claude-guide2"}):
            self.assertEqual(self.run_plans(goal, 5, self.refuse(5)), 0, self.err)
        self.assertEqual(len([g for g in gs.list_goals(self.root) if g != goal]), 5)
        self.assertFalse(any("nothing more is planned in this run" in line for line in self.out + self.err))

    def test_alternating_failures_of_two_guides_stop_the_lane(self):
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n"
                        + Q0654GuideTurnTests.GUIDE2.replace("{work}", str(self.work)), encoding="utf-8")
        goal = self.idle(rows=4)
        with mock.patch.dict(os.environ, {goalloop.GUIDES_ENV: "claude-guide,claude-guide2"}):
            self.assertEqual(self.run_plans(goal, 6, self.refuse(6)), 0, self.err)
        new = [g for g in gs.list_goals(self.root) if g != goal]
        self.assertEqual(len(new), 5)
        lines = [line for line in self.out + self.err if "nothing more is planned in this run" in line]
        self.assertEqual(len(lines), 1, self.out + self.err)
        self.assertIn("claude-guide2 failed 3 times (refused as builder)", lines[0])
        self.assertIn("claude-guide failed 2 times (refused as builder)", lines[0])


class Q0655RefusedRunTests(cs.CmdCase):
    """Fix 3 point 3 (Q-0655): a plan refused as `builder` records the exit code of the guide's run and the number
    of requests it made (read from the settled report in the logbook, never the helper's output), and the fixed word
    `max_turns` when the requests equal the guide agent's `max_turns`. The loop's refusal line gains the same words."""

    GUIDE_MAX = """  - name: claude-max
    platform: claude-code
    command: claude
    workdir: {work}
    max_turns: 12
"""

    def add_max_guide(self):
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + self.GUIDE_MAX.replace("{work}", str(self.work)),
                        encoding="utf-8")

    def refused_start(self, guide, scripts):
        code = self.call("start", cs.GOAL_TEXT, guide, 20, scripts=scripts)
        self.assertEqual(code, 2, self.err)
        return gs.list_goals(self.root)[-1]

    def test_exit_code_and_requests_are_recorded(self):
        goal = self.refused_start("claude-guide", [{"steps": [], "spend": 5, "exit": 2}])
        g = gs.read_goal(self.root, goal)
        self.assertEqual((g["refused"], g.get(gs.REFUSED_EXIT_KEY), g.get(gs.REFUSED_REQUESTS_KEY)),
                         ("builder", 2, 0))
        self.assertNotIn(gs.REFUSED_MAX_TURNS_KEY, g)
        self.assertIn("builder: exit code 2, 0 requests", self.err[0])
        self.assertNotIn("used all", self.err[0])

    def test_max_turns_word_and_sentence(self):
        from umwayi import budget as _budget
        self.add_max_guide()
        real = _budget.settle_text

        def settle(run, agent, platform, reserved, reading, report):
            report = dict(report or {}, requests=12, models=["m"], accepted=1, refused={},
                          by_type={"input": 1, "output": 1, "cache_read": 0, "cache_creation": 0})
            return real(run, agent, platform, reserved, reading, report)

        with mock.patch.object(_budget, "settle_text", side_effect=settle):
            goal = self.refused_start("claude-max", [{"steps": [], "spend": 5, "exit": 2}])
        g = gs.read_goal(self.root, goal)
        self.assertEqual((g.get(gs.REFUSED_EXIT_KEY), g.get(gs.REFUSED_REQUESTS_KEY), g.get(gs.REFUSED_MAX_TURNS_KEY)),
                         (2, 12, True))
        self.assertIn("builder: exit code 2, 12 requests, max_turns", self.err[0])
        self.assertIn("The guide used all 12 of its turns.", self.err[0])

    def test_no_settle_leaves_requests_out(self):
        goal = self.refused_start("claude-guide", [{"steps": [], "spend": None, "exit": 2}])
        g = gs.read_goal(self.root, goal)
        self.assertEqual(g.get(gs.REFUSED_EXIT_KEY), 2)
        self.assertNotIn(gs.REFUSED_REQUESTS_KEY, g)
        self.assertNotIn(gs.REFUSED_MAX_TURNS_KEY, g)
        self.assertIn("builder: exit code 2", self.err[0])

    def test_guide_run_requests_reads_the_newest_settle_of_the_agent(self):
        from umwayi import budget as _budget
        from umwayi import goalrun as _gr
        from umwayi import units as _units
        from umwayi import logbook as _logbook
        mark = _gr.logbook_mark(self.root)

        def plant(run, agent, requests):
            _logbook.append(self.root, _budget.entry(
                self.when, _budget.reserve_text(run, agent, "claude-code", 5 * _units.MICROS_PER_UU),
                "test double", "nothing"))
            _logbook.append(self.root, _budget.entry(
                self.when, _budget.settle_text(run, agent, "claude-code", 5 * _units.MICROS_PER_UU,
                                               _units.Reading("measured", 5 * _units.MICROS_PER_UU, "test"),
                                               {"requests": requests, "models": [], "accepted": 1, "refused": {},
                                                "by_type": {}}),
                "test double", "nothing"))

        plant("a" * 16, "claude-guide", 4)
        plant("b" * 16, "other-guide", 9)
        plant("c" * 16, "claude-guide", 12)
        if mark is None:
            mark = 0
        self.assertEqual(_gr.guide_run_requests(self.root, _gr.run_mark(mark, frozenset()), "claude-guide"), 12)
        self.assertEqual(_gr.guide_run_requests(self.root, _gr.run_mark(mark, frozenset()), "other-guide"), 9)
        self.assertIsNone(_gr.guide_run_requests(self.root, _gr.run_mark(mark, frozenset()), "nobody"))
        self.assertIsNone(_gr.guide_run_requests(self.root, None, "claude-guide"))

    def test_bad_values_are_refused(self):
        goal = gs.start_goal(self.root, "Build a small thing.", "claude-guide", 20, when=self.when, now=self.clock())
        for kw in ({"exit_code": "x"}, {"exit_code": 2, "requests": -1}, {"exit_code": 2, "max_turns": "yes"},
                   {"exit_code": 2, "requests": 3, "word": "unclear"}):
            word = kw.pop("word", "builder")
            with self.subTest(kw=kw):
                with self.assertRaises(gs.GoalError):
                    gs.refuse_plan(self.root, goal, "claude-guide", word, when=self.when, now=self.clock(), **kw)


from umwayi import goalci  # noqa: E402


class Q0646ClosedPrTests(goalsupport.GoalCase):
    """Fix 4 point 1 (Q-0646): a pull request closed without a merge leaves `in review` no longer.

    Seen live on 2026-12-15 and 16 (pull requests 444, 448, 454): the task sat in `in review` for ever while
    the loop said `Main merge waits: pull request #448 of a task in review is not open`. When GitHub says
    CLOSED for the task's own pull request, the loop records it in the task (a `pr_closed` event with the
    number only), moves the task out of `in review` to `needs owner` (reason `pr_closed`) and stops printing
    the stale line."""

    def ctx(self, said):
        return gl.make_ctx(self.root, out=said.append, err=said.append, now=self.clock())

    def in_review(self, number=448):
        goal = self.approved(1)
        branch = gp.branch_name(goal, "T-01")
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "in review", "checked", branch=branch, tip="a" * 40)
        return goal, branch, [(goal, "T-01", number, branch)]

    def closed_events(self, goal):
        data = gs.events_path(self.root, goal, "T-01").read_bytes()
        return [e for e in goallog.read(data)[0] if e["kind"] == goallog.PR_CLOSED_KIND]

    def test_a_closed_pull_request_is_recorded_and_needs_the_owner(self):
        goal, _branch, mine = self.in_review()
        said = []
        with mock.patch.object(goalpr, "pr_state", return_value="CLOSED"):
            left = goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine, [7])
        self.assertEqual(left, [])
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "pr_closed"))
        self.assertEqual([e["data"] for e in self.closed_events(goal)], [{"pr": 448}])
        self.assertEqual(said, ["Loop: pull request #448 was closed without being merged. Goal %s task T-01 needs "
                                "you (reason pr_closed)." % goal])
        rows = [r for r in taskqueue.list_rows(self.root) if r.status == "open"]
        self.assertTrue(any("pr_closed" in r.title for r in rows), [r.title for r in rows])

    def test_a_second_pass_says_nothing_again(self):
        goal, _branch, mine = self.in_review()
        said = []
        with mock.patch.object(goalpr, "pr_state", return_value="CLOSED"):
            self.assertEqual(goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine,
                                                              [7]), [])
            self.assertEqual(goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine,
                                                              [7]), [])
        self.assertEqual(len(self.closed_events(goal)), 1)
        self.assertEqual(len(said), 1)

    def test_an_open_pull_request_is_left_alone(self):
        goal, _branch, mine = self.in_review()
        said = []
        with mock.patch.object(goalpr, "pr_state", return_value="OPEN"):
            self.assertEqual(goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine,
                                                              [7]), mine)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.assertEqual(self.closed_events(goal), [])
        self.assertEqual(said, [])

    def test_a_merged_pull_request_is_left_for_sync(self):
        goal, _branch, mine = self.in_review()
        said = []
        with mock.patch.object(goalpr, "pr_state", return_value="MERGED"):
            self.assertEqual(goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine,
                                                              [7]), mine)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.assertEqual(self.closed_events(goal), [])
        self.assertEqual(said, [])

    def test_an_unreadable_pull_request_is_left_alone(self):
        goal, _branch, mine = self.in_review()
        said = []
        with mock.patch.object(goalpr, "pr_state", return_value=None):
            self.assertEqual(goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine,
                                                              [7]), mine)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.assertEqual(said, [])

    def test_an_entry_of_another_branch_is_left_alone(self):
        goal, _branch, _mine = self.in_review()
        mine = [(goal, "T-01", 448, "umwayi/g-0001-t-99")]
        said = []
        with mock.patch.object(goalpr, "pr_state", return_value="CLOSED"):
            self.assertEqual(goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine,
                                                              [7]), mine)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.assertEqual(said, [])

    def test_a_busy_lock_leaves_it_for_the_next_pass(self):
        goal, _branch, mine = self.in_review()
        said = []
        with mock.patch.object(goalpr, "pr_state", return_value="CLOSED"), \
                mock.patch.object(gs, "lock", side_effect=gs.GoalLockBusy("busy")):
            self.assertEqual(goalci.note_closed_without_merge(self.ctx(said), said.append, "owner/project", mine,
                                                              [7]), mine)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.assertEqual(self.closed_events(goal), [])
        self.assertEqual(said, [])


class Q0646ClosedPrLoopTests(conflict.Case):
    """Fix 4 point 1, loop level (Q-0646): the pass that finds the close records it and the stale
    `Main merge waits ... is not open` line is gone."""

    def text(self):
        return "\n".join(self.out) + "\n" + "\n".join(self.err)

    def test_a_closed_pull_request_leaves_review_and_stops_the_stale_line(self):
        with mock.patch.object(goalpr, "open_numbers", return_value=[]), \
                mock.patch.object(goalpr, "pr_state", return_value="CLOSED"):
            self.assertEqual(self.loop(passes=1, helpers=0), 0, self.err)
        t = gs.read_task(self.root, self.goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "pr_closed"))
        self.assertIn("#7 was closed without being merged", self.text())
        self.assertNotIn("is not open", self.text())

    def test_a_merged_pull_request_keeps_the_wait_line(self):
        with mock.patch.object(goalpr, "open_numbers", return_value=[]), \
                mock.patch.object(goalpr, "pr_state", return_value="MERGED"):
            self.assertEqual(self.loop(passes=1, helpers=0), 0, self.err)
        self.assertEqual(gs.read_task(self.root, self.goal, "T-01")["state"], "in review")
        self.assertIn("is not open", self.text())


class Q0592MergedFromFailedTests(cs.CmdCase):
    """Fix 4 point 2 (Q-0592): a failed task whose own pull request is merged is recorded as merged.

    Step 4 of try 6 listed the failed tasks beside the waiting ones, so the merge step looks at their green
    heads; the record itself (`goal merged --commit`, as the driver's `record_merged` runs it) still refused
    every state but `in review` and `needs owner`. With the commit on the local main, a failed task is merged
    (declared) too, with the number only."""

    def failed(self):
        goal = self.g_approved()
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        return goal

    def stopped(self):
        goal = self.g_approved()
        self.move(goal, "T-01", "stopped", "owner")
        return goal

    def test_a_failed_task_with_a_merged_commit_is_merged(self):
        from tests.goal import runsupport as rs
        goal = self.failed()
        sha = rs.git(self.root, "rev-parse", "HEAD")
        self.assertEqual(self.call("merged", goal, "T-01", sha), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"], t["commit"]), ("merged", "declared", sha))
        self.assertIn("is merged (declared", "\n".join(self.out))

    def test_a_failed_task_with_a_commit_that_is_not_on_main_is_refused(self):
        goal = self.failed()
        self.assertEqual(self.call("merged", goal, "T-01", "b" * 40), 2)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "failed")

    def test_a_stopped_task_is_still_refused(self):
        from tests.goal import runsupport as rs
        goal = self.stopped()
        sha = rs.git(self.root, "rev-parse", "HEAD")
        self.assertEqual(self.call("merged", goal, "T-01", sha), 2)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "stopped")


class Q0645BehindStuckTests(unittest.TestCase):
    """Fix 4 point 3 (Q-0645, Q-0447), the read: a pull request behind main counts as held when its CI is red
    or both judges rejected it with fix tries left, and only then. Anything unreadable is not held."""

    HEAD = "c" * 40

    def ctx(self):
        import types

        return types.SimpleNamespace(root="/nonexistent", now=1700000000, when="2026-12-15")

    def events(self, *items):
        lines = []
        for n, (kind, data) in enumerate(items, 1):
            lines.append(goallog.make_line(n, "2026-12-15T00:00:00Z", kind, data))
        return goallog.read(b"".join(lines))[0]

    def panel(self, rejects=2, head=None):
        return (goallog.PANEL_KIND, {"pr": 7, "head": head or self.HEAD, "codes": ["tests_fail"],
                                     "rejects": rejects})

    def fix_try(self, n=1):
        return ("fix_try", {"try_n": n, "result": "failed", "cause": "check_failed"})

    def stuck(self, events):
        from umwayi import goalgit as gg

        with mock.patch.object(gg, "branch_behind_origin", return_value=True), \
                mock.patch.object(goalci, "_events", return_value=events), \
                mock.patch("shutil.which", return_value=None):
            return goalloop._behind_and_stuck(self.ctx(), "G-0001", "T-01", 7, "umwayi/g-0001-t-01",
                                              self.HEAD, "owner/project")

    def stuck_runs(self, events, runs):
        from umwayi import goalgit as gg

        with mock.patch.object(gg, "branch_behind_origin", return_value=True), \
                mock.patch.object(goalci, "_events", return_value=events), \
                mock.patch("shutil.which", return_value="/fake/gh"), \
                mock.patch.object(goalci, "read_runs", return_value=runs):
            return goalloop._behind_and_stuck(self.ctx(), "G-0001", "T-01", 7, "umwayi/g-0001-t-01",
                                              self.HEAD, "owner/project")

    def test_a_branch_that_is_not_behind_is_not_held(self):
        from umwayi import goalgit as gg

        with mock.patch.object(gg, "branch_behind_origin", return_value=False):
            self.assertFalse(goalloop._behind_and_stuck(self.ctx(), "G-0001", "T-01", 7, "umwayi/g-0001-t-01",
                                                       self.HEAD, "owner/project"))

    def test_red_ci_holds(self):
        runs = [{"status": "completed", "conclusion": "failure"}]
        self.assertTrue(self.stuck_runs(self.events(), runs))

    def test_green_ci_without_a_reject_does_not_hold(self):
        runs = [{"status": "completed", "conclusion": "success"}]
        self.assertFalse(self.stuck_runs(self.events(), runs))

    def test_both_rejects_hold_with_tries_left(self):
        self.assertTrue(self.stuck(self.events(self.panel())))

    def test_a_split_vote_does_not_hold(self):
        self.assertFalse(self.stuck(self.events(self.panel(rejects=1))))

    def test_a_reject_of_another_head_does_not_hold(self):
        self.assertFalse(self.stuck(self.events(self.panel(head="d" * 40))))

    def test_a_reject_after_a_passed_try_does_not_hold(self):
        events = self.events(self.panel(), ("fix_try", {"try_n": 1, "result": "passed"}))
        self.assertFalse(self.stuck(events))

    def test_a_reject_at_the_cap_does_not_hold(self):
        events = self.events(self.panel(), self.fix_try(1), self.fix_try(2), self.fix_try(3))
        self.assertFalse(self.stuck(events))

    def test_red_at_the_cap_does_not_hold(self):
        events = self.events(self.fix_try(1), self.fix_try(2), self.fix_try(3))
        runs = [{"status": "completed", "conclusion": "failure"}]
        self.assertFalse(self.stuck_runs(events, runs))

    def test_an_unreadable_branch_does_not_hold(self):
        from umwayi import goalgit as gg

        with mock.patch.object(gg, "branch_behind_origin", side_effect=OSError("cut")):
            self.assertFalse(goalloop._behind_and_stuck(self.ctx(), "G-0001", "T-01", 7, "umwayi/g-0001-t-01",
                                                       self.HEAD, "owner/project"))


class JobsGitHub(conflict.FakeGitHub):
    """The conflict fake with empty job lists, so the CI step of a red head ends as outside the shards
    instead of asking a call the fake does not know."""

    def __call__(self, argv):
        import json as _json

        words = argv[1:]
        if words[:2] == ["run", "view"]:
            return 0, _json.dumps({"jobs": []}).encode()
        return super().__call__(argv)


class Q0645BehindMergeLoopTests(conflict.Case):
    """Fix 4 point 3, loop level (Q-0645, Q-0447): a mergeable pull request that is behind main and held is
    merged like a conflicting one, once, before the next fix try. No new git words: the merge below is the
    step that already merges a conflicting pull request."""

    theirs = {"other.txt": "from main\n"}

    def fetch(self):
        from tests.goal import runsupport as rs

        rs.git(self.root, "fetch", "-q", "origin", "main")

    def github_with(self, **kw):
        mine = JobsGitHub(self.bare, self.branch)
        mine.mergeable = kw.get("mergeable", "MERGEABLE")
        mine.runs = kw.get("runs", [])
        return mine

    def loop_with(self, fresh=True, **kw):
        if fresh:
            self.fetch()  # the read is as fresh as the last fetch, as the merge itself
        mine = self.github_with(**kw)
        with mock.patch.object(goalpr, "_gh", mine):
            return self.loop(passes=1, helpers=0)

    def test_a_behind_red_pull_request_is_merged_first(self):
        self.assertEqual(self.loop_with(runs=[("completed", "failure")]), 0, self.err)
        self.assert_merged_and_pushed()
        self.assertEqual(self.order, ["tool", "check passed", "push"])

    def test_a_behind_rejected_pull_request_is_merged_first(self):
        writer = goallog.Writer(gs.events_path(self.root, self.goal, "T-01"), lambda: self.clock())
        writer.open().append(goallog.PANEL_KIND, {"pr": conflict.PR, "head": self.head, "codes": ["tests_fail"],
                                                  "rejects": 2})
        self.assertEqual(self.loop_with(), 0, self.err)
        self.assert_merged_and_pushed()
        self.assertEqual(self.order, ["tool", "check passed", "push"])

    def test_a_green_pull_request_is_left_alone(self):
        self.assertEqual(self.loop_with(fresh=False), 0, self.err)
        self.assert_nothing_done()


class Q0629AnswerLockWaitTests(cs.CmdCase):
    """Fix 4 point 4 (Q-0629): `goal answer` is refused at once no longer while the loop holds the goal lock.
    It waits a bounded time (30 seconds, polled) for the lock and then says so in one fixed line. It stays an
    owner command that refuses non-terminal use."""

    def needs_owner(self):
        goal = self.g_approved()
        self.move(goal, "T-01", "needs owner", "unclear")
        return goal

    def counting_sleep(self, sleeps):
        real = self.sleep

        def sleep(seconds):
            sleeps.append(seconds)
            return real(seconds)
        self.sleep = sleep

    def test_answer_waits_for_the_lock_then_answers(self):
        goal = self.needs_owner()
        real_lock = gs.lock
        calls = []

        def fake_lock(root):
            calls.append(1)
            if len(calls) < 3:
                raise gs.GoalLockBusy("busy")
            return real_lock(root)

        sleeps = []
        self.counting_sleep(sleeps)
        with mock.patch.object(gs, "lock", side_effect=fake_lock):
            self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [gl.ANSWER_LOCK_POLL_S] * 2)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")

    def test_answer_refuses_after_thirty_seconds_with_one_fixed_line(self):
        goal = self.needs_owner()
        sleeps = []
        self.counting_sleep(sleeps)
        with mock.patch.object(gs, "lock", side_effect=gs.GoalLockBusy("busy")):
            self.assertEqual(self.call("answer", goal, "T-01", "yes"), 2)
        self.assertEqual(sleeps, [gl.ANSWER_LOCK_POLL_S] * 59)
        self.assertEqual(sum(sleeps), gl.ANSWER_LOCK_S - gl.ANSWER_LOCK_POLL_S)
        line = "Goal answer waited 30 seconds for the goal lock. Nothing changed."
        self.assertEqual("\n".join(self.err).count(line), 1, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")

    def test_answer_without_a_terminal_refuses_at_once(self):
        goal = self.needs_owner()
        self.terminal = False
        sleeps = []
        self.counting_sleep(sleeps)
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 2)
        self.assertEqual(sleeps, [])
        self.assertIn("needs a terminal", "\n".join(self.err))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")


class Q0627ShardReportTests(unittest.TestCase):
    """Fix 4 point 5 (Q-0627): how the shard reports are collected, and why a rerun of only the failed CI
    job still fails `result`.

    The `result` job downloads every `report-<python>-<shard>` artifact of the run into one folder and
    `tools/ci_shards.py` reads them: `load_reports` reads every report in the folder keyed by (python,
    shard), and `verify_all` fails when a planned shard has no report. On a rerun of only the failed job the
    passed shards upload nothing new while the failed shard's upload of the same artifact name fails, so
    `result` still reads the old report of that shard. The workflow file is the owner's, so this fix writes
    no code there: the exact change is in the report, and these tests pin the collection contract here."""

    def write(self, folder, name, python="3.10", shard=1, ok=True, missing=()):
        import json as _json

        rep = {"schema": 1, "python": python, "shard": shard, "of": 1, "ok": ok, "problems": [],
               "counts": {"run": 1, "failures": 0, "errors": 0, "skipped": 1},
               "expected": ["tests.test_x.T.test_y"], "executed": ["tests.test_x.T.test_y"],
               "missing": list(missing), "unassigned_files": [], "unmapped": [],
               "discovered": {"tests/test_x.py": ["tests.test_x.T.test_y"]}, "selected": None, "seconds": {},
               "duration": 0.1}
        (folder / name).write_text(_json.dumps(rep), encoding="utf-8")
        return rep

    def plan(self):
        return {"schema": 1, "event": "manual", "full": False, "node": False,
                "python": {"run": True, "shards": [1]},
                "matrix": {"include": [{"python-version": "3.10", "shard": 1}]}}

    def assign(self):
        return {"shards": 1, "files": {"tests/test_x.py": {"shard": 1, "seconds": 1.0}}}

    def results(self):
        return {"plan": "success", "test": "success", "node": "skipped"}

    def test_one_fresh_report_per_shard_passes(self):
        from tools import ci_shards

        with tempfile.TemporaryDirectory(prefix="umwayi-reports-") as tmp:
            folder = Path(tmp)
            rep = self.write(folder, "report-3.10-1.json")
            reports, problems = ci_shards.load_reports(folder)
            self.assertEqual((problems, reports), ([], {("3.10", 1): rep}))
            self.assertEqual(ci_shards.verify_all(self.plan(), self.results(), reports, self.assign()), [])

    def test_a_second_report_for_a_shard_fails(self):
        from tools import ci_shards

        with tempfile.TemporaryDirectory(prefix="umwayi-reports-") as tmp:
            folder = Path(tmp)
            self.write(folder, "report-3.10-1.json")
            self.write(folder, "report-3.10-1-rerun.json")
            _reports, problems = ci_shards.load_reports(folder)
            self.assertEqual(len(problems), 1)
            self.assertIn("a second report for python 3.10 shard 1", problems[0])

    def test_a_missing_shard_report_fails(self):
        from tools import ci_shards

        problems = ci_shards.verify_all(self.plan(), self.results(), {}, self.assign())
        self.assertEqual(len(problems), 1)
        self.assertIn("no report", problems[0])


class Q0628FakeClockTests(unittest.TestCase):
    """Fix 4 point 6 (Q-0628): the two tests that counted events against a clock run on a fake clock now, so
    timing cannot fail them. These pin the new waits: the death wait of `test_resume_lost` stands the fake
    clock still while the real helper starts, and the restart cap test waits out the reader threads with the
    fake clock kept exact."""

    def test_the_death_wait_stands_the_fake_clock_still(self):
        from tests.goal import test_resume_lost as rl

        advanced = []

        class Fake:
            def sleep(self, seconds):
                advanced.append(seconds)

        wait = rl.ResumeCase.die_when(Fake(), lambda: False)
        wait(1.0)
        wait(2.0)
        self.assertEqual(advanced, [0, 0])

    def test_the_death_wait_raises_before_sleeping(self):
        from tests.goal import test_resume_lost as rl

        advanced = []

        class Fake:
            def sleep(self, seconds):
                advanced.append(seconds)

        wait = rl.ResumeCase.die_when(Fake(), lambda: True)
        with self.assertRaises(rl.Died):
            wait(1.0)
        self.assertEqual(advanced, [])

    def test_the_drain_counts_three_lines_per_restart(self):
        from tests import test_deploy_driver as dd

        case = dd.SliceTests("test_the_restart_cap_is_a_rate_over_an_hour_and_not_a_count_for_the_slice")
        case.out, case.spawned, case.clock, case.on_tick = [], [], 0.0, None
        self.assertEqual(case.logged_lines(["restart", "restart", "exit 0"]), 0)
        case.spawned.append("a")
        self.assertEqual(case.logged_lines(["restart", "restart", "exit 0"]), 3)
        case.spawned.append("b")
        self.assertEqual(case.logged_lines(["restart", "restart", "exit 0"]), 6)

    def test_the_drain_keeps_the_fake_clock_exact(self):
        from tests import test_deploy_driver as dd

        case = dd.SliceTests("test_the_restart_cap_is_a_rate_over_an_hour_and_not_a_count_for_the_slice")
        case.out, case.spawned, case.clock, case.on_tick = [], [], 0.0, None
        case.sleep = case.draining_sleep(["restart", "exit 0"])
        case.spawned.append("a")
        case.out += ["[toy] fake loop: restart", "[toy] Loop: main was fast-forwarded", "[toy] Start it with: umwayi"]
        case.sleep(1)
        self.assertEqual(case.clock, 1.0)


if __name__ == "__main__":
    unittest.main()
