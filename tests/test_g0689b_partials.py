"""G-0689b (owner order 2026-12-26: finish the partial items, build the not built ones): Q-1374 (a builder report with no research id fails
the try; the tester check verifies the cited ids), R1-24 (a rule answer cites stored research or says no research is needed), R2-10 (a
panel yes that can add no allowance is refused before any state changes), R1-01 (the first sign in report is printed once, driven through
`run_slice`), R1-21 (a task lock held by this loop's own lane is not a foreign run). Real functions, fake roots, fake clocks, fake pids."""
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import autocount, container, panelstep
from tests.goal import test_g0514_no_fix_start as nf, test_loop_one_waiting as tw
from umwayi import goal as gl, goalloop, goallog, goalpacket as gp, goalrun, goalstate as gs, pinning, research

ON = {"UMWAYI_RESEARCH": "1"}
TODAY = "2026-12-26"
TOPIC = "widget runner for goals"


class Stop(Exception):
    """What the fake `finish` raises, as the real one raises _Done."""


def fake_run(root, refused=0, today=TODAY):
    said, events = [], []

    def finish(cause, **kw):
        said.append(("finish", cause, kw))
        raise Stop(cause)

    class Fake:
        goal, task = "G-0001", "T-01"
        env = mock.Mock(when=lambda: today + "T00:00:00")
        research_topic = lambda self: TOPIC  # noqa: E731
        task_pins = lambda self: []  # noqa: E731
        say = lambda self, t: said.append(t)  # noqa: E731
        keep_why = lambda self, lines: said.extend(lines)  # noqa: E731
        story_refusals = lambda self, kind=None: refused  # noqa: E731
        record_event = lambda self, kind, data: events.append((kind, data))  # noqa: E731
        check_cited = goalrun._Run.check_cited
    Fake.root = str(root)
    Fake.finish = lambda self, cause, **kw: finish(cause, **kw)  # noqa: E731
    return Fake(), said, events


def report(fake, tail):
    with mock.patch.dict(os.environ, ON):
        goalrun._Run.check_builder_report(fake, mock.Mock(reader=mock.Mock(tail=tail)))


class BuilderSources(unittest.TestCase):
    """Q-1374 FULL."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def store(self, date=TODAY):
        return research.append(self.root, TOPIC, "https://docs.example.org/widget", "a widget runner copies queues", "x", date)

    def test_a_report_with_no_id_when_research_was_in_the_prompt_fails_the_try(self):
        self.store()
        fake, said, events = fake_run(self.root)
        with self.assertRaises(Stop) as e:
            report(fake, ["Research: none"])
        self.assertEqual(str(e.exception), "no_research_source")
        self.assertEqual(events, [(goallog.SOURCE_REFUSED_KIND, {"n": 1})])
        self.assertTrue(any(pinning.LINE_SOURCE_TRY in x for x in said if isinstance(x, str)), said)
        self.assertEqual(gp.CAUSES["no_research_source"], ("failed", "outcome"))  # a counted failed try, as any failed build

    def test_the_refusal_is_bounded_and_the_third_report_is_a_note(self):
        self.store()
        fake, said, events = fake_run(self.root, refused=goalrun.SOURCE_REFUSALS_MAX)
        report(fake, ["Research: none"])  # no raise
        self.assertEqual(events, [(goallog.SOURCE_NOTE_KIND, {"by": "umwayi"})])  # G-0691b: the note is recorded so the pull request and the slice end line name it
        self.assertTrue(any(pinning.LINE_NO_SOURCE in x for x in said), said)
        self.assertFalse([s for s in said if isinstance(s, tuple)])

    def test_a_report_that_cites_an_id_passes(self):
        item = self.store()
        fake, said, _events = fake_run(self.root)
        report(fake, ["Sources: " + item["id"]])
        self.assertEqual(said, [])

    def test_no_stored_research_fails_nothing_and_prints_the_fixed_line(self):
        fake, said, events = fake_run(self.root)
        report(fake, ["done"])
        self.assertEqual(events, [])
        self.assertTrue(any(pinning.LINE_NO_RESEARCH_PINS in x for x in said), said)

    def test_an_item_older_than_30_days_is_not_research_of_the_prompt(self):
        self.store(date="2026-10-01")  # 86 days old: the prompt block leaves it out, so the report is not refused for it
        fake, said, events = fake_run(self.root)
        report(fake, ["done"])
        self.assertEqual(events, [])
        self.assertTrue(any(pinning.LINE_NO_RESEARCH_PINS in x for x in said), said)

    def test_the_tester_check_fails_when_a_cited_id_is_not_in_the_store(self):
        item = self.store()
        fake, said, _events = fake_run(self.root)
        fake.__dict__["_cited"] = (item["id"], "R-0099")
        with mock.patch.dict(os.environ, ON), self.assertRaises(Stop) as e:
            fake.check_cited()
        self.assertEqual(str(e.exception), "check_failed")
        self.assertIn("R-0099", fake.fail_note)
        self.assertNotIn(item["id"], fake.fail_note)

    def test_the_tester_check_passes_when_every_cited_id_exists_or_none_was_cited(self):
        item = self.store()
        fake, said, _events = fake_run(self.root)
        with mock.patch.dict(os.environ, ON):
            fake.check_cited()
            fake.__dict__["_cited"] = (item["id"],)
            fake.check_cited()
        self.assertEqual(said, [])

    def test_missing_ids_never_raises_on_a_bad_root(self):
        self.assertEqual(research.missing_ids("/no/such/root", ["R-0001"]), ["R-0001"])


class RuleAnswerCites(unittest.TestCase):
    """R1-24."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def goal(self):
        return mock.patch.object(gs, "read_goal", return_value={"text": TOPIC})

    def test_a_count_for_a_goal_with_stored_research_names_its_ids(self):
        a = research.append(self.root, TOPIC, "https://docs.example.org/a", "a widget runner copies queues", "x", TODAY)
        with self.goal():
            said = []
            autocount.count_one(self.root, TODAY, "answer", ref="goal G-0001 task T-01", out=said.append)
        self.assertEqual(said[0], autocount.LINE_COUNTED.format(kind="answer", ref="goal G-0001 task T-01") + f" Research: {a['id']}.")

    def test_a_count_with_no_research_says_plainly_that_none_is_needed_and_names_the_rule(self):
        said = []
        with self.goal():
            autocount.count_one(self.root, TODAY, "answer", ref="goal G-0001 task T-01", out=said.append)
            autocount.count_one(self.root, TODAY, "queue", ref="row Q-9", out=said.append)
        self.assertTrue(said[0].endswith(" Rule: no research needed (rule panel_answer)."), said)
        self.assertTrue(said[1].endswith(" Rule: no research needed (rule panel_queue)."), said)

    def test_an_item_older_than_30_days_is_not_cited(self):
        research.append(self.root, TOPIC, "https://docs.example.org/a", "a widget runner copies queues", "x", "2026-10-01")
        with self.goal():
            self.assertIn("no research needed", autocount.cite(self.root, "goal G-0001", "answer", TODAY))

    def test_the_panel_lines_carry_the_citation(self):
        a = research.append(self.root, TOPIC, "https://docs.example.org/a", "a widget runner copies queues", "x", TODAY)
        with self.goal(), mock.patch.object(autocount, "today", return_value=TODAY):
            line = panelstep.LINE_HANDED % ("G-0001", "T-01", "leftover", "Q-1", 1, 6) + panelstep._cited(self.root, "G-0001")
        self.assertTrue(line.endswith(f"not a panel vote Research: {a['id']}."), line)
        self.assertNotIn("cites no research", line)


class Ctx:
    def __init__(self):
        self.root, self.when, self.now, self.panel = "r", "2026-12-26", 1_800_000_000, "panel_answer"
        self.said = []
        self.say = lambda *a: self.said.extend(a)


class NoRoomYes(unittest.TestCase):
    """R2-10."""

    def check(self, reason="pr_closed", spent=True, stopped=None, cannot=None):
        t = {"state": "needs owner", "reason": reason}
        with mock.patch.object(gl.gr, "task_budget_spent", return_value=spent), mock.patch.object(gl, "_cannot_start_now", return_value=cannot), \
                mock.patch.object(gl.gs, "read_task", return_value=t), mock.patch.object(gl.gs, "read_goal", return_value={"stopped": stopped}):
            gl._room_for_yes(Ctx(), "G-0001", "T-01")

    def test_a_yes_that_can_add_no_allowance_for_a_spent_task_is_refused(self):
        with self.assertRaises(gl.Refused) as e:
            self.check("pr_closed")
        self.assertIn(gl.LINE_NO_ROOM_REFUSED % ("G-0001", "T-01", "its pull request was closed"), str(e.exception))
        with self.assertRaises(gl.Refused):
            self.check("fix_cap", stopped="owner")

    def test_a_yes_that_adds_an_allowance_or_waits_for_a_start_is_not_refused(self):
        self.check("fix_cap")  # `_grant_allowance` adds one
        self.check("pr_closed", spent=False)  # something is left
        self.check("pr_closed", cannot="leftover")  # the allowance waits for a start that can happen

    def test_the_refusal_comes_before_any_state_changes(self):
        ctx = Ctx()
        t = {"state": "needs owner", "reason": "pr_closed", "packet": {"budget_uu": 120}, "spent_uu": 120}
        with mock.patch.multiple(gl, _need_goal=mock.DEFAULT, _need_task=mock.DEFAULT, _exists=mock.DEFAULT, _owner=mock.DEFAULT,
                                 _shadow_run=mock.Mock(return_value=True), _answer_locked=mock.DEFAULT, _cannot_start_now=mock.Mock(return_value=None)), \
                mock.patch.object(gl.gr, "task_budget_spent", return_value=True), mock.patch.object(gl.gs, "read_task", return_value=t), \
                mock.patch.object(gl.gs, "answer_approval") as approve, mock.patch.object(gl.gs, "repair") as repair:
            with self.assertRaises(gl.Refused):
                gl._answer(ctx, "G-0001", "T-01", "yes")
        approve.assert_not_called()
        repair.assert_not_called()

    def test_a_read_that_fails_lets_the_yes_through(self):
        with mock.patch.object(gl.gr, "task_budget_spent", side_effect=ValueError("x")):
            gl._room_for_yes(Ctx(), "G-0001", "T-01")


class FirstReportOnce(unittest.TestCase):
    """R1-01, driven through `run_slice`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home, self.mount, self.store = base / "home", base / "logins", base / "vol"
        self.home.mkdir()
        self.owner = "0123456789abcdef"
        for rel in (".codex/auth.json", ".config/muse/auth.json"):
            p = self.mount / self.owner / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"planted-fake-login-" + b"q" * 16)
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=self.owner)
        self.out, self.users = [], set()

    def run_it(self, run_fn):
        return container.run_slice(self.p, 300, self.store, run=run_fn, exists=lambda u: u in self.users, environ={}, out=self.out.append,
                                   which=lambda name: "/usr/bin/" + name, version_of=lambda path: "1.0.0", now=lambda: 1000,
                                   logins=str(self.mount), owner_of=lambda project: (7, 8), chown=lambda path, uid, gid: None)

    def fake(self, argv, **kw):
        if argv[0] == "useradd":
            self.users.add(argv[-1])
            os.makedirs(self.p.home, exist_ok=True)
        elif "deploy.driver" in argv:
            (self.home / "root").mkdir(exist_ok=True)
        return 0

    def test_no_report_line_is_printed_twice_in_one_slice(self):
        self.run_it(self.fake)
        sign_in = [x for x in self.out if "sign_in_unchecked" in x or "signed in" in x or "installed" in x]
        self.assertTrue(sign_in, self.out)
        for line in sign_in:
            self.assertEqual(self.out.count(line), 1, f"printed twice: {line}")

    def test_the_second_report_prints_only_what_the_first_did_not_say(self):
        first = {"lines": ["a", "b"], "signed": 1, "unchecked": 0, "states": {}, "deferred": False, "installed": True}
        again = {"lines": ["a", "b", "c"], "signed": 1, "unchecked": 0, "states": {}, "deferred": False, "installed": True}
        reports = iter([first, again])
        with mock.patch.object(container, "signin_report", side_effect=lambda *a, **k: next(reports)):
            self.run_it(self.fake)
        self.assertEqual([x for x in self.out if x in ("a", "b", "c")], ["a", "b", "c"])


class OwnLane(tw.WaitingCase):
    """R1-21: a lock held by the loop's own other lane is not a foreign run."""

    def setUp(self):
        super().setUp()
        self.now_s = [0.0]
        for p in (mock.patch.object(goalloop, "_mono", lambda: self.now_s[0]), mock.patch.dict(os.environ, {}, clear=False)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(goalloop._DRAIN.clear)
        self.addCleanup(lambda: goalloop._BEGUN.__setitem__(0, None))

    failed = nf.NoFixStartTests.failed
    retry = nf.NoFixStartTests.retry

    def lock_of(self, goal, pid):
        p = Path(self.root) / gs.task_lock_rel(goal, "T-01")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{pid}\n")

    def test_the_holder_named_in_the_lock_file_is_this_process_or_a_sibling_lane(self):
        goal = self.failed()
        self.lock_of(goal, os.getpid())
        self.assertTrue(gs.holder_is_own_lane(self.root, goal, "T-01"))  # the same process id
        self.assertTrue(gs.holder_is_own_lane(self.root, goal, "T-01", me=(999991, 777), parent_of=lambda pid: 777))  # a sibling lane: same parent
        self.assertFalse(gs.holder_is_own_lane(self.root, goal, "T-01", me=(999991, 777), parent_of=lambda pid: 1))  # a foreign run
        self.assertFalse(gs.holder_is_own_lane(self.root, goal, "T-01", me=(999991, 777), parent_of=lambda pid: None))  # unknown parent

    def test_a_dead_holder_and_a_missing_lock_are_not_a_lane(self):
        goal = self.failed()
        self.assertFalse(gs.holder_is_own_lane(self.root, goal, "T-01"))
        self.lock_of(goal, 2 ** 22 + 12345)  # no such process
        self.assertFalse(gs.holder_is_own_lane(self.root, goal, "T-01", me=(2 ** 22 + 12345, 1)))

    def test_the_loop_says_its_own_lane_works_on_the_task_and_starts_no_try(self):
        self.failed()
        fixed = []
        with mock.patch.object(goalloop.gs, "task_free", lambda *a: False), mock.patch.object(goalloop.gs, "holder_is_own_lane", lambda *a, **k: True):
            self.retry(fixed)
        self.assertEqual(fixed, [])
        self.assertEqual(len([x for x in self.out if "another lane of this loop works on it" in x]), 1, self.out)
        self.assertFalse([x for x in self.out if "another umwayi goal run" in x], self.out)

    def test_a_race_on_the_lock_after_the_start_line_is_the_same_wait(self):
        self.failed()

        def busy(*a, **k):
            raise gl.AskFirst("another umwayi goal run (process 1333) works on goal G-1 task T-01. Nothing was done. No fix try was started.")
        with mock.patch.object(goalloop.gl, "fix_run", busy), mock.patch.object(goalloop.gs, "holder_is_own_lane", lambda *a, **k: True):
            self.loop_all(passes=3)
        self.assertTrue([x for x in self.out if "another lane of this loop works on it" in x], self.out)
        self.assertFalse([x for x in self.out if "process 1333" in x], self.out)


if __name__ == "__main__":
    unittest.main()
