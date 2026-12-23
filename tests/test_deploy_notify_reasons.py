"""Owner notices name the goal and a fixed reason word for a plan held for a guard file and a task parked as `ask`
(G-M0034 T-01). Each message is safe text, is sent once for the same goal and reason, and logs one line without the topic."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from deploy import notify, rootstate as rs
from tests.goal.goalsupport import GoalCase
from umwayi import goalpacket as gp, goalstate as gs

DAY = "2026-12-11"
TOPIC = "Zx9" * 8
T1 = ("G-0001", "T-01")
CLOCK = lambda: datetime(2026, 12, 16, 9, 5, 7, tzinfo=timezone.utc)  # noqa: E731


def state(**kw):
    base = dict(kill=False, spent_uu=0, owner_rows=(), tasks={}, plans=(), pulls={})
    base.update(kw)
    return rs.RootState(**base)


class EventReasonTests(unittest.TestCase):
    def test_a_waiting_plan_held_for_a_guard_file_names_its_goal_and_reason(self):
        old = state()
        new = state(plans=("G-0002",), plan_reasons={"G-0002": "guard file"})
        msgs = notify.events("toy", DAY, old, new, 100)
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual((m.kind, m.key), ("owner", "plans:G-0002:guard file"))
        self.assertIn("Project toy: 1 plan(s) wait for your approval (G-0002), reason guard file.", m.text)
        self.assertIn("umwayi goal show G-0002", m.text)
        self.assertIn("umwayi goal approve G-0002", m.text)
        self.assertTrue(notify.safe(m.text))

    def test_a_task_parked_as_ask_names_its_goal_task_and_reason(self):
        old = state()
        new = state(tasks={T1: "needs owner"}, task_reasons={T1: "ask"})
        msgs = notify.events("toy", DAY, old, new, 100)
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual((m.kind, m.key), ("owner", "needs owner:G-0001/T-01:ask"))
        self.assertIn("Project toy: 1 task(s) needs you (G-0001 T-01), reason ask.", m.text)
        self.assertIn("Paste: umwayi goal answer G-0001 T-01 yes", m.text)
        self.assertIn(notify.REFUSE_HINT.strip(), m.text)
        self.assertTrue(notify.safe(m.text))

    def test_tasks_with_and_without_reasons_keep_their_own_messages(self):
        one, two = T1, ("G-0002", "T-02")
        new = state(tasks={one: "needs owner", two: "needs owner"}, task_reasons={one: "ask"})
        msgs = notify.events("toy", DAY, state(), new, 100)
        by_key = {m.key: m.text for m in msgs}
        self.assertIn("reason ask", by_key["needs owner:G-0001/T-01:ask"])
        self.assertEqual(by_key["needs owner:G-0002/T-02"],
                         "Project toy: 1 task(s) needs you (G-0002 T-02). Paste: umwayi goal answer G-0002 T-02 yes"
                         + notify.REFUSE_HINT)
        for text in by_key.values():
            self.assertTrue(notify.safe(text))

    def test_an_unsafe_reason_falls_back_to_the_legacy_message_and_key(self):
        for reason in ("guard/file", "ask; yes", "x" * 301, "", None):
            with self.subTest(reason=reason):
                plan = state(plans=("G-0002",), plan_reasons={"G-0002": reason})
                msg = notify.events("toy", DAY, state(), plan, 100)[0]
                self.assertEqual(msg.key, "plans:G-0002")
                self.assertEqual(msg.text,
                                 "Project toy: 1 plan(s) wait for your approval (G-0002). Paste: umwayi goal show G-0002"
                                 " Next: umwayi goal approve G-0002 --builder NAME --tester NAME")
                task = state(tasks={T1: "needs owner"}, task_reasons={T1: reason})
                msg = notify.events("toy", DAY, state(), task, 100)[0]
                self.assertEqual(msg.key, "needs owner:G-0001/T-01")
                self.assertEqual(msg.text, "Project toy: 1 task(s) needs you (G-0001 T-01). Paste: umwayi goal answer "
                                           "G-0001 T-01 yes" + notify.REFUSE_HINT)

    def test_state_without_reason_fields_keeps_todays_messages(self):
        old = SimpleNamespace(kill=False, owner_rows=(), tasks={}, plans=(), pulls={}, spent_uu=0)
        new = SimpleNamespace(kill=False, owner_rows=(), tasks={T1: "failed"}, plans=("G-0002",), pulls={}, spent_uu=0)
        msgs = notify.events("toy", DAY, old, new, 100)
        self.assertEqual([(m.key, m.text) for m in msgs],
                         [("failed:G-0001/T-01", "Project toy: 1 task(s) failed (G-0001 T-01)."),
                          ("plans:G-0002", "Project toy: 1 plan(s) wait for your approval (G-0002). Paste: umwayi goal "
                                           "show G-0002 Next: umwayi goal approve G-0002 --builder NAME --tester NAME")])

    def test_old_positional_construction_and_new_fields_have_safe_defaults(self):
        s = rs.RootState(False, 0, (), {}, (), {})
        self.assertEqual((s.task_reasons, s.plan_reasons), ({}, {}))


class SendAndLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {notify.TOPIC_ENV: TOPIC}

    def post(self, url, data, headers):
        return 200

    def messages(self):
        return (("plan", state(plans=("G-0002",), plan_reasons={"G-0002": "guard file"}),
                 "wait for your approval (G-0002), reason guard file."),
                ("ask", state(tasks={T1: "needs owner"}, task_reasons={T1: "ask"}),
                 "needs you (G-0001 T-01), reason ask."))

    def test_each_reason_message_is_sent_once_for_the_same_goal_and_reason(self):
        for name, new, _needle in self.messages():
            with self.subTest(name=name):
                path = Path(self.tmp.name) / f"{name}.json"
                notify.save_sent(path, {"sent": [], "digest": DAY, "records": []})
                self.assertEqual(notify.tell("toy", DAY, None, new, 100, path, self.env, self.post,
                                            clock=CLOCK, log=lambda line: None), (1, 0))
                self.assertEqual(notify.tell("toy", DAY, None, new, 100, path, self.env, self.post,
                                            clock=CLOCK, log=lambda line: None), (0, 0))
        # a new reason for the same goal is a new notice
        path = Path(self.tmp.name) / "other-reason.json"
        notify.save_sent(path, {"sent": [], "digest": DAY, "records": []})
        changed = state(tasks={T1: "needs owner"}, task_reasons={T1: "unclear"})
        self.assertEqual(notify.tell("toy", DAY, None, changed, 100, path, self.env, self.post,
                                    clock=CLOCK, log=lambda line: None), (1, 0))

    def test_each_sent_reason_message_logs_one_line_with_time_title_text_and_no_topic(self):
        for name, new, needle in self.messages():
            with self.subTest(name=name):
                path = Path(self.tmp.name) / f"log-{name}.json"
                notify.save_sent(path, {"sent": [], "digest": DAY, "records": []})
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    got = notify.tell("toy", DAY, None, new, 100, path, self.env, self.post, clock=CLOCK)
                self.assertEqual(got, (1, 0))
                lines = out.getvalue().splitlines()
                self.assertEqual(len(lines), 1)
                line = lines[0]
                self.assertTrue(line.startswith("2026-12-16T09:05:07Z notify sent: Needs you: "), line)
                self.assertIn(needle, line)
                self.assertNotIn(TOPIC, line)
                self.assertNotIn(TOPIC, path.read_text(encoding="utf-8"))


class RealRootReasonTests(GoalCase):
    def record_one_file_plan(self, files):
        goal = self.started()
        body = json.dumps({"tasks": [{
            "goal": "Change the one planned file safely.",
            "context": [],
            "checks": ["Check the one planned change can be answered pass or fail."],
            "size": 40,
            "files": files,
        }]}).encode("utf-8")
        gs.record_plan(self.root, goal, gp.parse_plan(body), "claude-guide", when=self.when, now=self.clock())
        return goal

    def test_a_waiting_plan_that_lists_a_guard_file_is_read_with_reason_guard_file(self):
        goal = self.record_one_file_plan(["umwayi/guardask.py"])
        s = rs.read(self.root, self.when)
        self.assertEqual(s.plans, (goal,))
        self.assertEqual(s.plan_reasons, {goal: "guard file"})
        msgs = [m for m in notify.events("toy", self.when, None, s, 100) if m.key.startswith("plans:")]
        self.assertEqual(len(msgs), 1)
        self.assertIn(goal, msgs[0].text)
        self.assertIn("reason guard file", msgs[0].text)
        self.assertTrue(notify.safe(msgs[0].text))

    def test_a_waiting_plan_of_ordinary_files_keeps_the_legacy_message(self):
        goal = self.planned(n=1)
        s = rs.read(self.root, self.when)
        self.assertEqual(s.plans, (goal,))
        self.assertEqual(s.plan_reasons, {})
        msgs = [m for m in notify.events("toy", self.when, None, s, 100) if m.key.startswith("plans:")]
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].key, f"plans:{goal}")
        self.assertNotIn("reason", msgs[0].text)
        self.assertIn(f"1 plan(s) wait for your approval ({goal}).", msgs[0].text)

    def test_a_missing_plan_file_gives_no_reason_for_the_waiting_plan(self):
        goal = self.planned(n=1)
        (gs.goal_dir(self.root, goal) / "plan.json").unlink()
        s = rs.read(self.root, self.when)
        self.assertEqual(s.plans, (goal,))
        self.assertEqual(s.plan_reasons, {})

    def test_a_broken_plan_file_gives_no_reason_for_the_waiting_plan(self):
        goal = self.planned(n=1)
        (gs.goal_dir(self.root, goal) / "plan.json").write_text("not json", encoding="utf-8")
        s = rs.read(self.root, self.when)
        self.assertEqual(s.plans, (goal,))
        self.assertEqual(s.plan_reasons, {})

    def test_a_task_parked_as_dirty_is_read_with_reason_dirty_and_noticed_with_it(self):
        goal = self.approved(n=1)
        gs.change_state(self.root, goal, "T-01", "needs owner", "dirty", when=self.when, now=self.clock())
        s = rs.read(self.root, self.when)
        self.assertEqual(s.tasks.get((goal, "T-01")), "needs owner")
        self.assertEqual(s.task_reasons.get((goal, "T-01")), "dirty")
        msgs = [m for m in notify.events("toy", self.when, None, s, 100) if m.key.startswith("needs owner:")]
        self.assertEqual(len(msgs), 1)
        self.assertIn(goal, msgs[0].text)
        self.assertIn("T-01", msgs[0].text)
        self.assertIn("reason dirty", msgs[0].text)
        self.assertTrue(notify.safe(msgs[0].text))


BAD_GOALS = ("G-0002 x", "G-0002;rm", "G-0002\nyes", "G-0002$(id)", "G-0002`id`", "G-0002 && yes", "g-0002", "G-00021",
             "G-0002\n", "", None, 7)


class CommandTextTests(unittest.TestCase):
    """G-0497 (guide review G-0368, point 2): a notice only names a command. The ids are fixed shapes and the reason is a
    fixed word, so goal text cannot make the command say something else."""

    def test_nothing_in_deploy_or_umwayi_runs_the_command_text(self):
        repo = Path(__file__).resolve().parents[1]
        text = (repo / "deploy" / "notify.py").read_text(encoding="utf-8")
        for word in ("subprocess", "os.system", "os.popen", "shlex", "exec(", "eval("):
            self.assertNotIn(word, text)
        users = []
        for folder in ("deploy", "umwayi"):
            for f in sorted((repo / folder).glob("*.py")):
                body = f.read_text(encoding="utf-8")
                if f.name != "notify.py" and any(w in body for w in ("answer_line", "plan_lines", "REFUSE_HINT",
                                                                   "with_lines")):
                    users.append(f.name)
        self.assertEqual(users, [])  # no other module builds or runs a notice command

    def test_the_command_lines_are_built_from_valid_ids_only(self):
        self.assertEqual(notify.answer_line("G-M0034", "T-01"), "umwayi goal answer G-M0034 T-01 yes")
        self.assertEqual(notify.plan_lines("G-0497")[0], "umwayi goal show G-0497")
        for bad in BAD_GOALS:
            with self.subTest(goal=bad):
                self.assertEqual(notify.answer_line(bad, "T-01"), "")
                self.assertEqual(notify.plan_lines(bad), ())
        for bad in ("T-1", "T-011", "T-01 x", "T-01;", "T-01\n", "T-0$(", None):
            with self.subTest(task=bad):
                self.assertEqual(notify.answer_line("G-0002", bad), "")

    def test_a_bad_goal_id_is_dropped_from_every_message(self):
        for bad in BAD_GOALS:
            with self.subTest(goal=bad):
                new = state(plans=(bad, "G-0003"), plan_reasons={bad: "guard file", "G-0003": "guard file"},
                            tasks={(bad, "T-01"): "needs owner", ("G-0003", "T-01"): "needs owner"},
                            task_reasons={(bad, "T-01"): "ask", ("G-0003", "T-01"): "ask"},
                            pulls={(bad, "T-01"): 5, ("G-0003", "T-02"): 6})
                for m in notify.events("toy", DAY, state(), new, 100):
                    self.assertTrue(notify.safe(m.text), m.text)
                    for ch in (";", "$", "`", "\n", "&", "|", "/"):
                        self.assertNotIn(ch, m.text)
                    if bad:
                        self.assertNotIn(str(bad).strip()[:6] + " ", m.text.replace("G-0003 ", ""))
                    self.assertNotIn("G-0002", m.text)
                    self.assertNotIn("#5", m.text)

    def test_a_reason_outside_the_fixed_words_is_never_named(self):
        for reason in ("ask yes", "guard file x", "refuse", "Ask", "tests", "$(id)"):
            with self.subTest(reason=reason):
                msgs = notify.events("toy", DAY, state(), state(plans=("G-0002",), plan_reasons={"G-0002": reason},
                                                                 tasks={T1: "needs owner"}, task_reasons={T1: reason}), 100)
                for m in msgs:
                    self.assertNotIn("reason", m.text)

    def test_a_title_or_name_that_is_not_safe_text_is_never_sent(self):
        for bad in ("a;b", "a\nb", "a$(b)", "a/b", "a\"b"):
            self.assertFalse(notify.safe(bad))
        m = notify.Message("k", "owner", "Project toy: x; umwayi goal answer G-0002 T-01 yes")
        self.assertFalse(notify.safe(m.text))
        self.assertEqual(notify.with_lines("Project toy: 1 task(s).", ["umwayi goal answer G-0002 T-01 yes; rm"]),
                         "Project toy: 1 task(s).")


class NoPathInTheNoticeTests(GoalCase):
    """G-0497 (guide review G-0368, point 5): a guard file plan names the fixed words `guard file` and the goal id, never
    the path, and a path that leaves the root is never read (point 3)."""

    def plan_with(self, files):
        goal = self.started()
        body = json.dumps({"tasks": [{"goal": "Change the one planned file safely.", "context": [],
                                      "checks": ["Check the one planned change can be answered pass or fail."],
                                      "size": 40, "files": files}]}).encode("utf-8")
        gs.record_plan(self.root, goal, gp.parse_plan(body), "claude-guide", when=self.when, now=self.clock())
        return goal

    def test_the_notice_never_names_the_path(self):
        for path in ("journal/entries/secret-name.md", "deploy/projects.json", "umwayi/guardask.py"):
            with self.subTest(path=path):
                goal = self.plan_with([path])
                s = rs.read(self.root, self.when)
                msgs = [m for m in notify.events("toy", self.when, None, s, 100) if goal in m.text]
                self.assertEqual(len(msgs), 1)
                text = msgs[0].text
                self.assertIn(f"({goal}), reason guard file.", text)
                for part in path.replace(".", "/").split("/") + ["secret-name"]:
                    self.assertNotIn(part, text.replace("deploy", "").replace("umwayi goal", ""))
                self.assertNotIn("/", text)
                self.assertNotIn(path, text)
                self.assertTrue(notify.safe(text))
                self.refuse_all()

    def set_files(self, goal, files):
        """The plan file as a helper could leave it: the parser would refuse these paths, the file reader sees them."""
        path = gs.goal_dir(self.root, goal) / "plan.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["tasks"][0]["files"] = files
        path.write_text(json.dumps(data), encoding="utf-8")

    def refuse_all(self):
        for goal in gs.list_goals(self.root):
            g = gs.read_goal(self.root, goal)
            g["refused"] = True
            path = gs.goal_dir(self.root, goal) / "goal.json"
            path.write_text(json.dumps(g, sort_keys=True), encoding="utf-8")

    def test_a_path_outside_the_root_and_a_dotdot_path_are_not_read_as_guard_files(self):
        for path in ("/etc/passwd", "../outside/deploy/projects.json", "a/../../x", "/tmp/journal/entries/x.md"):
            with self.subTest(path=path):
                self.assertFalse(rs._inside_root(self.root, path))
        goal = self.plan_with(["umwayi/guardask.py"])
        self.set_files(goal, ["../deploy/projects.json"])
        s = rs.read(self.root, self.when)
        self.assertEqual(s.plans, (goal,))
        self.assertEqual(s.plan_reasons, {})

    def test_a_link_inside_the_root_that_points_outside_is_not_followed(self):
        with tempfile.TemporaryDirectory() as out:
            link = self.root / "docs-link"
            link.symlink_to(out, target_is_directory=True)
            self.assertFalse(rs._inside_root(self.root, "docs-link/journal/entries/x.md"))
            flink = self.root / "one.md"
            flink.symlink_to(Path(out) / "secret.md")
            self.assertFalse(rs._inside_root(self.root, "one.md"))
            self.assertTrue(rs._inside_root(self.root, "umwayi/guardask.py"))
            real = self.root / "real"
            real.mkdir()
            (self.root / "inner").symlink_to(real, target_is_directory=True)
            self.assertTrue(rs._inside_root(self.root, "inner/x.md"))  # a link that stays inside is fine
            goal = self.plan_with(["umwayi/guardask.py"])
            self.set_files(goal, ["docs-link/deploy/projects.json"])
            s = rs.read(self.root, self.when)
            self.assertEqual(s.plan_reasons, {})
            self.assertEqual(s.plans, (goal,))


if __name__ == "__main__":
    unittest.main()
