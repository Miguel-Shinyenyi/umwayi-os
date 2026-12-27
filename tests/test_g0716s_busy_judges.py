"""G-0716s (e2e 42): a judge whose end record met the logbook lock, and a judge refused by the gate. Fixtures only: no Modal run, no network, no helper CLI.

E42-61: the lock was busy for the first try only: the judge is asked once more after one wait (`umwayi/logwrite.py`) and its verdict is kept. Still busy
after that: the judge is told as `busy`, nobody is benched, and it is not seated again on the same subject (a busy judge is replaced like a silent one).
E42-60: a run that agent run refused for the gate, the kill switch or the run lock is not labelled `sign_in`."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelog, judgeslice, shadow
from tests.test_g0415_judge_why import line, GOOD, N
from umwayi import agentresults, logwrite, verdictwhy

BUSY = ("Agent u-codex exited with code 0, but the end could not be logged (exit 2).\nThe logbook could not be written (logbook: another umwayi "
        "command (PID 3194, step check_writable, command goal) holds the logbook lock (.umwayi/logbook.lock) and is writing the logbook.")
GATE = "Agent u-opencode cannot be gated. Nothing was started. (exit 2)\nBudget: run x settled, declared 10 UU."


def prompt():
    return f"You are a judge. Subject: queue decision Q-0999.\nNonce: {N}"


class Run:
    """A judge run that ends as `shadow._agent_run` notes it: the texts and the notes come from lists."""
    def __init__(self, steps):
        self.steps, self.prompts = list(steps), []

    def __call__(self, root, agent, p, *a, **kw):
        self.prompts.append(p)
        text, note = self.steps.pop(0)
        shadow._note("ran", 2 if note else 0, False, klass="refused" if note else None, refusal=verdictwhy.refusal(note) if note else None)
        return text


class Case(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.root, self.lines, self.slept = self._d.name, [], []
        judgeslice.begin(self.root, "s1")
        p = mock.patch.object(logwrite, "_sleep", self.slept.append)
        p.start()
        self.addCleanup(p.stop)

    def log(self, run):
        ticks = iter(range(100, 900))
        return judgelog.JudgeLog(self.lines.append, inner=run, clock=lambda: float(next(ticks)))

    def results(self):
        return (Path(self.root) / agentresults.FILE).read_text()


class BusyRecord(Case):
    def test_the_end_record_met_the_lock_once_and_the_verdict_is_kept(self):
        run = Run([("", BUSY), (line(GOOD), None)])
        jl = self.log(run)
        jl.run(self.root, "u-codex", prompt())
        self.assertEqual(len(run.prompts), 2, "asked once more")
        self.assertEqual(self.slept, [logwrite.RETRY_WAIT_S])
        self.assertIsNotNone(jl.last.get("u-codex"), "the verdict of the second try is kept")
        self.assertNotIn("u-codex", jl.busy)
        self.assertNotIn("busy", self.results())
        self.assertEqual(judgeslice.silent_on(self.root, "queue decision Q-0999"), set())

    def test_still_busy_is_told_as_busy_benches_nobody_and_is_replaced_on_this_subject(self):
        run = Run([("", BUSY), ("", BUSY)])
        jl = self.log(run)
        jl.run(self.root, "u-codex", prompt())
        self.assertEqual(len(run.prompts), 2, "one more ask and no third")
        self.assertIn("busy", self.results())
        self.assertIn("u-codex", jl.busy)
        self.assertIsNone(jl.last.get("u-codex"))
        self.assertFalse(jl.bad.get("u-codex"))
        self.assertEqual(judgeslice.out_slice(self.root), set(), "nobody is benched")
        self.assertIn("u-codex", judgeslice.silent_on(self.root, "queue decision Q-0999"), "not seated again on the same subject")
        self.assertTrue(any("is asked once more" in x for x in self.lines), self.lines)


class GateRefusal(Case):
    def test_a_gate_refusal_is_not_a_sign_in(self):
        self.log(Run([("", GATE)] * 3)).run(self.root, "u-opencode", prompt())
        self.assertNotIn("sign_in", self.results())
        self.assertIn("refused", self.results())
        self.assertTrue(any("silent ask, cause refused" in x for x in self.lines), self.lines)


if __name__ == "__main__":
    unittest.main()
