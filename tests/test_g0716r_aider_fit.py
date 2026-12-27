"""G-0716r (Q-1641, e2e42: bodies of 788084 bytes (limit 784000) and 1054297 (limit 1048576) were refused, the run ended on a refused shell call and the
`Aider fit after the 413` line never printed): every run that printed a 413 line teaches the cap and says the fit line, whatever ended it."""
import unittest
from types import SimpleNamespace as NS

from tests.test_g0715k_seed_cost import RunFake
from umwayi import aiderbedrock, goalrun

MODEL = "minimax.minimax-m2.5"
LINE = "Bedrock proxy refused body: status 413, 788084 bytes, limit 784000 bytes, model " + MODEL


class FitAfter413(RunFake):
    def stopped(self, lines):
        fake, _res = self.fake_run(lines)
        res = NS(code=0, why=None, guard=None, broker_lost=False, unchecked=False, over=False, reader=NS(out=[], tail=lines, err_tail=[]))
        goalrun._Run.after_stop(fake, "builder", res)
        return fake

    def test_q1641_a_413_in_a_run_that_ends_on_another_cause_still_fits(self):
        fake = self.stopped([LINE, "Tool call refused: tool_shell (cd)"])
        fit = [x for x in fake.said if isinstance(x, str) and "Aider fit after the 413" in x]
        self.assertEqual(len(fit), 1, fake.said)
        self.assertIn("body 788084 bytes, limit 784000 bytes, over by 4084 bytes", fit[0])
        self.assertEqual(aiderbedrock.cap_of(self.root, MODEL), 784000 - 4084 - aiderbedrock.LEARN_MARGIN)

    def test_q1641_the_next_prompt_is_fitted_under_the_learned_cap(self):
        self.stopped([LINE])
        cap = aiderbedrock.cap_of(self.root, MODEL)
        self.assertLess(cap, 784000)
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            for i in range(4):
                with open(os.path.join(d, f"big_{i}.txt"), "w") as f:
                    f.write("x" * 200000)
            prompt = "Change " + " ".join(f"big_{i}.txt" for i in range(4))
            text, kept, left, _base = aiderbedrock.fit_prompt(prompt, d, MODEL, cap)
        self.assertEqual(len(kept), 3)
        self.assertLessEqual(sum(200000 for _ in kept) + len(prompt), cap - aiderbedrock.BODY_SLACK)
        self.assertEqual(len(left), 1)

    def test_q1641_the_same_413_is_said_once(self):
        fake = self.stopped([LINE])
        res = NS(code=0, why=None, guard=None, broker_lost=False, unchecked=False, over=False, reader=NS(out=[], tail=[LINE], err_tail=[]))
        goalrun._Run.after_stop(fake, "builder", res)
        self.assertEqual(len([x for x in fake.said if isinstance(x, str) and "Aider fit after the 413" in x]), 1)


if __name__ == "__main__":
    unittest.main()
