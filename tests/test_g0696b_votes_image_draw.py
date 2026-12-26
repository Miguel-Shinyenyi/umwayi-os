"""G-0696b (e2e35 S3-19, S3-21, S3-15, S1-02, S3-14): votes of one pass run side by side, the image keeps its stable layers first, a
switched off CLI is not checked, leaves that name one file are drawn one after the other, and a wait that the loop retries is not
filed under the owner. Fakes only: judges that sleep, a fake clock, a temporary root. No helper, no Modal, no network."""
import dataclasses
import pathlib
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from deploy import container, judgecache, panelstep, rootstate, votepool
from tests.test_deploy_driver import Case, PROJECT
from umwayi import goaldraw, goalorder, goalstate as gs, goaltree, panel, treedraw
from tests.test_muse_try_07_draw import make_tree, vetted

REPO = pathlib.Path(__file__).resolve().parent.parent
SLEEP_S = 0.3


class ParallelVoteTests(Case):
    def setUp(self):
        super().setUp()
        self.d = None

    def make(self, workers):
        self.d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_approves=True), slice_s=2000,
                             environ={votepool.ENV: str(workers), "UMWAYI_NOTIFY_TOPIC": "x"})
        self.home.mkdir(parents=True, exist_ok=True)
        tasks = {(f"G-000{n}", "T-01"): "needs owner" for n in range(1, 5)}
        state = rootstate.RootState(False, 0, (), tasks, (), {})
        for p in (mock.patch.object(rootstate, "read", return_value=state),
                  mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}),
                  mock.patch.object(gs, "builder_of", return_value="b"),
                  mock.patch.object(gs, "read_task", lambda root, goal, task: {"reason": "ask"}),
                  mock.patch.object(self.d, "seated", return_value=True),
                  mock.patch.object(self.d, "_vote_skipped", return_value=None),
                  mock.patch.object(self.d, "clear_task", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)
        self.clock = 1000.0
        self.d._reserve_start, self.d._reserve_s, self.d._slice_deadline = 1000.0, 600, 1600.0

    def run_answers(self):
        calls = []

        def answer(root, goal, task, builder, names, **kw):
            kw["out"](f"start {goal}")
            time.sleep(SLEEP_S)  # a fake judge that takes time
            kw["out"](f"end {goal}")
            calls.append(goal)
            return "owner"
        with mock.patch.object(panelstep, "answer", answer):
            began = time.monotonic()
            self.d.vote_waiting(phase="answers")
            return time.monotonic() - began, calls

    def test_asks_of_one_pass_are_voted_side_by_side(self):
        self.make(2)
        took, calls = self.run_answers()
        self.assertEqual(len(calls), 4)
        self.assertLess(took, 4 * SLEEP_S * 0.8, "two at a time: about two sleeps, not four")

    def test_one_worker_votes_one_after_the_other_as_before(self):
        self.make(1)
        took, calls = self.run_answers()
        self.assertEqual(len(calls), 4)
        self.assertGreaterEqual(took, 4 * SLEEP_S * 0.95)

    def test_the_lines_of_one_ask_are_not_mixed_with_another(self):
        self.make(2)
        self.run_answers()
        mine = [l for l in self.out if l.startswith(("start ", "end "))]
        self.assertEqual(len(mine), 8)
        for i in range(0, 8, 2):
            self.assertEqual(mine[i].split()[1], mine[i + 1].split()[1], mine)
            self.assertTrue(mine[i].startswith("start ") and mine[i + 1].startswith("end "))

    def test_the_worker_word_is_bounded_and_never_raises(self):
        self.assertEqual(votepool.workers({}), votepool.DEFAULT)
        self.assertEqual(votepool.workers({votepool.ENV: "99"}), votepool.MAX_WORKERS)
        self.assertEqual(votepool.workers({votepool.ENV: "0"}), 1)
        self.assertEqual(votepool.workers({votepool.ENV: "two"}), votepool.DEFAULT)

    def test_a_job_that_has_not_started_when_the_time_is_used_up_is_skipped(self):
        open_ = [True]

        def job(out):
            open_[0] = False
            return "ran"
        got = votepool.run([job, job, job], 1, print, ok=lambda: open_[0])
        self.assertEqual(got[0], "ran")
        self.assertIs(got[1], votepool.SKIPPED)

    def test_a_fault_of_one_job_is_raised_after_the_others_ended(self):
        ended = []

        def bad(out):
            raise ValueError("x")

        def good(out):
            time.sleep(0.1)
            ended.append(1)
        with self.assertRaises(ValueError):
            votepool.run([bad, good], 2, print)
        self.assertEqual(ended, [1])


class JudgeCacheThreadTests(unittest.TestCase):
    def test_verdicts_stored_at_the_same_time_are_all_kept(self):
        with tempfile.TemporaryDirectory() as d:
            keys = [f"k{n}" for n in range(24)]
            v = panel.Verdict(panel.ACCEPT, ("ok",), "fine")
            threads = [threading.Thread(target=judgecache.put, args=(d, k, v)) for k in keys]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual([k for k in keys if judgecache.peek(d, k) is None], [])


class ImageOrderTests(unittest.TestCase):
    def test_stable_layers_come_before_the_layers_that_change_with_a_version_or_a_file(self):
        """S3-21: a changed layer rebuilds every layer after it; Hermes (224 s) must not sit behind an npm bump or the Aider file."""
        text = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
        at = lambda s: text.index(s)  # noqa: E731
        hermes = at("imagecmds.HERMES_COMMANDS")
        self.assertLess(at("imagecmds.NODE_COMMANDS"), hermes)
        self.assertLess(hermes, at("for _package, _version in EXTRA_HELPERS"))
        self.assertLess(hermes, at("for _package, _version in EXTRA_PIP"))
        self.assertLess(hermes, at("npm install --global {HELPER_PACKAGE}"))
        self.assertLess(at("imagecmds.AWSCLI_COMMANDS"), at("for _package, _version in EXTRA_HELPERS"))
        self.assertLess(at("for _package, _version in SEARCH_PIP"), at("add_local_file"))
        self.assertLess(at("add_local_file"), at("for _command in imagecmds.AIDER_COMMANDS"))


class MuseOffTests(unittest.TestCase):
    def test_a_switched_off_cli_is_not_checked_and_the_line_says_it_is_no_fault(self):
        """S3-15: Muse is off (UMWAYI_CLI_MUSE=0); the log said `usage check failed on 3 tries ... state not_known` three times."""
        def run(*a, **k):
            raise AssertionError("a switched off CLI is not run")
        project = types.SimpleNamespace(id="self", home="/nonexistent")
        report = container.signin_report(project, {"UMWAYI_CLI_MUSE": "0"}, which=lambda n: "/bin/x" if n == "muse" else None, run=run)
        text = " ".join(report["lines"])
        self.assertIn("helper muse: switched off by the owner (UMWAYI_CLI_MUSE=0)", text)
        self.assertIn("not a fault", text)
        self.assertNotIn("usage check", text)


class SharedFileDrawTests(unittest.TestCase):
    def draw(self, record, **kw):
        return goaldraw.draw(record, "shop", goalorder.plan_order(record), **kw)

    def test_a_leaf_that_names_a_file_of_another_leaf_waits_for_it(self):
        """S1-02: 1.1 and 1.2 both name src/cart.ts; 1.3 names another file."""
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        rows, held = self.draw(record, hold_shared=True)
        self.assertEqual([r["id"] for r in rows], ["1.1", "1.3"])
        self.assertEqual(held, {"1.2": goaldraw.HELD_SHARED})

    def test_open_work_on_the_file_holds_the_leaf_until_it_is_done(self):
        record = vetted(make_tree(), "1.2")
        record = goaltree.set_state(record, "1.1", "vetted")
        record = goaltree.set_state(record, "1.1", "queued")
        rows, held = self.draw(record, hold_shared=True)
        self.assertEqual(rows, [])  # the order of `goalorder` already leaves a leaf out that is blocked by a queued leaf of the same file
        for step in ("building", "done"):
            record = goaltree.set_state(record, "1.1", step)
        rows, held = self.draw(record, hold_shared=True)
        self.assertEqual([r["id"] for r in rows], ["1.2"])
        self.assertEqual(held, {})

    def test_two_folder_claims_never_hold_each_other(self):
        self.assertFalse(goaldraw.shares_files(["src/"], ["src/"]))
        self.assertTrue(goaldraw.shares_files(["src/cart.ts"], ["src/"]))
        self.assertTrue(goaldraw.shares_files(["a.py", "b.py"], ["b.py"]))
        self.assertFalse(goaldraw.shares_files(["a.py"], ["b.py"]))

    def test_the_old_default_still_draws_both(self):
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        rows, held = self.draw(record)
        self.assertEqual([r["id"] for r in rows], ["1.1", "1.3", "1.2"])
        self.assertEqual(held, {})

    def test_the_tree_draw_of_the_loop_asks_for_the_hold(self):
        seen = {}

        def fake(tree, module, order, **kw):
            seen.update(kw)
            return [], {}
        tree = make_tree()
        with mock.patch.object(treedraw.goaltree, "read", return_value=tree), \
                mock.patch.object(treedraw, "current_module", return_value="shop"), \
                mock.patch.object(treedraw, "plan", return_value=[]), \
                mock.patch.object(treedraw, "queued_nodes", return_value=set()), \
                mock.patch.object(treedraw.goaldraw, "draw", fake):
            treedraw.draw_rows("/nonexistent")
        self.assertTrue(seen.get("hold_shared"))


class RetryWhyTests(unittest.TestCase):
    def test_a_wait_the_loop_retries_is_split_from_the_waits_left_to_the_owner(self):
        """S3-14 (line 1667): `left to the owner, why: ... the loop queues it again once the root is current` while line 1026 said the panel handled it."""
        with mock.patch.object(gs, "read_task", lambda root, goal, task: {"reason": "stale"}):
            why = panelstep.owner_why_of("/x", "G-0001", "T-01")
        self.assertEqual(why, panelstep.WHY_STALE)
        again, owner = panelstep.split_whys([f"G-0001 T-01 {why}", "G-0002 T-01 a security control", f"G-0003 T-01 {panelstep.WHY_LOCK}"])
        self.assertEqual(len(again), 2)
        self.assertEqual(owner, ["G-0002 T-01 a security control"])


if __name__ == "__main__":
    unittest.main()
