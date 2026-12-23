"""G-0516 (Q-1230): an open `Start agent NAME (run)?` decision row is closed when the owner's rules now say Yes to agent_run of that agent.
The rule text is a copy of `goal-agents-run` from the owner's rules.yaml (copied here, never edited there). Fake root, fake queue file."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep
from umwayi import agents, queuedecide, taskqueue

NAMES = ["u-guide", "u-codex", "u-codex-build", "u-vibe", "u-vibe-build", "u-agy", "u-agy-build"]
RULE = """rules:
  - id: goal-agents-run
    title: The named goal agents may start
    text: The agents named for this goal root may start.
    cause: A goal root runs its own three agents.
    verdict: yes
    matchers:
      type: [agent_run]
      agent: [%s]
""" % ", ".join(NAMES)
WHEN = "2026-12-23"


class StaleStartRows(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "rules.yaml").write_text(RULE, encoding="utf-8")
        self.out = []

    def add(self, title, kind="decision"):
        return taskqueue.add(self.root, kind, title, agents.ASK_RECOMMENDATION, WHEN).id

    def status(self, rid):
        return next(r for r in taskqueue.list_rows(self.root) if r.id == rid).status

    def test_the_rule_answers_yes_for_every_name(self):
        ids = {n: self.add(f"Start agent {n} (run)?") for n in NAMES}
        closed = queuedecide.close_allowed_starts(self.root, WHEN, self.out.append)
        self.assertEqual(sorted(closed), sorted(ids.values()))
        for n, rid in ids.items():
            self.assertEqual(self.status(rid), "closed")
            self.assertIn(f"Queue decision {rid}: closed, a rule now allows agent_run of {n}", self.out)

    def test_a_name_the_rule_does_not_list_stays_open(self):
        rid = self.add("Start agent u-other (run)?")
        self.assertEqual(queuedecide.close_allowed_starts(self.root, WHEN, self.out.append), [])
        self.assertEqual((self.status(rid), self.out), ("open", []))

    def test_other_rows_are_not_touched(self):
        guard = self.add("Q-M0034 guard file changed: umwayi/rules.py?")
        login = self.add("Log in agent u-codex?")
        task = self.add("Start agent u-codex (run)?", kind="task")
        queuedecide.close_allowed_starts(self.root, WHEN, self.out.append)
        self.assertEqual([self.status(r) for r in (guard, login, task)], ["open"] * 3)

    def test_an_ask_rule_or_no_rules_file_closes_nothing(self):
        rid = self.add("Start agent u-codex (run)?")
        (self.root / "rules.yaml").write_text(RULE.replace("verdict: yes", "verdict: ask"), encoding="utf-8")
        self.assertEqual(queuedecide.close_allowed_starts(self.root, WHEN, self.out.append), [])
        (self.root / "rules.yaml").unlink()
        self.assertEqual(queuedecide.close_allowed_starts(self.root, WHEN, self.out.append), [])
        self.assertEqual(self.status(rid), "open")

    def test_the_slice_step_closes_before_any_vote(self):
        rid = self.add("Start agent u-codex (run)?")
        asked = []
        with mock.patch.object(panelstep.shadow, "judges_for", side_effect=lambda *a, **k: asked.append(1)):
            panelstep.queue_decisions(self.root, "b", ["a"], auto=True, allowed=lambda r: True, when=WHEN, out=self.out.append)
        self.assertEqual((self.status(rid), asked), ("closed", []))


if __name__ == "__main__":
    unittest.main()
