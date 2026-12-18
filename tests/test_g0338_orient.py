"""G-0338 (the owner, 2026-12-18): each helper in use gets the overall context and the code map in its one session.

Fakes only: a folder for the root, fake agents, a fake map builder, a fake run. No CLI, no network, no model call.
Standard library and umwayi only."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import unittest.mock as m
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import agents, codemap, helpersession as hs, orient  # noqa: E402
from umwayi.agents import Agent  # noqa: E402

KEYISH = "sk" + "x" * 30  # key shaped on purpose; built from parts, never a real key


def agent(name="c", platform="claude-code", **kw):
    args = dict(name=name, platform=platform, command=platform, transport="cli", workdir="/w", max_turns=5)
    args.update(kw)
    return Agent(**args)


def fake_map(root):
    return {"version": 1, "rules_file": True, "skipped": [{"path": "a.bin"}], "areas": [
        {"area": "core", "files": [
            {"path": "core/big.py", "lang": "python", "bytes": 900, "lines": 90, "tests": ["t1.py"], "tests_total": 1},
            {"path": "core/small.py", "lang": "python", "bytes": 10, "lines": 2, "tests": [], "tests_total": 0}]}]}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "proj"
        (self.root / "docs").mkdir(parents=True)
        (self.root / "CLAUDE.md").write_text("# Rules\nBuild small.\nAPI " + KEYISH + "\nmail me@example.test\n", encoding="utf-8")
        (self.root / "README.md").write_text("# Acme\nA tool.\n", encoding="utf-8")
        (self.root / "docs" / "design.md").write_text("# The design\nbody text never shown\n", encoding="utf-8")
        (self.root / "main-goal.md").write_text("Make the average person an engineer.\n", encoding="utf-8")
        self.env = {hs.ENV_PROJECT: "proj-a"}

    def text(self, may=True, **kw):
        return orient.compose(self.root, "c", "model-x", may, build_map=fake_map, environ=self.env, **kw)


class ComposeTests(Base):
    def test_the_header_names_the_agent_model_and_project(self):
        t = self.text()
        self.assertIn("You are agent c running model model-x in project proj-a.", t)
        self.assertIn("only when a model reaches its usage limit", t)

    def test_no_model_says_its_own_default(self):
        t = orient.compose(self.root, "c", None, False, build_map=fake_map, environ=self.env)
        self.assertIn("its own default model", t)

    def test_the_context_has_the_first_lines_and_the_doc_titles_but_no_doc_body(self):
        t = self.text()
        self.assertIn("Build small.", t)
        self.assertIn("docs/design.md: The design", t)
        self.assertNotIn("body text never shown", t)

    def test_master_context_gives_headings_only(self):
        (self.root / "MASTER_CONTEXT.md").write_text("# Method\nsecret-ish body line\n## Rules\n", encoding="utf-8")
        t = self.text()
        self.assertIn("## Rules", t)
        self.assertNotIn("secret-ish body line", t)

    def test_the_code_map_is_a_table_with_the_biggest_file_first(self):
        t = self.text()
        self.assertIn("core | 2 files | 92 lines", t)
        self.assertLess(t.index("core/big.py"), t.index("core/small.py"))
        self.assertIn("skipped files: 1", t)

    def test_a_recorded_map_is_used_before_the_builder(self):
        folder = codemap.record_path(self.root).parent
        folder.mkdir(parents=True)
        codemap.record_path(self.root).write_text(json.dumps({"areas": [{"area": "rec", "files": []}]}), encoding="utf-8")
        t = orient.compose(self.root, "c", None, False, build_map=lambda r: self.fail("builder used"), environ=self.env)
        self.assertIn("rec | 0 files", t)

    def test_no_map_and_no_builder_says_so(self):
        t = orient.compose(self.root, "c", None, False, environ=self.env)
        self.assertIn(orient.LINE_NO_MAP, t)

    def test_a_builder_that_fails_gives_the_fixed_line_not_a_stop(self):
        def boom(root):
            raise RuntimeError("x")
        t = orient.compose(self.root, "c", None, False, build_map=boom, environ=self.env)
        self.assertIn(orient.LINE_NO_MAP, t)

    def test_secret_shaped_lines_and_emails_are_dropped(self):
        t = self.text()
        self.assertNotIn(KEYISH, t)
        self.assertNotIn("me@example.test", t)

    def test_a_foreign_absolute_path_drops_the_line(self):
        (self.root / "README.md").write_text("# A\nsee /Users/someone/private/file\nkeep this\n", encoding="utf-8")
        t = self.text()
        self.assertNotIn("/Users/someone", t)
        self.assertIn("keep this", t)

    def test_the_text_is_never_stored(self):
        before = sorted(str(p) for p in self.root.rglob("*"))
        self.text()
        self.assertEqual(before, sorted(str(p) for p in self.root.rglob("*")))


class DataRuleTests(Base):
    def test_a_helper_that_may_see_user_text_gets_the_goal_and_queue_titles(self):
        (self.root / "queue.md").write_text(
            "# Queue\n\n| id | kind | title | status | recommendation | answer | answered |\n| --- | --- | --- | --- | --- | --- | --- |\n"
            "| Q-0001 | task | Build the thing | open | the recommendation body | | |\n", encoding="utf-8")
        t = self.text(True)
        self.assertIn("Make the average person an engineer.", t)
        self.assertIn("Q-0001 Build the thing", t)
        self.assertNotIn("the recommendation body", t)

    def test_a_helper_that_may_not_gets_the_fixed_line_and_no_personal_text(self):
        t = self.text(False)
        self.assertNotIn("average person", t)
        self.assertNotIn("Q-0001", t)
        self.assertIn(orient.LINE_NO_PERSONAL, t)
        self.assertIn("Build small.", t)  # the public context stays

    def test_for_start_asks_the_data_rule_for_the_helper(self):
        with m.patch.object(orient, "reads_user_text", lambda root, name: False):
            out, line, size, mode = orient.for_start(self.root, agent(), hs.Session(self.root, "c", "claude-code", "p", 0, "i", False, None, None, True), "task", environ=self.env)
        self.assertIn(orient.LINE_NO_PERSONAL, out)
        self.assertNotIn("average person", out)


class CapTests(Base):
    def test_a_long_context_is_cut_at_a_line_with_the_fixed_line(self):
        for i in range(80):
            (self.root / "docs" / ("d%02d.md" % i)).write_text("# Title %d %s\n" % (i, "word " * 36), encoding="utf-8")
        t = self.text()
        self.assertLessEqual(len(t.encode("utf-8")), orient.CAP)
        self.assertIn(orient.LINE_CUT, t)

    def test_the_cap_argument_wins(self):
        t = self.text(cap=700)
        self.assertLessEqual(len(t.encode("utf-8")), 700)
        self.assertTrue(t.rstrip().endswith(orient.LINE_CUT))

    def test_the_short_text_has_header_and_map_only_under_its_cap(self):
        t = self.text(short=True)
        self.assertLessEqual(len(t.encode("utf-8")), orient.SHORT_CAP)
        self.assertIn("core/big.py", t)
        self.assertNotIn("Build small.", t)
        self.assertNotIn("average person", t)


def new_session(root, name="c", platform="claude-code", resume=False, oriented=False):
    record = {"oriented": {"date": "2026-12-18", "bytes": 1}} if oriented else None
    return hs.Session(root, name, platform, "proj-a", 0, "id", resume, None, record, True)


class PlanTests(Base):
    def test_a_new_session_gets_the_full_text_once(self):
        self.assertEqual(orient.plan("claude-code", new_session(self.root)), "full")

    def test_a_session_that_holds_it_gets_nothing(self):
        self.assertIsNone(orient.plan("claude-code", new_session(self.root, resume=True, oriented=True)))

    def test_a_resumed_session_from_before_the_orientation_is_oriented_once(self):
        self.assertEqual(orient.plan("claude-code", new_session(self.root, resume=True)), "full")

    def test_every_platform_is_assumed_to_resume_so_muse_and_kiro_also_get_it_once(self):
        for platform in ("muse", "kiro"):
            self.assertEqual(orient.plan(platform, new_session(self.root, platform=platform)), "full")
            self.assertIsNone(orient.plan(platform, new_session(self.root, platform=platform, resume=True, oriented=True)))

    def test_a_platform_in_no_resume_repeats_the_short_text(self):
        with m.patch.object(hs, "NO_RESUME", ("muse",)):
            self.assertEqual(orient.plan("muse", new_session(self.root, platform="muse", resume=True, oriented=True)), "short")
            self.assertIsNone(orient.plan("kiro", new_session(self.root, platform="kiro", resume=True, oriented=True)))

    def test_a_start_with_no_session_held_repeats_the_short_text(self):
        self.assertEqual(orient.plan("opencode", None), "short")

    def test_a_busy_helper_gets_nothing(self):
        s = new_session(self.root)
        s.busy = True
        self.assertIsNone(orient.plan("claude-code", s))


class ForStartTests(Base):
    def go(self, sess, platform="claude-code", **kw):
        return orient.for_start(self.root, agent(platform=platform), sess, "do the task", build_map=fake_map, environ=kw.get("env", self.env))

    def test_the_text_comes_before_the_task_in_a_fenced_block(self):
        out, line, size, mode = self.go(new_session(self.root))
        self.assertTrue(out.startswith(orient.OPEN + "\n"))
        self.assertTrue(out.endswith(orient.CLOSE + "\n\ndo the task"))
        self.assertEqual(mode, "full")
        self.assertGreater(size, 100)
        self.assertIsNone(line)

    def test_a_later_start_changes_nothing(self):
        out, line, size, mode = self.go(new_session(self.root, resume=True, oriented=True))
        self.assertEqual((out, line, size, mode), ("do the task", None, 0, None))

    def test_off_with_the_environment_word(self):
        out, _, _, mode = self.go(new_session(self.root), env={orient.ENV_OFF: "0"})
        self.assertEqual((out, mode), ("do the task", None))

    def test_a_fault_gives_the_prompt_and_one_fixed_line(self):
        with m.patch.object(orient, "compose", side_effect=RuntimeError("x")):
            out, line, size, mode = self.go(new_session(self.root))
        self.assertEqual((out, line, size, mode), ("do the task", orient.LINE_FAILED, 0, None))

    def test_no_text_is_added_when_the_prompt_would_be_too_large(self):
        out, _, _, mode = orient.for_start(self.root, agent(), new_session(self.root), "x" * (100 * 1024 - 10),
                                          build_map=fake_map, environ=self.env)
        self.assertIsNone(mode)
        self.assertNotIn(orient.OPEN, out)

    def test_the_short_start_does_not_build_a_map(self):
        orient.for_start(self.root, agent(platform="opencode"), None, "p", build_map=lambda r: self.fail("built"), environ=self.env)


class RecordTests(Base):
    def test_note_oriented_writes_the_date_and_size_only_and_note_start_keeps_it(self):
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.root) as s:
            self.assertTrue(s.note_start())
            self.assertTrue(s.note_oriented(1234))
        rec = hs.read_record(self.root, "c")
        self.assertEqual(sorted(rec["oriented"]), ["bytes", "date"])
        self.assertEqual(rec["oriented"]["bytes"], 1234)
        with hs.use(self.root, "c", "muse", environ=self.env, home=self.root) as s2:
            pass
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.root) as s3:
            s3.note_start()
        self.assertIn("oriented", hs.read_record(self.root, "c"))

    def test_a_busy_session_writes_nothing(self):
        s = new_session(self.root)
        s.locked = False
        self.assertFalse(s.note_oriented(1))


class RunAgentTests(Base):
    """The whole `run_agent` path with fakes: the text goes ahead of the first prompt only, and a failed start is not marked."""

    def setUp(self):
        super().setUp()
        self.prompts = []
        self.code = 0
        owner = self

        class FakeRun:
            model_gone_name = None
            model_used_up = False

            def __init__(s, root, ag, prompt, clock, **kw):
                s.agent, s.prompt = ag, prompt

            def go(s):
                owner.prompts.append(s.prompt)
                return agents.Result(owner.code, ["ran"])

        self.patches = [
            m.patch.object(agents, "_Run", FakeRun),
            m.patch.object(agents, "load", lambda root, given=None: [agent(name="c"), agent(name="o", platform="opencode")]),
            m.patch.object(agents, "with_workdir", lambda root, ag, wd: ag),
            m.patch.object(agents, "check_prompt", lambda p, platform: p),
            m.patch.object(agents, "check_options", lambda ag, cap, model, effort: agents.RunOptions()),
            m.patch.object(hs, "project_key", lambda root, environ=None: "proj-a"),
            m.patch.object(orient, "reads_user_text", lambda root, name: True),
            m.patch.object(codemap, "build", fake_map),
            m.patch.dict(os.environ, {"HOME": str(self.root)}),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop(orient.ENV_OFF, None)  # tests/__init__.py turns it off; these tests need it on (patch.dict restores it)

    def run_c(self, prompt="task"):
        return agents.run_agent(self.root, "c", prompt, lambda: "2026-12-18")

    def test_the_first_start_has_the_text_and_the_second_has_not(self):
        self.run_c("first")
        self.assertIn(orient.OPEN, self.prompts[0])
        self.assertTrue(self.prompts[0].endswith("first"))
        self.assertGreater(hs.read_record(self.root, "c")["oriented"]["bytes"], 100)
        sid = hs.helper_session_id("proj-a", "c")
        folder = self.root / ".claude" / "projects" / "f"
        folder.mkdir(parents=True)
        (folder / (sid + ".jsonl")).write_text("{}", encoding="utf-8")
        self.run_c("second")
        self.assertEqual(self.prompts[1], "second")

    def test_a_start_that_did_not_start_is_not_marked_oriented(self):
        self.code = 2
        self.run_c("first")
        self.assertIsNone(hs.read_record(self.root, "c"))
        self.code = 0
        self.run_c("again")
        self.assertIn(orient.OPEN, self.prompts[1])

    def test_a_lost_session_is_oriented_again(self):
        self.run_c("first")
        result = self.run_c("second")  # the store has no file for the session: a new session starts
        self.assertIn(hs.LINE_LOST, result.lines)
        self.assertIn(orient.OPEN, self.prompts[1])

    def test_a_fault_in_the_orientation_adds_one_line_and_the_run_goes_on(self):
        with m.patch.object(orient, "compose", side_effect=RuntimeError("x")):
            result = self.run_c("first")
        self.assertEqual(self.prompts[0], "first")
        self.assertEqual(result.lines.count(orient.LINE_FAILED), 1)
        self.assertEqual(result.code, 0)

    def test_the_environment_word_turns_it_off(self):
        with m.patch.dict(os.environ, {orient.ENV_OFF: "0"}):
            self.run_c("first")
        self.assertEqual(self.prompts[0], "first")


class WarmTests(Base):
    def helpers(self):
        return [agent(name="c"), agent(name="c"), agent(name="m", platform="muse"), agent(name="o", platform="opencode")]

    def test_a_dry_run_prints_names_and_sizes_and_runs_nothing(self):
        lines, ran = [], []
        with m.patch.object(orient, "reads_user_text", lambda root, name: True):
            n = orient.warm(self.root, self.helpers(), lambda *a: ran.append(a), build_map=fake_map, environ=self.env, out=lines.append)
        self.assertEqual(ran, [])
        self.assertEqual(n, 2)
        self.assertEqual(sum(1 for x in lines if x.startswith("orient c:")), 1)  # each helper once
        self.assertTrue(all("dry run, would send" in x for x in lines if "skipped" not in x))
        self.assertTrue(any("o: skipped, it repeats at every start" in x for x in lines))

    def test_go_runs_one_short_turn_per_new_session_and_prints_ok_or_failed(self):
        lines, ran = [], []
        codes = {"c": 0, "m": 1}

        def run(name, prompt):
            ran.append((name, prompt))
            return agents.Result(codes[name], [])
        with m.patch.object(orient, "reads_user_text", lambda root, name: True):
            orient.warm(self.root, self.helpers(), run, go=True, build_map=fake_map, environ=self.env, out=lines.append)
        self.assertEqual(ran, [("c", orient.INSTRUCTION), ("m", orient.INSTRUCTION)])
        self.assertTrue(any(x.startswith("orient c: ok, ") for x in lines))
        self.assertTrue(any(x.startswith("orient m: failed, ") for x in lines))

    def test_a_session_that_holds_it_is_skipped(self):
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.root) as s:
            s.note_start()
            s.note_oriented(10)
        lines = []
        sid = hs.helper_session_id("proj-a", "c")
        (self.root / ".claude" / "projects" / "f").mkdir(parents=True)
        (self.root / ".claude" / "projects" / "f" / (sid + ".jsonl")).write_text("{}", encoding="utf-8")
        with m.patch.dict(os.environ, {"HOME": str(self.root)}):
            orient.warm(self.root, [agent(name="c")], lambda *a: self.fail("ran"), build_map=fake_map, environ=self.env, out=lines.append)
        self.assertEqual(lines, ["orient c: skipped, its session holds it"])

    def test_the_command_is_a_dry_run_unless_go(self):
        import contextlib
        import io
        with m.patch.object(agents, "load", lambda root, given=None: [agent(name="c")]), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(orient.main(["warm", "--root", str(self.root)]), 0)
            self.assertEqual(orient.main(["nothing"]), 2)
        self.assertIn("dry run", out.getvalue())


class SourceTests(unittest.TestCase):
    def test_the_module_starts_no_process_and_imports_no_network_library(self):
        text = (REPO / "umwayi" / "orient.py").read_text(encoding="utf-8")
        imports = [x for x in text.splitlines() if x.startswith(("import ", "from "))]
        for word in ("subprocess", "socket", "urllib", "requests", "http", "deploy"):
            self.assertFalse([x for x in imports if word in x], word)
        self.assertNotIn("—", text)

    def test_the_launch_site_calls_it_once(self):
        text = (REPO / "umwayi" / "agents.py").read_text(encoding="utf-8")
        self.assertEqual(text.count("orient.for_start("), 1)

    def test_the_docs_exist_and_link(self):
        doc = (REPO / "docs" / "helper-orientation.md").read_text(encoding="utf-8")
        self.assertIn("(helper-sessions.md)", doc)
        self.assertIn("helper-orientation.md", (REPO / "docs" / "helper-sessions.md").read_text(encoding="utf-8"))
        self.assertNotIn("—", doc)


if __name__ == "__main__":
    unittest.main()
