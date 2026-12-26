"""G-0697b: races of the parallel votes (builder UU) and two silent lines. Fakes only: no network, no helper."""
from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrockproxy as bp, driver, judgecache, shadow, votepool
from umwayi import goalfix, goalloop as lp, research, panel


class OutcomeIsPerThread(unittest.TestCase):
    def test_a_judge_reads_the_outcome_of_its_own_run(self):
        seen, a_wrote, b_wrote = {}, threading.Event(), threading.Event()

        def judge_a():
            shadow.forget_outcome()
            shadow._note("ran", 0, limit=False)
            a_wrote.set()
            b_wrote.wait(5)  # the other judge writes its outcome now
            seen["a"] = shadow.last_outcome()

        def judge_b():
            a_wrote.wait(5)
            shadow.forget_outcome()
            shadow._note("failed", 7, limit=True, klass="usage_limit")
            b_wrote.set()

        ts = [threading.Thread(target=judge_a), threading.Thread(target=judge_b)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(10)
        self.assertEqual(seen["a"].get("why"), "ran")
        self.assertFalse(seen["a"].get("limit"))
        self.assertNotEqual(seen["a"].get("klass"), "usage_limit")


class ResearchLocks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_two_parallel_appends_get_two_ids(self):
        real = research.validate

        def slow(item):
            time.sleep(0.05)  # both writers have chosen their id before either writes
            return real(item)

        got, errs = [], []

        def one(n):
            try:
                got.append(research.append(self.root, f"topic {n}", "https://example.org/q", "text of the item", "me", "2026-12-26"))
            except Exception as e:  # noqa: BLE001
                errs.append(e)

        with mock.patch.object(research, "validate", slow):
            ts = [threading.Thread(target=one, args=(n,)) for n in range(6)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(20)
        self.assertEqual(errs, [])
        self.assertEqual(len({i["id"] for i in got}), 6, [i["id"] for i in got])
        self.assertEqual(len(research.load(self.root)), 6)

    def test_parallel_note_topic_counts_every_topic(self):
        real = research._caps

        def slow(root, today):
            out = real(root, today)
            time.sleep(0.05)
            return out

        with mock.patch.object(research, "_caps", slow):
            ts = [threading.Thread(target=research.note_topic, args=(self.root, w, "2026-12-26")) for w in ("tomato harvest", "quantum chemistry", "medieval pottery", "glacier surveying")]
            for t in ts:
                t.start()
            for t in ts:
                t.join(20)
        self.assertEqual(len(real(self.root, "2026-12-26")), 4)


class CacheCountIsLocked(unittest.TestCase):
    def test_a_peek_does_not_undo_a_reuse_counted_by_another_thread(self):
        entered, release = threading.Event(), threading.Event()
        real_get = judgecache.get
        base = judgecache.reused()

        def slow_get(root, k):
            entered.set()
            release.wait(5)
            return None

        stored = {"verdicts": {"k": [panel.ACCEPT, [], "ok"]}}
        with mock.patch.object(judgecache, "_read", return_value=stored):
            with mock.patch.object(judgecache, "get", slow_get):
                a = threading.Thread(target=judgecache.peek, args=("r", "x"))
                a.start()
                entered.wait(5)
            b = threading.Thread(target=real_get, args=("r", "k"))  # a real reuse, counted while the peek waits
            b.start()
            time.sleep(0.2)
            release.set()
            a.join(10)
            b.join(10)
        self.assertEqual(judgecache.reused() - base, 1)


class VotePool(unittest.TestCase):
    def test_a_fault_is_collected_and_the_other_results_stay(self):
        def bad(out):
            out("bad line")
            raise ValueError("x")

        faults = []
        res = votepool.run([lambda o: "a", bad, lambda o: "c"], 3, lambda line="": None, faults=faults)
        self.assertEqual((res[0], res[2]), ("a", "c"))
        self.assertIs(res[1], votepool.FAULT)
        self.assertEqual([type(e).__name__ for e in faults], ["ValueError"])

    def test_without_a_fault_list_the_fault_is_still_raised(self):
        with self.assertRaises(ValueError):
            votepool.run([lambda o: "a", lambda o: (_ for _ in ()).throw(ValueError("x"))], 2, lambda line="": None)

    def test_the_first_running_job_prints_at_once_and_later_jobs_in_ask_order(self):
        lines, gate, first_out = [], threading.Event(), threading.Event()

        def job0(o):
            o("j0 first")
            first_out.set()
            gate.wait(5)
            o("j0 last")

        def job1(o):
            first_out.wait(5)
            o("j1 only")
            return 1

        def watcher():
            first_out.wait(5)
            time.sleep(0.3)
            lines.append("-- checked while job 0 still runs --")
            gate.set()

        w = threading.Thread(target=watcher)
        w.start()
        votepool.run([job0, job1], 2, lambda line="": lines.append(line))
        w.join(5)
        self.assertEqual(lines, ["j0 first", "-- checked while job 0 still runs --", "j0 last", "j1 only"])

    def test_the_driver_keeps_its_counts_when_a_vote_faults(self):
        src = Path(driver.__file__).read_text()
        self.assertEqual(src.count("faults=vfaults"), 2)  # the answer batch and the plan batch
        self.assertEqual(src.count("if what is votepool.FAULT:"), 2)
        self.assertIn("Panel: a vote of one", driver.LINE_VOTE_FAULT)


class RetrySkipsAreSaid(unittest.TestCase):
    def run_it(self, tries, held):
        ctx = mock.Mock(root="r")
        notes = []
        st = mock.Mock(held=held, busy={}, passes=1, idle=False)
        st.note_once = lambda c, key, line: notes.append(line)
        task = {"id": "T-01", "state": "failed"}
        with mock.patch.object(lp, "_tasks_of_open_goal", return_value=[task]), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                mock.patch.object(lp.gl, "_events", return_value=([], None)), mock.patch.object(goalfix, "failed_tries", return_value=tries), \
                mock.patch.object(lp.gl, "fix_run") as fix:
            lp._retry_failed(ctx, "G-0001", st)
        fix.assert_not_called()
        return notes

    def test_a_task_at_the_fix_cap_is_named(self):
        notes = self.run_it(goalfix.MAX_TRIES, set())
        self.assertEqual(len(notes), 1)
        self.assertIn("G-0001 task T-01", notes[0])
        self.assertIn("fix tries are used", notes[0])

    def test_a_task_already_asked_is_named(self):
        notes = self.run_it(1, {("retry", "G-0001", "T-01", 1)})
        self.assertEqual(len(notes), 1)
        self.assertIn("already asked", notes[0])


class ProxyLineIsPerModel(unittest.TestCase):
    def test_each_model_has_its_own_count_and_no_model_is_dropped(self):
        logs, t = [], [1766620800.0]
        p = bp.Proxy("AKIAZZZZZZZZZZZZZZZZ", "Z" * 40, "Q9" * 10, models=("m",), clock=lambda: t[0], log=logs.append, fold_s=300)
        names = ["a.model", "b.model", "c.model", "d.model", "e.model", "f.model", "g.model"]
        for n, name in enumerate(names):
            for _ in range(n + 1):
                p.call_done("x", name, "converse", 200)
        p.flush_summary()
        self.assertEqual(len(logs), 1)
        self.assertIn("a.model 1, b.model 2, c.model 3, d.model 4, e.model 5", logs[0])
        self.assertIn("and 2 more model(s) with 13 call(s)", logs[0])


if __name__ == "__main__":
    unittest.main()
