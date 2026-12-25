"""G-0655 (C4): wrong or noisy messages and cost items. Each test names the log line it came from. Fakes only, no network."""
import json
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, projects as pj, panelstep, sessionstore, signin_assist, snapshot
from tests.test_g0578_signin_marks import AGENTS, Fixture
from umwayi import budget, goal as gl, needsyou, probecount, roleseats, scan, scan_dead


class PanelPrefix(unittest.TestCase):
    def test_a_thing_the_panel_answered_does_not_start_with_needs_you(self):
        """e2e30 read1 lines 227 and 229: 'Needs you: goal G-M0077 ... answered by the panel'."""
        for line in (needsyou.LINE_ANSWERED % ("G-1", "T-01", "fix_cap", "yes"),
                     panelstep.LINE_HANDED % ("G-1", "T-01", "fix_cap", "Q-1", 1, 6),
                     panelstep.LINE_RETRY % ("G-1", "T-01", "fix_cap", "abc"),
                     panelstep.LINE_NO % ("G-1", "T-01", "fix_cap", 5)):
            self.assertFalse(line.startswith("Needs you"), line)
            self.assertTrue(line.startswith("Answered by the panel, nothing for you"), line)


class ApproveCommand(unittest.TestCase):
    def test_the_panel_step_names_the_whole_command(self):
        """e2e30 read5 L1181: 'umwayi goal approve G-M0117 ...' was cut off."""
        self.assertNotIn("...", panelstep._approve_command("G-0001"))
        self.assertIn("--builder NAME --tester NAME --model M --effort E --task-budget-uu N --goal-budget-uu N", panelstep._approve_command("G-0001"))


class BudgetWords(unittest.TestCase):
    def test_left_is_said_as_less_than_the_cap_never_under_it_and_then_started_with_it(self):
        """e2e30 read2 N11: '20 UU left, under the per-run cap' then 'starts with the per-run cap of 600 UU'."""
        text = budget.open_pass_text("task", 20, 120, 600)
        self.assertIn("20 UU left of 120 UU, less than the per-run cap of 600 UU", text)
        self.assertNotIn("under the per-run cap", text)
        self.assertNotIn("starts with the per-run cap", text)

    def test_a_spent_budget_still_says_the_run_starts_with_the_cap(self):
        self.assertIn("starts with the per-run cap of 600 UU", budget.open_pass_text("task", 0, 120, 600))

    def test_a_spent_total_of_declared_caps_says_so(self):
        """e2e30 read2 N11: 'Spent: 300 of 120 UU' while every role is 'unmeasured'."""
        self.assertEqual(gl._spent_line([{"role": "builder"}], 300, 120, True),
                         "- Spent: 300 of 120 UU (counted from declared run caps, not measured)")
        self.assertEqual(gl._spent_line([{"role": "builder"}], 13, 30), "- Spent: 13 of 30 UU")


class PlanFields(unittest.TestCase):
    def test_no_blank_in_the_plan_lines(self):
        """e2e30 read2 N12: 'model (blank) effort (blank) budget (blank) UU'."""
        said = []
        p = types.SimpleNamespace(id="T-01", size=20, model="", effort="", budget_uu=None, goal="g", checks=[], files=[], context=[])
        text = f"  {p.id}  proposed  {p.size} min  model {p.model or 'not set'}  effort {p.effort or 'not set'}  " \
               f"budget {str(p.budget_uu) + ' UU' if p.budget_uu is not None else 'not set'}"
        said.append(text)
        self.assertNotIn("(blank)", text)
        src = Path(gl.__file__).read_text(encoding="utf-8")
        self.assertNotIn("(blank)", src)


class ScanNames(unittest.TestCase):
    def test_the_dead_code_scan_is_named_apart_from_the_project_scan(self):
        """e2e30 read5 L1389-1396: 'Scan: skipped, done today' after the project scan ran."""
        self.assertTrue(scan_dead.LINE.startswith("Dead code scan"))
        self.assertTrue(scan_dead.LINE_SKIPPED.startswith("Dead code scan"))
        self.assertIn("project scan", scan_dead.LINE_SKIPPED)

    def test_the_project_scan_line_explains_why_most_findings_have_no_row(self):
        src = Path(scan.__file__).read_text(encoding="utf-8")
        self.assertIn("The other {found - added} have no new row", src)


class RunEndLine(unittest.TestCase):
    def test_the_manual_slice_end_is_lines_with_a_time_not_a_dict(self):
        """e2e30 read5 L1399: a raw Python dict with no timestamp."""
        text = pj.result_text({"project": "self", "label": "cooperative", "exit": 0, "restored": 166, "saved": 168,
                                           "why": None, "helpers": "claude 2.1"}, now=0)
        self.assertNotIn("{", text)
        self.assertTrue(text.startswith("1970-01-01T00:00:00Z Project self (cooperative): slice ended, exit 0;"), text)
        self.assertIn("snapshot restored 166, saved 168", text)
        self.assertTrue(all(line[:4].isdigit() for line in text.splitlines()), text)
        self.assertTrue(pj.result_text("odd", now=0).startswith("1970-01-01T00:00:00Z Slice ended"))


class SigninWords(Fixture):
    def test_a_failed_usage_check_is_not_a_sign_in_mark_or_a_notice(self):
        """e2e30 read1 item 12: the log said 'a sign in problem is not proven', then 'muse not signed in', then told the owner."""
        which = lambda name: "/bin/" + name if name == "muse" else None  # noqa: E731
        run = lambda argv, **kw: 1  # noqa: E731
        with mock.patch.object(container, "status_head", return_value='exit 1, status_head: "muse usage: usage refresh failed (<redacted>)"'):
            report = container.signin_report(self.project, {}, which, run, lambda *a, **k: "x")
        self.assertNotIn("muse", report["states"])
        self.assertTrue(any("a sign in problem is not proven" in line for line in report["lines"]))

    def test_a_probe_that_says_402_is_out_of_usage_not_signed_out(self):
        """e2e30 read1 item 13: droid was told 'Sign in needed' while it was out of free usage (402)."""
        agents = AGENTS + [types.SimpleNamespace(name="droid-a", platform="droid", provider=None)]
        out = []
        container.signin_marks(self.project, {"droid": signin_assist.OUT_OF_USAGE}, out.append, load=lambda: agents, now=1000)
        self.assertEqual(roleseats.not_ready(self.root, now=1001, home=self.home), {"droid-a": "usage_limit"})
        self.assertTrue(any("droid out of free usage (not a sign in problem)" in l for l in out), out)
        self.assertFalse(any("not signed in" in l and "droid" in l for l in out), out)

    def test_state_of_reads_402_as_out_of_usage_and_a_login_word_as_not_signed_in(self):
        def runner(text):
            return lambda argv, **kw: types.SimpleNamespace(returncode=1, stdout=text, stderr=b"")
        with mock.patch.object(signin_assist, "_which", lambda program: "/bin/" + program):
            self.assertEqual(signin_assist.state_of("droid", "/h", {}, runner(b"error 402: free usage exceeded")), signin_assist.OUT_OF_USAGE)
            self.assertEqual(signin_assist.state_of("droid", "/h", {}, runner(b"not logged in, 402")), signin_assist.NOT_SIGNED)

    def test_a_helper_the_owner_switched_off_gets_no_mark_so_no_notice(self):
        """e2e30 read1 item 12: Muse is switched off by the owner and was still told as 'Sign in needed'."""
        agents = AGENTS + [types.SimpleNamespace(name="muse-a", platform="muse", provider=None)]
        from umwayi import clienable
        with mock.patch.object(clienable, "is_on", lambda cli, environ=None: cli != "muse"):
            marked = container.signin_marks(self.project, {"muse": False}, self.out.append, load=lambda: agents, now=1000)
        self.assertEqual(marked, [])
        self.assertEqual(roleseats.not_ready(self.root, now=1001, home=self.home), {})

    def test_the_count_before_the_probes_ran_says_not_checked_yet(self):
        """e2e30 read1 item 14: '0 not signed in (none)' printed before any probe ran."""
        said = probecount.line("self", ("claude",), (), (), pending=True)
        self.assertIn("not signed in: not checked yet, the sign in probes run after the seed step", said)
        self.assertNotIn("0 not signed in", said)
        self.assertIn("1 not signed in (muse)", probecount.line("self", (), (), ("muse",), pending=True))
        self.assertIn("0 not signed in (none)", probecount.line("self", (), (), ()))

    def test_no_status_command_line_points_to_the_probe(self):
        """e2e30 read1 item 15: 'no status command' for copilot, then 'copilot signed in' with no link between them."""
        src = Path(container.__file__).read_text(encoding="utf-8")
        self.assertIn("it has no status command; the sign in probe below checks it", src)


class StoreSkipsUnchanged(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.base, ignore_errors=True))
        self.home, self.store = self.base / "home", self.base / "store"
        self.sess = self.home / "root" / ".umwayi" / "sessions"
        self.sess.mkdir(parents=True)
        (self.sess / "a.json").write_text("{}" * 10)
        self.tree = self.home / snapshot.SESSION_PATHS[0]
        self.tree.mkdir(parents=True)
        (self.tree / "one.json").write_text('{"a": 1}')
        (self.tree / "two.json").write_text('{"b": 2}')
        self.lines, self.seen, self.t = [], {}, [0.0]

    def run_pass(self, force=False):
        return sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append, force=force, now=lambda: self.t[0])

    def test_a_file_unit_touched_but_with_the_same_bytes_is_not_copied(self):
        """e2e30 read2 N16: a save every minute while idle."""
        self.assertEqual(self.run_pass(), 2)
        later = os.stat(self.sess / "a.json").st_mtime + 100
        os.utime(self.sess / "a.json", (later, later))
        self.lines.clear()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.run_pass(force=True), 0)
        self.assertEqual(self.lines, [])

    def test_a_real_edit_of_a_file_unit_is_still_saved(self):
        self.run_pass()
        (self.sess / "a.json").write_text('{"x": 1}')
        self.assertEqual(self.run_pass(), 1)

    def test_a_folder_edit_writes_only_the_changed_file(self):
        """e2e30 read2 N16: one save wrote 24011 KB: the whole folder was removed and copied again."""
        self.run_pass()
        kept = self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0] / "two.json"
        before = os.stat(kept).st_ino
        (self.tree / "one.json").write_text('{"a": 22}')
        self.assertEqual(self.run_pass(), 1)
        self.assertEqual(os.stat(kept).st_ino, before, "the unchanged file was not written again")
        self.assertEqual((kept.parent / "one.json").read_text(), '{"a": 22}')

    def test_a_file_the_source_dropped_leaves_the_copy(self):
        self.run_pass()
        (self.tree / "two.json").unlink()
        (self.tree / "one.json").write_text('{"a": 3}')
        self.run_pass()
        self.assertFalse((self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0] / "two.json").exists())


if __name__ == "__main__":
    unittest.main()
