"""G-0722a: the scan's inefficiency sweep. Four fixed rules (I1 poll, I2 serial slow calls, I3 repeated read,
I4 flat floor), each tested on a planted tree, plus the clean tree, the `scan: ok` marker, the test file and
test double skips, the report shape, the printed section, and the cap of five rows with the report-only default."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import scan as _scan  # noqa: E402
from umwayi import taskqueue  # noqa: E402

POLL = "import time\n\n\ndef wait_up(state):\n    while not state.ready:\n        time.sleep(0.5)\n"
SERIAL = "def fetch_all(items, ask):\n    out = []\n    for item in items:\n        out.append(ask(item))\n    return out\n"
REREAD = ("from pathlib import Path\n\n\ndef count(root, items):\n    n = 0\n    for item in items:\n"
          "        n += len(Path(root, 'goal.md').read_text())\n    return n\n")
TICK = "def _wait(ctx, wait_s, sleep):\n    for _ in range(wait_s):\n        sleep(1)\n        if ctx.halt:\n            return 1\n"
SELFSLEEP = ("CI_POLL_S = 30\n\n\nclass D:\n    def wait(self, kids):\n        while any(k.poll() is None for k in kids):\n"
             "            self.sleep(CI_POLL_S)\n")
JUDGE = ("def judge_new(self, pulls, seen):\n    done = 0\n    for number in sorted(pulls):\n"
         "        if self.checks_still_run(number):\n            continue\n        if not self.vote_time_ok():\n            break\n"
         "        done += 1\n")
ALIAS = ("def own(self, nums, facts_of=None):\n    read = facts_of or shadow.own_pr_facts\n    for number in nums:\n"
         "        word = shadow.own_pr_word(read('r', number))\n")
PASSES = ("PLAN_AGAIN_PASSES = 10\n\n\ndef keep(st):\n    st.plan_passes += 1\n"
          "    if st.plan_passes < PLAN_AGAIN_PASSES * 2:\n        return 'skipped'\n    return 'go'\n")
FLOOR = ("BUILD_MIN_S = 420\n\n\ndef can_start(stop, now):\n    if stop - now < BUILD_MIN_S:\n        return False\n"
         "    return True\n")


class IneffBase(unittest.TestCase):
    TODAY = "2026-12-28"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-ineff-")
        self.root = Path(self._tmp.name)
        for d in ("umwayi", "tools", "tests"):
            (self.root / d).mkdir()
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "docs").mkdir()
        names = "a b wait_up fetch_all count can_start " + " ".join(f"m{i}" for i in range(10)) + " ok r w take f"
        (self.root / "docs" / "uses.md").write_text(names, encoding="utf-8")  # every planted name is used
        (self.root / "tools" / "ci_shards.json").write_text(json.dumps({"shards": 1, "files": {}}), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def found(self, rule=None):
        got = _scan.find_inefficient(self.root, _scan.Budget())
        return [f for f in got if rule is None or f["rule"] == rule]

    def scan_now(self):
        return _scan.run(self.root, today=self.TODAY)


class RuleTests(IneffBase):
    def test_i1_a_while_loop_that_sleeps_a_constant(self):
        self.write("umwayi/a.py", POLL)
        got = self.found("I1")
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["file"], got[0]["line"], got[0]["kind"]), ("umwayi/a.py", 6, "inefficient"))
        self.assertIn("sleep(0.5)", got[0]["detail"])

    def test_i1_a_variable_delay_is_a_backoff_not_a_poll(self):
        self.write("umwayi/a.py", POLL.replace("time.sleep(0.5)", "time.sleep(delay)"))
        self.assertEqual(self.found("I1"), [])

    def test_i1_an_event_wait_whose_answer_is_used_is_not_a_poll(self):
        self.write("umwayi/a.py", "def f(proc):\n    while True:\n        try:\n            code = proc.wait(timeout=5)\n"
                                  "            break\n        except OSError:\n            pass\n")
        self.assertEqual(self.found("I1"), [])

    def test_i1_a_bare_timed_wait_is_a_poll(self):
        self.write("umwayi/a.py", "def f(ev, st):\n    while not st.done:\n        ev.wait(2)\n")
        self.assertEqual(len(self.found("I1")), 1)

    def test_i1_a_file_lock_try_with_a_deadline_is_not_a_poll(self):
        self.write("umwayi/a.py", "import fcntl, time\n\n\ndef take(fd):\n    while True:\n        try:\n"
                                  "            fcntl.flock(fd, fcntl.LOCK_NB)\n            return\n        except OSError:\n"
                                  "            time.sleep(0.05)\n")
        self.assertEqual(self.found("I1"), [])

    def test_i1_a_for_range_tick_that_sleeps_one_second_is_a_poll(self):
        self.write("umwayi/a.py", TICK)
        got = self.found("I1")
        self.assertEqual([(f["file"], f["line"]) for f in got], [("umwayi/a.py", 3)])
        self.assertIn("for range loop", got[0]["detail"])

    def test_i1_a_for_range_retry_with_a_variable_or_a_retry_name_is_not_a_poll(self):
        self.write("umwayi/a.py", TICK.replace("sleep(1)", "sleep(delay)"))
        self.write("umwayi/b.py", TICK.replace("range(wait_s)", "range(USAGE_RETRIES)"))
        self.write("umwayi/c.py", TICK.replace("sleep(1)", "sleep(USAGE_RETRY_S)"))
        self.assertEqual(self.found("I1"), [])

    def test_i1_self_sleep_with_a_constant_name_is_a_poll(self):
        self.write("umwayi/a.py", SELFSLEEP)
        got = self.found("I1")
        self.assertEqual([(f["file"], f["line"]) for f in got], [("umwayi/a.py", 7)])
        self.assertIn("sleep(CI_POLL_S)", got[0]["detail"])
        self.write("umwayi/a.py", SELFSLEEP.replace("sleep(CI_POLL_S)", "sleep(delay)"))
        self.assertEqual(self.found("I1"), [])
        self.write("umwayi/a.py", SELFSLEEP.replace("self.sleep(CI_POLL_S)", "self.clock.sleep(1)"))
        self.assertEqual(len(self.found("I1")), 1)

    def test_i2_a_judge_or_check_call_in_a_loop_with_a_budget_break_is_serial(self):
        self.write("umwayi/a.py", JUDGE)
        got = self.found("I2")
        self.assertEqual([(f["file"], f["line"]) for f in got], [("umwayi/a.py", 4)])
        self.assertIn("checks_still_run()", got[0]["detail"])

    def test_i2_a_call_through_a_slow_alias_is_found_and_a_pure_one_is_not(self):
        self.write("umwayi/a.py", ALIAS)
        got = self.found("I2")
        self.assertEqual([(f["file"], f["line"]) for f in got], [("umwayi/a.py", 4)])
        self.assertIn("read()", got[0]["detail"])
        self.write("umwayi/a.py", "def f(nums):\n    for n in nums:\n        signincheck.judge(n)\n        shadow.own_pr_word(n)\n")
        self.assertEqual(self.found("I2"), [])

    def test_i2_a_local_git_call_is_not_slow(self):
        self.write("umwayi/a.py", "def f(paths):\n    for p in paths:\n        _git(['cat-file', p])\n")
        self.assertEqual(self.found("I2"), [])

    def test_i5_a_pass_counter_under_a_passes_constant_that_skips_work(self):
        self.write("umwayi/a.py", PASSES)
        got = self.found("I5")
        self.assertEqual([(f["file"], f["line"]) for f in got], [("umwayi/a.py", 6)])
        self.assertIn("PLAN_AGAIN_PASSES", got[0]["detail"])

    def test_i5_a_clean_counter_and_a_non_skipping_if_give_nothing(self):
        self.write("umwayi/a.py", PASSES.replace("PLAN_AGAIN_PASSES * 2", "LIMIT").replace("plan_passes <", "plan_count <"))
        self.assertEqual(self.found("I5"), [])
        self.write("umwayi/a.py", PASSES.replace("return 'skipped'", "x = 1"))
        self.assertEqual(self.found("I5"), [])

    def test_i2_a_for_loop_of_slow_calls_without_a_pool(self):
        self.write("umwayi/a.py", SERIAL)
        got = self.found("I2")
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["file"], got[0]["line"]), ("umwayi/a.py", 4))
        self.assertIn("ask()", got[0]["detail"])

    def test_i2_a_pool_in_the_same_function_silences_it(self):
        self.write("umwayi/a.py", "from concurrent.futures import ThreadPoolExecutor\n\n\n" + SERIAL.replace(
            "    out = []", "    pool = ThreadPoolExecutor(4)\n    out = []"))
        self.assertEqual(self.found("I2"), [])

    def test_i2_a_fallback_chain_with_a_break_or_return_is_not_a_fan_out(self):
        self.write("umwayi/a.py", SERIAL.replace("out.append(ask(item))", "r = ask(item)\n        if r:\n            return r"))
        self.assertEqual(self.found("I2"), [])

    def test_i2_a_literal_list_of_steps_is_not_data(self):
        self.write("umwayi/a.py", "def f(ask):\n    for step in ('a', 'b', 'c'):\n        ask(step)\n")
        self.assertEqual(self.found("I2"), [])

    def test_i3_an_in_loop_read_of_a_loop_invariant_path(self):
        self.write("umwayi/a.py", REREAD)
        got = self.found("I3")
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["file"], got[0]["line"]), ("umwayi/a.py", 7))

    def test_i3_a_path_that_changes_with_the_loop_is_not_a_repeat(self):
        self.write("umwayi/a.py", REREAD.replace("Path(root, 'goal.md')", "Path(root, item)"))
        self.assertEqual(self.found("I3"), [])

    def test_i3_a_loop_that_writes_or_retries_reads_on_purpose(self):
        self.write("umwayi/a.py", REREAD + "\n\ndef w(root, items):\n    for item in items:\n"
                                           "        Path(root, 'g.md').write_text('x')\n        Path(root, 'g.md').read_text()\n")
        self.assertEqual([f["line"] for f in self.found("I3")], [7])
        self.write("umwayi/b.py", "from pathlib import Path\n\n\ndef r(root):\n    for n in range(3):\n        try:\n"
                                  "            return Path(root, 'g.md').read_text()\n        except OSError:\n            pass\n")
        self.assertEqual([f["file"] for f in self.found("I3")], ["umwayi/a.py"])

    def test_i4_a_flat_floor_that_gates_the_start_of_work(self):
        self.write("umwayi/a.py", FLOOR)
        got = self.found("I4")
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["file"], got[0]["line"]), ("umwayi/a.py", 5))
        self.assertIn("BUILD_MIN_S", got[0]["detail"])

    def test_i4_a_gap_or_age_check_is_not_a_start_gate(self):
        self.write("umwayi/a.py", "GAP_MIN_S = 60\n\n\ndef f(now, last):\n    if now - last > GAP_MIN_S:\n        return 1\n")
        self.assertEqual(self.found("I4"), [])

    def test_i4_a_return_of_a_ready_check_counts(self):
        self.write("umwayi/a.py", "MIN_BUILD_START_S = 1\n\n\ndef ok(stop, now):\n    return stop - now >= MIN_BUILD_START_S\n")
        self.assertEqual(len(self.found("I4")), 1)


class UnnamedCallTests(unittest.TestCase):
    def test_q1838_a_call_with_no_name_does_not_crash_the_write_check(self):
        """Audit of e50: `f()()` has no call name; `_writes_in` called startswith on None and raised."""
        import ast
        body = ast.parse("f()()\nx = 1\nopen('a', 'w')").body
        self.assertTrue(_scan._writes_in(body))
        self.assertFalse(_scan._writes_in(ast.parse("f()()\nx = 1").body))


class SilenceTests(IneffBase):
    def test_a_clean_tree_gives_no_finding(self):
        self.write("umwayi/a.py", "def add(a, b):\n    return a + b\n")
        self.assertEqual(self.found(), [])
        self.assertNotIn("inefficient", self.scan_now()["counts"])

    def test_the_scan_ok_marker_silences_each_rule(self):
        for text, line in ((POLL, 6), (SERIAL, 4), (REREAD, 7), (FLOOR, 5), (TICK, 3), (SELFSLEEP, 7), (JUDGE, 4),
                           (PASSES, 6)):
            rows = text.splitlines()
            rows[line - 1] += "  # scan: ok the wait is the design"
            self.write("umwayi/a.py", "\n".join(rows) + "\n")
            self.assertEqual(self.found(), [], text[:30])

    def test_the_marker_on_the_loop_header_silences_the_loop(self):
        self.write("umwayi/a.py", POLL.replace("while not state.ready:", "while not state.ready:  # scan: ok"))
        self.assertEqual(self.found(), [])

    def test_test_files_and_test_doubles_are_skipped(self):
        self.write("tools/test_poll.py", POLL)
        self.write("tools/conftest.py", POLL)
        self.write("umwayi/fake_clock.py", POLL)
        self.write("umwayi/a.py", "import time\n\n\ndef fake_wait(s):\n    while not s.ready:\n        time.sleep(1)\n\n\n"
                                  "class FakeBox:\n    def run(self, s):\n        while not s.ready:\n            time.sleep(1)\n")
        self.assertEqual(self.found(), [])

    def test_the_never_files_and_dirs_are_not_read(self):
        self.write("site/a.py", POLL)
        self.write("umwayi/secret_poll.py", POLL)
        self.assertEqual(self.found(), [])


class ReportTests(IneffBase):
    def plant(self, n=8):
        for i in range(n):
            self.write(f"umwayi/m{i}.py", POLL)

    def test_the_report_holds_the_kind_rule_line_and_the_note(self):
        self.write("umwayi/a.py", POLL)
        report = self.scan_now()
        f = next(x for x in report["findings"] if x["kind"] == "inefficient")
        self.assertEqual((f["rule"], f["file"], f["line"]), ("I1", "umwayi/a.py", 6))
        self.assertEqual(report["counts"]["inefficient"], 1)
        self.assertIn(_scan.INEFF_NOTE, report["limits"])
        on_file = json.loads((self.root / ".umwayi" / "scans" / "S-0001.json").read_text(encoding="utf-8"))
        self.assertEqual(on_file["findings"][0]["kind"], "inefficient")

    def test_the_shown_report_has_an_inefficient_code_section(self):
        self.write("umwayi/a.py", POLL)
        self.write("umwayi/b.py", FLOOR)
        self.scan_now()
        text = "\n".join(_scan.show_lines(self.root))
        self.assertIn("Inefficient code: 2 candidates (I1 1, I2 0, I3 0, I4 1, I5 0)", text)
        self.assertIn("Inefficient I1 umwayi/a.py:6", text)
        self.assertIn("Inefficient I4 umwayi/b.py:5", text)

    def test_the_driver_line_counts_each_rule(self):
        self.write("umwayi/a.py", POLL)
        lines = []
        report = self.scan_now()
        lines.append(_scan.ineff_line(report))
        self.assertIn("inefficient code: 1 candidates (I1 1, I2 0, I3 0, I4 0, I5 0)", lines[0])

    def test_by_default_it_only_reports(self):
        self.plant()
        report = self.scan_now()
        self.assertEqual(report["rows_added"], [])
        self.assertFalse(report["fixes"])
        self.assertEqual(len(report["would_queue"]), _scan.SCAN_ROWS_MAX)
        self.assertEqual(taskqueue.list_rows(self.root) if (self.root / "queue.md").exists() else [], [])

    def test_with_scan_fixes_at_most_five_rows_across_all_kinds(self):
        self.plant()
        self.write("autonomy.yaml", "scan_fixes: true\n")
        report = self.scan_now()
        self.assertEqual(len(report["rows_added"]), _scan.SCAN_ROWS_MAX)
        rows = taskqueue.list_rows(self.root)
        self.assertEqual(len(rows), _scan.SCAN_ROWS_MAX)
        self.assertTrue(all(r.title.startswith(_scan.PREFIX) and "inefficient" in r.title for r in rows))

    def test_other_kinds_come_before_inefficient_in_the_five(self):
        self.plant(6)
        self.write("umwayi/u.py", "# deprecated: gone\ndef old():\n    pass\n")
        self.write("autonomy.yaml", "scan_fixes: true\n")
        report = self.scan_now()
        kinds = [f["kind"] for f in report["findings"]]
        self.assertLess(kinds.index("deprecated"), kinds.index("inefficient"))
        self.assertEqual(len(report["rows_added"]), _scan.SCAN_ROWS_MAX)

    def test_a_kept_key_is_never_reported_again(self):
        self.write("umwayi/a.py", POLL)
        key = self.scan_now()["findings"][0]["key"]
        _scan.keep(self.root, key, "the wait is the design", "owner", self.TODAY)
        self.assertEqual([f for f in self.scan_now()["findings"] if f["kind"] == "inefficient"], [])


class CliTests(IneffBase):
    def test_scan_run_prints_the_inefficient_line(self):
        from umwayi import cli
        self.write("umwayi/a.py", POLL)
        out = io.StringIO()
        cli._cmd_scan(type("A", (), {"root": str(self.root), "scan_command": "run", "date": self.TODAY})(), out)
        self.assertIn("inefficient code: 1 candidates (I1 1, I2 0, I3 0, I4 0, I5 0)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
