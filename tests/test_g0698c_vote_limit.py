"""G-0698c (guide row G-0399, ask 5): one judge hits a provider usage limit during a parallel vote pass (`deploy/votepool.py`, UMWAYI_VOTE_PARALLEL=2).

The shared agent is marked out for the day (`deploy/judgelimit.py`, written by `JudgeLog._mark_limit`), the outcome of its run is read by its own thread
only (`deploy/shadow._PerThread`), and the asks that come after the mark do not run it again: it sits out and the reserve takes its seat. Real
`JudgeLog` and `votepool.run`, real threads; the helper run is a fake. No network.
"""
import tempfile
import threading
import unittest
from unittest import mock

from deploy import judgelimit, judgelog, shadow, votepool
from umwayi import panel

NONCE = "0123456789abcdef"
PROMPT = f"You are a judge. You only read.\nEnd with exactly one line: {panel.TAG} {NONCE} {{...}}\nNonce: {NONCE}"
VERDICT = f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'  # G-0715j: a well formed line; the old `{"verdict": "accept"}` only passed because an accept was read from its words
SHARED = "droid-a"  # the agent that two asks of the pass both seat as a judge


class ParallelLimitTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.lock = threading.Lock()
        self.asked = []  # (ask number, agent) of every real helper run
        self.lines = []
        self.marked = threading.Event()  # set when the first ask has written the limit mark
        p = mock.patch.object(shadow, "platforms_of", lambda root, names: [None for _ in names])
        p.start()
        self.addCleanup(p.stop)

    def inner_of(self, n):
        def inner(root, agent, prompt, *a, **k):
            with self.lock:
                self.asked.append((n, agent))
            if agent == SHARED:
                shadow._note("ran", 2, limit=True, klass="usage_limit")  # the fixed facts of THIS thread's run
                return ""
            shadow._note("ran", 0, limit=False)
            return VERDICT
        return inner

    def ask(self, n, wait_for_mark):
        """One ask of the pass: the shared judge, then a healthy judge. `wait_for_mark`: start only after ask 1 wrote the mark."""
        def job(out):
            jl = judgelog.JudgeLog(self.lines.append, inner=self.inner_of(n))
            if wait_for_mark:
                self.assertTrue(self.marked.wait(10))
            first = jl.run(self.root, SHARED, PROMPT)
            if n == 1:
                self.marked.set()
            second = jl.run(self.root, f"ok-{n}", PROMPT)
            return n, first, second, jl
        return job

    def test_the_shared_agent_is_marked_out_and_the_later_asks_do_not_burn_it(self):
        jobs = [self.ask(1, False)] + [self.ask(n, True) for n in (2, 3, 4)]
        results = votepool.run(jobs, votepool.workers({votepool.ENV: "2"}), self.lines.append)
        self.assertEqual(votepool.workers({votepool.ENV: "2"}), 2)
        self.assertEqual(judgelimit.out_today(self.root), {SHARED}, "marked out for the day by the first ask")
        burned = [n for n, agent in self.asked if agent == SHARED]
        self.assertEqual(burned, [1], "the limit was met once; asks 2 to 4 did not run the shared agent")
        for n, first, second, jl in results:
            self.assertEqual(first, "")  # the shared judge gives no verdict in any ask: it is out, the reserve sits in
            self.assertIsNone(jl.last[SHARED])
            self.assertEqual(jl.last[f"ok-{n}"].verdict, "accept", "a healthy judge of the same pass is not marked by the other thread's limit")
        self.assertEqual(judgelimit.out_today(self.root), {SHARED})
        ran = [line for line in self.lines if "exit class usage_limit" in line]
        self.assertEqual(len(ran), 1, "one run ended at the limit: " + "\n".join(self.lines))
        kept_out = [line for line in self.lines if "is at its usage limit" in line]
        self.assertEqual(len(kept_out), 4, "the first ask says the limit, each later ask says the judge is out and starts nothing")

    def test_two_asks_that_run_the_shared_agent_at_once_burn_it_at_most_once_each(self):
        gate = threading.Barrier(2, timeout=10)

        def inner(root, agent, prompt, *a, **k):
            with self.lock:
                self.asked.append(agent)
            gate.wait()  # both asks are inside their run of the shared agent at the same time
            shadow._note("ran", 2, limit=True, klass="usage_limit")
            return ""

        def job(out):
            jl = judgelog.JudgeLog(self.lines.append, inner=inner)
            jl.run(self.root, SHARED, PROMPT)
            jl.run(self.root, SHARED, PROMPT)  # a second ask of the same vote: out for the vote, not asked again
            return jl

        votepool.run([job, job], 2, self.lines.append)
        self.assertEqual(self.asked, [SHARED, SHARED], "one run for each of the two asks that were already running; no run after the mark")
        self.assertEqual(judgelimit.out_today(self.root), {SHARED})


if __name__ == "__main__":
    unittest.main()
