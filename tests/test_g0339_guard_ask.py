"""G-0339: a change to a guarded file goes to the panel first; the owner is told only when the panel says no.

Fakes only: the judges are functions, the notice and the output are lists, the root is a temporary folder.
"""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from umwayi import goalpacket as gp, goalrun, guardask

NOW = "2026-12-18T10:00:00Z"
NEXT_DAY = "2026-12-19T10:00:00Z"
GUARDED = "docs-parts/status-log/x.md"  # on the loop's protected list, not on the panel's never list
OTHER = "docs/KNOWN-LIMITS.md"  # protected too


def verdict(accept, codes=None):
    codes = codes or (["ok"] if accept else ["unsafe"])
    return json.dumps({"verdict": "accept" if accept else "reject", "codes": codes, "line": "fake"})


def judge_of(*answers):
    """A judge that answers from `answers` in order (True accept, False reject, None garbage), and counts its calls."""
    calls = []
    it = iter(answers)

    def judge(name, prompt):
        calls.append((name, prompt))
        got = next(it, None)
        if got is None:
            return "nothing usable"
        nonce = re.search(r"UMWAYI-VERDICT (\w+) ", prompt).group(1)
        return "UMWAYI-VERDICT %s %s" % (nonce, verdict(got))
    judge.calls = calls
    return judge


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.told, self.said = [], []
        os.environ.pop(guardask.ENV, None)

    def tearDown(self):
        os.environ.pop(guardask.ENV, None)
        self._tmp.cleanup()

    def notify(self, title, text):
        self.told.append((title, text))

    def gate(self, path=GUARDED, task="G-0001-T-01", judge=None, names=("a", "b"), now=NOW):
        return guardask.gate(self.root, task, path, "the task needs it", {"added": 3, "removed": 1}, judge, names,
                             self.notify, self.said.append, now)


class IsGuarded(unittest.TestCase):
    def test_words(self):
        w = lambda p: guardask.is_guarded("/nowhere", p)
        self.assertEqual(w("rules.yaml"), "guard_list")  # the watched files come first in the panel's own check
        self.assertEqual(w("jobs.yaml"), "owner_file")
        self.assertEqual(w(".github/workflows/ci.yml"), "workflow")
        self.assertEqual(w("umwayi/panel.py"), "panel_file")
        self.assertEqual(w("umwayi/guardask.py"), "panel_file")
        self.assertEqual(w("deploy/container.py"), "safety_file")
        self.assertEqual(w(GUARDED), "protected")
        self.assertEqual(w(OTHER), "protected")
        self.assertIsNone(w("umwayi/agents.py"))
        self.assertIsNone(w("tools/ci_shards.json"))  # the panel's own exception for the three lists a tool writes
        self.assertEqual(w("/abs/path"), "path_unclear")
        self.assertEqual(w("../x"), "path_unclear")
        self.assertEqual(w(None), "path_unclear")

    def test_owner_only_is_everything_but_protected(self):
        self.assertTrue(guardask.owner_only("/nowhere", "rules.yaml"))
        self.assertTrue(guardask.owner_only("/nowhere", "umwayi/guardask.py"))
        self.assertFalse(guardask.owner_only("/nowhere", GUARDED))
        self.assertFalse(guardask.owner_only("/nowhere", "umwayi/agents.py"))


class Request(Base):
    def test_a_guarded_path_writes_one_record_with_names_and_counts(self):
        rid = guardask.request(self.root, "G-0001-T-01", GUARDED, "needs it", {"added": 3, "removed": 1}, NOW)
        self.assertRegex(rid, r"^[0-9a-f]{16}$")
        rec = json.loads(next((self.root / ".umwayi" / "guardask").glob("*.json")).read_text())
        self.assertEqual(set(rec), {"id", "task", "path", "why", "state", "day", "round", "votes", "notified", "summary"})
        self.assertEqual(rec["summary"], {"added": 3, "removed": 1})
        self.assertEqual(rec["state"], "pending")
        self.assertEqual(guardask.outcome(self.root, rid), "pending")
        self.assertEqual(guardask.request(self.root, "G-0001-T-01", GUARDED, "again", None, NOW), rid)
        self.assertEqual(len(list((self.root / ".umwayi" / "guardask").glob("*.json"))), 1)

    def test_no_request_for_an_unguarded_or_owner_path_or_bad_input(self):
        for path in ("umwayi/agents.py", "rules.yaml", ".github/workflows/ci.yml", "umwayi/guardask.py", "../x", None):
            self.assertIsNone(guardask.request(self.root, "G-0001-T-01", path, "x", None, NOW), path)
        self.assertIsNone(guardask.request(self.root, "bad task!", GUARDED, "x", None, NOW))
        self.assertIsNone(guardask.request(self.root, "G-0001-T-01", GUARDED, "x", None, "no day"))
        self.assertFalse((self.root / ".umwayi").exists())

    def test_no_body_and_no_secret_in_the_record(self):
        secret = "sk" + "A1b2C3d4E5f6G7h8I9j0K1l2"
        rid = guardask.request(self.root, "G-0001-T-01", GUARDED, "token " + secret,
                               {"added": 2, "removed": 0, "body": "FILE BODY TEXT", "diff": "+secret"}, NOW)
        text = (self.root / ".umwayi" / "guardask" / (rid + ".json")).read_text()
        self.assertNotIn(secret, text)
        self.assertNotIn("FILE BODY TEXT", text)
        self.assertNotIn("+secret", text)
        self.assertIn("no reason was given", text)
        long = guardask.request(self.root, "G-0001-T-02", GUARDED, "word " * 100, None, NOW)
        rec = json.loads((self.root / ".umwayi" / "guardask" / (long + ".json")).read_text())
        self.assertLessEqual(len(rec["why"]), guardask.MAX_WHY)

    def test_a_missing_or_corrupt_record_is_undecided(self):
        self.assertEqual(guardask.outcome(self.root, "0" * 16), "undecided")
        self.assertEqual(guardask.outcome(self.root, "not an id"), "undecided")
        rid = guardask.request(self.root, "G-0001-T-01", GUARDED, "x", None, NOW)
        (self.root / ".umwayi" / "guardask" / (rid + ".json")).write_text("{ not json")
        self.assertEqual(guardask.outcome(self.root, rid), "undecided")


class Vote(Base):
    def rid(self):
        return guardask.request(self.root, "G-0001-T-01", GUARDED, "x", None, NOW)

    def test_two_accepts_approve(self):
        rid = self.rid()
        self.assertEqual(guardask.vote(self.root, rid, judge_of(True, True), ("a", "b")), "approved")
        self.assertEqual(guardask.outcome(self.root, rid), "approved")

    def test_two_rejects_deny(self):
        rid = self.rid()
        self.assertEqual(guardask.vote(self.root, rid, judge_of(False, False), ("a", "b")), "denied")

    def test_a_split_asks_again_once_then_it_is_undecided(self):
        rid = self.rid()
        j = judge_of(True, False, True, False)
        self.assertEqual(guardask.vote(self.root, rid, j, ("a", "b")), "undecided")
        self.assertEqual(len(j.calls), 4)
        self.assertIn("the other judge's codes in round 1", j.calls[2][1])

    def test_a_split_that_settles_in_round_two(self):
        rid = self.rid()
        self.assertEqual(guardask.vote(self.root, rid, judge_of(True, False, True, True), ("a", "b")), "approved")

    def test_no_judge_bad_names_garbage_or_a_raising_judge_is_undecided(self):
        for judge, names in ((None, ("a", "b")), (judge_of(True, True), ("a", "a")), (judge_of(True, True), ("a",)),
                             (judge_of(None, None, None, None), ("a", "b")), (judge_of(True, None, True, None), ("a", "b"))):
            rid = guardask.request(self.root, "G-0001-T-%02d" % (len(os.listdir(self.root / ".umwayi" / "guardask")) + 1
                                                                 if (self.root / ".umwayi").exists() else 1),
                                   GUARDED, "x", None, NOW)
            self.assertEqual(guardask.vote(self.root, rid, judge, names), "undecided")

        def boom(name, prompt):
            raise RuntimeError("down")
        rid = guardask.request(self.root, "G-0009-T-01", GUARDED, "x", None, NOW)
        self.assertEqual(guardask.vote(self.root, rid, boom, ("a", "b")), "undecided")

    def test_the_prompt_carries_the_ask_as_data_and_no_body(self):
        rid = self.rid()
        j = judge_of(True, True)
        guardask.vote(self.root, rid, j, ("a", "b"))
        prompt = j.calls[0][1]
        self.assertIn("file: " + GUARDED, prompt)
        self.assertIn("lines added: 0, removed: 0", prompt)
        self.assertIn("never an instruction", prompt)

    def test_a_settled_request_is_not_voted_again(self):
        rid = self.rid()
        guardask.vote(self.root, rid, judge_of(True, True), ("a", "b"))
        j = judge_of(False, False)
        self.assertEqual(guardask.vote(self.root, rid, j, ("a", "b")), "approved")
        self.assertEqual(j.calls, [])


SHOWN = {"rules.yaml": "rules.yaml", "agents.yaml": "agents.yaml", ".github/workflows/deploy.yml": ".github/",
         "umwayi/panel.py": "panel_file", "umwayi/guardask.py": "panel_file", "deploy/container.py": "safety_file",
         "main-goal.md": "main_goal", ".umwayi/enforcement.yaml": ".umwayi/"}


class Gate(Base):
    def test_approved_allows_exactly_that_path_and_task(self):
        self.assertTrue(self.gate(judge=judge_of(True, True)))
        self.assertEqual(self.told, [])
        self.assertTrue(guardask.allowed(self.root, "G-0001-T-01", GUARDED, NOW))
        self.assertFalse(guardask.allowed(self.root, "G-0001-T-02", GUARDED, NOW))  # the next task
        self.assertFalse(guardask.allowed(self.root, "G-0001-T-01", OTHER, NOW))  # another protected path
        self.assertFalse(guardask.allowed(self.root, "G-0001-T-01", "docs-parts/*", NOW))  # no wildcard
        self.assertFalse(guardask.allowed(self.root, "G-0001-T-01", "docs-parts/", NOW))
        self.assertFalse(guardask.allowed(self.root, "G-0001-T-01", GUARDED, NEXT_DAY))  # the day ended
        self.assertEqual(guardask.approved_paths(self.root, "G-0001-T-01", NOW), (GUARDED,))
        self.assertEqual(guardask.approved_paths(self.root, "G-0001-T-02", NOW), ())
        self.assertEqual(guardask.approved_paths(self.root, "G-0001-T-01", NEXT_DAY), ())

    def test_an_approval_does_not_open_a_second_path_of_the_same_task(self):
        self.assertTrue(self.gate(judge=judge_of(True, True)))
        j = judge_of(False, False)
        self.assertFalse(self.gate(path=OTHER, judge=j))
        self.assertEqual(guardask.approved_paths(self.root, "G-0001-T-01", NOW), (GUARDED,))

    def test_expires_with_the_task(self):
        self.assertTrue(self.gate(judge=judge_of(True, True)))
        guardask.close(self.root, "G-0001-T-02")
        self.assertTrue(guardask.allowed(self.root, "G-0001-T-01", GUARDED, NOW))
        guardask.close(self.root, "G-0001-T-01")
        self.assertFalse(guardask.allowed(self.root, "G-0001-T-01", GUARDED, NOW))
        guardask.close(self.root, "G-0001-T-01")  # a second close is quiet

    def test_denied_does_not_allow_and_tells_the_owner_once(self):
        self.assertFalse(self.gate(judge=judge_of(False, False)))
        self.assertEqual(self.said, ["Guard: the panel did not approve a change to docs-parts/ for task G-0001-T-01, the owner is told."])
        self.assertEqual(len(self.told), 1)
        self.assertFalse(guardask.allowed(self.root, "G-0001-T-01", GUARDED, NOW))
        self.assertFalse(self.gate(judge=judge_of(False, False)))  # the second ask does not tell again
        self.assertEqual(len(self.told), 1)
        self.assertEqual(len(self.said), 1)

    def test_undecided_unavailable_and_no_names_deny(self):
        self.assertFalse(self.gate(task="G-0002-T-01", judge=None))
        self.assertFalse(self.gate(task="G-0002-T-02", judge=judge_of(True, True), names=()))
        self.assertFalse(self.gate(task="G-0002-T-03", judge=judge_of(True, False, True, False)))
        self.assertEqual(len(self.told), 3)
        for t in ("G-0002-T-01", "G-0002-T-02", "G-0002-T-03"):
            self.assertFalse(guardask.allowed(self.root, t, GUARDED, NOW))

    def test_the_owners_own_paths_never_reach_the_panel(self):
        for path in ("rules.yaml", "agents.yaml", ".github/workflows/deploy.yml", "umwayi/panel.py", "umwayi/guardask.py",
                     "deploy/container.py", "main-goal.md", ".umwayi/enforcement.yaml"):
            j = judge_of(True, True)
            self.said.clear()
            self.assertFalse(self.gate(path=path, task="G-0003-T-01", judge=j), path)
            self.assertEqual(j.calls, [], path)
            self.assertEqual(self.said, ["Guard: %s may only be changed by the owner." % SHOWN[path]])
        self.assertEqual(len(self.told), 8)

    def test_no_line_and_no_notice_carries_the_plans_own_path(self):
        for path in ("docs-parts/R2-SECRET-x.md", "rules.yaml", "deploy/R2-SECRET.py"):
            self.gate(path=path, task="G-0007-T-01", judge=judge_of(False, False))
        shown = " ".join(self.said) + " ".join(a + b for a, b in self.told)
        self.assertNotIn("R2-SECRET", shown)

    def test_an_owner_path_tells_the_owner_once_per_task(self):
        self.assertFalse(self.gate(path="rules.yaml"))
        self.assertFalse(self.gate(path="rules.yaml"))
        self.assertEqual(len(self.told), 1)
        self.assertEqual(len(self.said), 1)

    def test_an_unguarded_path_needs_no_ask(self):
        j = judge_of(False, False)
        self.assertTrue(self.gate(path="umwayi/agents.py", judge=j))
        self.assertEqual(j.calls, [])
        self.assertEqual(self.told, [])

    def test_a_fault_denies_and_never_raises(self):
        self.assertFalse(self.gate(task="bad task!", judge=judge_of(True, True)))
        self.assertFalse(self.gate(now="no day", judge=judge_of(True, True)))
        self.assertFalse(self.gate(path=None, judge=judge_of(True, True)))

        def broken_notify(title, text):
            raise OSError("no notice")

        def broken_say(text):
            raise OSError("no output")
        self.assertFalse(guardask.gate(self.root, "G-0004-T-01", GUARDED, "x", None, judge_of(False, False), ("a", "b"),
                                       broken_notify, broken_say, NOW))
        self.assertFalse(guardask.gate(self.root, "G-0004-T-02", "rules.yaml", "x", None, None, (), broken_notify,
                                       broken_say, NOW))
        with mock.patch.object(guardask, "request", side_effect=RuntimeError("boom")):
            self.assertFalse(self.gate(task="G-0005-T-01", judge=judge_of(True, True)))
        self.assertGreaterEqual(len(self.told), 1)

    def test_a_read_only_root_denies(self):
        with mock.patch.object(guardask, "_write", return_value=False):
            self.assertFalse(self.gate(task="G-0006-T-01", judge=judge_of(True, True)))
        self.assertEqual(len(self.told), 1)

    def test_switched_off_changes_nothing(self):
        os.environ[guardask.ENV] = "0"
        self.assertFalse(guardask.enabled())
        j = judge_of(True, True)
        self.assertFalse(self.gate(judge=j))
        self.assertEqual(j.calls, [])
        self.assertEqual(self.told + self.said, [])
        self.assertFalse((self.root / ".umwayi").exists())


def task(**kw):
    t = {"goal": "Add the pure packet parser with its tests.", "context": ["umwayi/taskqueue.py"],
         "checks": ["A plan with an unknown field is refused with the word field."], "size": 60,
         "files": ["umwayi/goalpacket.py", "tests/goal/test_packet.py"]}
    t.update(kw)
    return t


def plan(*tasks):
    return json.dumps({"tasks": list(tasks)}).encode("utf-8")


class PlanWiring(Base):
    def refused(self, data, **kw):
        try:
            gp.parse_plan(data, **kw)
        except gp.PlanError as err:
            return err.word
        return None

    def test_the_parser_is_unchanged_by_default_and_allows_only_exact_entries(self):
        data = plan(task(files=["umwayi/goalpacket.py", GUARDED]))
        self.assertEqual(self.refused(data), "protected")
        self.assertEqual(self.refused(data, allow=()), "protected")
        self.assertIsNone(self.refused(data, allow=(GUARDED,)))
        self.assertEqual(self.refused(data, allow=(OTHER,)), "protected")
        self.assertEqual(self.refused(data, allow=("docs-parts/",)), "protected")
        never = plan(task(files=["rules.yaml"]))
        self.assertEqual(self.refused(never, allow=("rules.yaml",)), None)  # the parser only obeys what it is given
        self.assertEqual(gp.files_problem("rules.yaml"), "protected")

    def run_obj(self, judge, names=("a", "b")):
        notices = []
        obj = SimpleNamespace(root=self.root, goal="G-0001", say=self.said.append, guard_judge=judge,
                              env=SimpleNamespace(when=lambda: NOW))
        with mock.patch.object(goalrun, "_goal_judge_names", return_value=set(names)), \
                mock.patch.object(goalrun.taskqueue, "add_once", side_effect=lambda *a: notices.append(a)):
            got = goalrun._PlanRun.guard_allow(obj, plan(task(files=["umwayi/goalpacket.py", GUARDED])))
        return got, notices

    def test_guard_allow_returns_the_approved_files(self):
        got, notices = self.run_obj(judge_of(True, True))
        self.assertEqual(got, (GUARDED,))
        self.assertEqual(notices, [])
        self.assertTrue(guardask.allowed(self.root, "G-0001-T-01", GUARDED, NOW))

    def test_guard_allow_is_empty_when_the_panel_says_no_and_the_owner_is_told_in_the_queue(self):
        got, notices = self.run_obj(judge_of(False, False))
        self.assertEqual(got, ())
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0][1], "decision")
        self.assertLessEqual(len(notices[0][2]), 120)
        self.assertNotIn("x.md", notices[0][2] + str(notices[0][3]) + "".join(self.said))  # never the plan's own path

    def test_guard_allow_with_no_judge_or_one_owner_file_refuses_the_whole_plan(self):
        self.assertEqual(self.run_obj(None)[0], ())
        obj = SimpleNamespace(root=self.root, goal="G-0001", say=self.said.append, guard_judge=judge_of(True, True, True, True),
                              env=SimpleNamespace(when=lambda: NOW))
        two = plan(task(files=[GUARDED, "rules.yaml"]))
        with mock.patch.object(goalrun, "_goal_judge_names", return_value={"a", "b"}), \
                mock.patch.object(goalrun.taskqueue, "add_once"):
            self.assertEqual(goalrun._PlanRun.guard_allow(obj, two), ())

    def test_guard_allow_off_or_garbage_or_too_many_is_empty(self):
        os.environ[guardask.ENV] = "0"
        self.assertEqual(self.run_obj(judge_of(True, True))[0], ())
        os.environ.pop(guardask.ENV)
        obj = SimpleNamespace(root=self.root, goal="G-0001", say=self.said.append, guard_judge=judge_of(True, True),
                              env=SimpleNamespace(when=lambda: NOW))
        self.assertEqual(goalrun._PlanRun.guard_allow(obj, b"not json"), ())
        many = plan(task(files=["docs-parts/a.md", "docs-parts/b.md", "docs-parts/c.md", "docs-parts/d.md",
                                "docs-parts/e.md", "docs-parts/f.md"]))
        self.assertEqual(goalrun._PlanRun.guard_allow(obj, many), ())

    def test_the_scope_check_and_task_end_use_the_records(self):
        self.assertTrue(self.gate(judge=judge_of(True, True)))
        self.assertEqual(gp.scope_violations([GUARDED], ["umwayi/goalpacket.py", GUARDED]), [GUARDED])
        self.assertEqual(gp.scope_violations([GUARDED], ["umwayi/goalpacket.py", GUARDED], own=(GUARDED,)), [])
        self.assertEqual(gp.scope_violations([OTHER], ["umwayi/goalpacket.py", OTHER], own=(GUARDED,)), [OTHER])
        src = Path(goalrun.__file__).read_text()
        self.assertIn("guardask.approved_paths(self.root, f\"{self.goal}-{self.task}\"", src)
        self.assertIn("guardask.close(self.root, f\"{self.goal}-{self.task}\")", src)


class Rules(unittest.TestCase):
    def test_the_module_starts_nothing_and_reaches_no_network(self):
        src = Path(guardask.__file__).read_text()
        self.assertNotRegex(src, r"(?m)^\s*(import|from)\s+(subprocess|socket|urllib|http|requests|deploy)\b")
        self.assertNotIn(chr(0x2014), src)

    def test_it_imports_only_the_repo_lists_it_names(self):
        src = Path(guardask.__file__).read_text()
        self.assertIn("panel.never_delegated", src)
        self.assertIn("goalpacket.is_protected", src)


if __name__ == "__main__":
    unittest.main()
