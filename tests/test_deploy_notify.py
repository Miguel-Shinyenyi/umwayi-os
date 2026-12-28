"""deploy/notify.py and deploy/rootstate.py (G-0256 T-05): what the owner is told, once, in ids and counts only."""
import contextlib
import http.server
import io
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from deploy import notify, rootstate as rs
from umwayi import budget, kill, logbook, taskqueue, units

DAY = "2026-12-11"
TOPIC = "Zx9" * 8
T1, T2 = ("G-0001", "T-01"), ("G-0001", "T-02")


def state(**kw):
    base = dict(kill=False, spent_uu=0, owner_rows=(), tasks={}, plans=(), pulls={})
    base.update(kw)
    return rs.RootState(**base)


class EventTests(unittest.TestCase):
    def kinds(self, old, new, cap=100):
        return [(m.kind, m.key) for m in notify.events("toy", DAY, old, new, cap)]

    def test_nothing_new_is_no_message(self):
        quiet = state(tasks={T1: "queued", T2: "merged"})
        self.assertEqual(self.kinds(None, quiet), [])
        self.assertEqual(self.kinds(quiet, quiet), [])

    def test_each_reason_to_reach_the_owner(self):
        old = state(tasks={T1: "running", T2: "running"})
        self.assertEqual(self.kinds(old, state(kill=True)), [("kill", f"kill:{DAY}")])
        self.assertEqual(self.kinds(old, state(owner_rows=("Q-0002", "Q-0001"))), [("owner", "rows:Q-0001,Q-0002")])
        new = state(tasks={T1: "needs owner", T2: "failed"})
        self.assertEqual(self.kinds(old, new), [("owner", "needs owner:G-0001/T-01"), ("owner", "failed:G-0001/T-02")])
        self.assertEqual(self.kinds(old, state(tasks={T1: "stopped", T2: "running"})), [("owner", "stopped:G-0001/T-01")])
        self.assertEqual(self.kinds(old, state(plans=("G-0002",))), [("owner", "plans:G-0002")])
        self.assertEqual(self.kinds(old, state(tasks={T1: "in review"}, pulls={T1: 12})), [("note", "pull:12")])  # Q-1899: an open pull request is a note, not Done
        self.assertEqual(self.kinds(old, state(tasks={T1: "merged", T2: "merged"})), [("done", f"merged:2:{DAY}")])

    def test_a_task_that_was_already_in_that_state_is_not_news(self):
        old = state(tasks={T1: "failed"})
        self.assertEqual(self.kinds(old, old), [])

    def test_the_budget_steps_and_the_stop(self):
        for spent, key in ((49, None), (50, "budget:50"), (80, "budget:20"), (90, "budget:10"), (95, "budget:stop"),
                           (300, "budget:stop")):
            got = self.kinds(None, state(spent_uu=spent))
            self.assertEqual(got, [] if key is None else [("budget", f"{key}:{DAY}")], spent)
        self.assertEqual(self.kinds(None, state(spent_uu=None)), [])  # not known is not a number
        self.assertIsNone(notify.percent_left(5, 0))

    def test_every_text_is_safe_and_long_lists_are_cut(self):
        many = {(f"G-{n:04d}", "T-01"): "failed" for n in range(1, 40)}
        new = state(kill=True, owner_rows=tuple(f"Q-{n:04d}" for n in range(60)), tasks=many, plans=("G-0100",), spent_uu=97)
        msgs = notify.events("toy", DAY, None, new, 100) + [notify.digest("toy", DAY, new, 100)]
        self.assertEqual(len(msgs), 6)
        for m in msgs:
            self.assertTrue(notify.safe(m.text), m.text)
            self.assertLessEqual(len(m.text), notify.MAX_TEXT)
        self.assertIn("and 34 more", [m for m in msgs if m.key.startswith("failed")][0].text)

    def test_what_is_not_safe(self):
        for text in ("", "a/b", "see https://x", "line\nbreak", 'say "x"', "`code`", "x" * 301, None, "a\\b", "$HOME", "a;b"):
            self.assertFalse(notify.safe(text), text)


class StaleMessageTests(unittest.TestCase):
    def test_one_message_with_ids_and_counts_only_and_none_when_nothing_was_stopped(self):
        self.assertIsNone(notify.stale("toy", DAY, [], 0))
        m = notify.stale("toy", DAY, ["G-0002", "G-0001"], 1)
        self.assertEqual((m.kind, m.text), ("owner", "Project toy: 2 stale goal(s) stopped (G-0001, G-0002), 1 worktree(s) removed."))
        self.assertTrue(notify.safe(m.text))

    def test_a_long_list_is_cut_and_still_safe(self):
        m = notify.stale("toy", DAY, [f"G-{n:04d}" for n in range(1, 21)], 7)
        self.assertIn("and 15 more", m.text)
        self.assertTrue(notify.safe(m.text))
        self.assertLessEqual(len(m.text), notify.MAX_TEXT)


class SendTests(unittest.TestCase):
    def setUp(self):
        self.posts = []
        self.m = notify.Message("k", "owner", "Project toy: 1 task(s) needs you (G-0001 T-01).")

    def post(self, url, data, headers):
        self.posts.append((url, data, headers))
        return 200

    def test_a_message_goes_to_the_topic_with_a_title_and_a_priority(self):
        self.assertTrue(notify.send(self.m, {notify.TOPIC_ENV: TOPIC}, self.post))
        url, data, headers = self.posts[0]
        self.assertEqual((url, headers), (f"https://ntfy.sh/{TOPIC}", {"Title": "umwayi: Needs you", "Priority": "high"}))
        self.assertEqual(data, self.m.text.encode())

    def test_no_topic_a_short_topic_a_bad_server_or_an_unsafe_text_sends_nothing(self):
        bad_env = ({}, {notify.TOPIC_ENV: "short"}, {notify.TOPIC_ENV: TOPIC + "/x"},
                   {notify.TOPIC_ENV: TOPIC, notify.SERVER_ENV: "http://example.com"},
                   {notify.TOPIC_ENV: TOPIC, notify.SERVER_ENV: "https://x/y?z"})
        for env in bad_env:
            self.assertFalse(notify.send(self.m, env, self.post), env)
        self.assertFalse(notify.send(notify.Message("k", "owner", "a/b"), {notify.TOPIC_ENV: TOPIC}, self.post))
        self.assertFalse(notify.send(notify.Message("k", "other", "fine"), {notify.TOPIC_ENV: TOPIC}, self.post))
        self.assertEqual(self.posts, [])

    def test_a_server_that_fails_is_false_and_never_an_error(self):
        def boom(url, data, headers):
            raise OSError(url)
        self.assertFalse(notify.send(self.m, {notify.TOPIC_ENV: TOPIC}, boom))
        self.assertFalse(notify.send(self.m, {notify.TOPIC_ENV: TOPIC}, lambda *a: 500))

    def test_a_real_post_reaches_a_server_on_this_computer(self):
        got = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.append((self.path, self.headers["Title"], self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        try:
            server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        except OSError:
            self.skipTest("this computer does not let a test listen on 127.0.0.1")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        env = {notify.TOPIC_ENV: TOPIC, notify.SERVER_ENV: f"http://127.0.0.1:{server.server_port}"}
        self.assertTrue(notify.send(self.m, env))
        self.assertEqual(got, [(f"/{TOPIC}", "umwayi: Needs you", self.m.text.encode())])


class LogLineTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.env = {notify.TOPIC_ENV: TOPIC}
        self.m = notify.Message("k", "owner", "Project toy: 1 task(s) needs you (G-0001 T-01).")

    def send(self, post, message=None, env=None):
        return notify.send(message or self.m, self.env if env is None else env, post, log=self.lines.append,
                           clock=lambda: datetime(2026, 12, 16, 9, 5, 7, tzinfo=timezone.utc))

    def test_a_send_logs_one_line_with_the_time_the_title_and_the_text(self):
        self.assertTrue(self.send(lambda *a: 200))
        self.assertEqual(self.lines, [f"2026-12-16T09:05:07Z notify sent: Needs you: {self.m.text}"])

    def test_the_default_log_prints_and_a_clock_in_another_zone_is_shown_in_utc(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            notify.send(self.m, self.env, lambda *a: 200,
                        clock=lambda: datetime(2026, 12, 16, 11, 5, 7, tzinfo=timezone(timedelta(hours=2))))
        self.assertEqual(out.getvalue(), f"2026-12-16T09:05:07Z notify sent: Needs you: {self.m.text}\n")

    def test_a_failed_post_or_a_500_logs_one_line_not_sent(self):
        def boom(url, data, headers):
            raise OSError("down")
        for post in (boom, lambda *a: 500):
            self.lines.clear()
            self.assertFalse(self.send(post))
            self.assertEqual(self.lines, [f"2026-12-16T09:05:07Z notify not sent: Needs you: {self.m.text}"])

    def test_tell_logs_one_line_per_message(self):
        texts = ["First notice.", "Second notice."]
        extra = [notify.Message(f"x:{n}", "owner", t) for n, t in enumerate(texts)]
        texts.append(notify.digest("toy", DAY, state(), 100).text)
        with tempfile.TemporaryDirectory() as tmp:
            got = notify.tell("toy", DAY, None, state(), 100, Path(tmp) / "s.json", self.env, lambda *a: 200,
                              extra=extra, log=self.lines.append)
        self.assertEqual(got, (3, 0))
        self.assertEqual(len(self.lines), got[0])
        for line, text in zip(self.lines, texts):
            self.assertIn(" notify sent: ", line)
            self.assertTrue(line.endswith(f": {text}"), line)

    def test_no_line_holds_the_topic(self):
        def boom(url, data, headers):
            raise OSError(url)
        self.send(boom)
        self.send(lambda *a: 500)
        self.send(lambda *a: 200)
        self.send(lambda *a: 200, notify.Message("k", "owner", f"a text with {TOPIC} in it"))
        self.assertEqual(len(self.lines), 4)
        for line in self.lines:
            self.assertNotIn(TOPIC, line)

    def test_an_unsafe_text_is_not_printed_and_no_topic_logs_nothing(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertFalse(self.send(lambda *a: 200, notify.Message("k", "owner", "unsafe/text")))
            self.assertFalse(notify.send(notify.Message("k", "owner", "unsafe/text"), self.env, lambda *a: 200))
            self.assertFalse(self.send(lambda *a: 200, env={}))
            self.assertFalse(notify.send(self.m, {}, lambda *a: 200))
        self.assertEqual((self.lines, out.getvalue()), ([], ""))

    def test_a_log_that_raises_changes_nothing(self):
        def bad(line):
            raise RuntimeError("no log")
        self.assertTrue(notify.send(self.m, self.env, lambda *a: 200, log=bad))
        self.assertFalse(notify.send(self.m, self.env, lambda *a: 500, log=bad))


class TellTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.json"
        self.posts, self.fail = [], False
        self.env = {notify.TOPIC_ENV: TOPIC}

    def post(self, url, data, headers):
        if self.fail:
            return 500
        self.posts.append(data.decode())
        return 200

    def tell(self, new, old=None, day=DAY):
        return notify.tell("toy", day, old, new, 100, self.path, self.env, self.post)

    def test_news_is_sent_once_and_the_digest_once_a_day(self):
        new = state(tasks={T1: "failed"})
        self.assertEqual(self.tell(new), (2, 0))  # the failed task and the digest
        self.assertEqual(self.tell(new), (0, 0))
        self.assertEqual(self.tell(new, day="2026-12-12"), (1, 0))  # the next day's digest; the failed task is not news
        self.assertEqual(len(self.posts), 3)

    def test_with_no_topic_each_message_is_printed_once_and_nothing_is_posted(self):
        """Seen 2026-12-12 on the laptop: 0 message(s) sent, 4 not sent, and the four were lost."""
        shown = []
        new = state(tasks={T1: "failed"})
        self.assertEqual(notify.tell("toy", DAY, None, new, 100, self.path, {}, self.post, show=shown.append), (0, 0))
        self.assertEqual(len(shown), 2)  # the failed task and the digest
        self.assertTrue(all(notify.safe(line.split(": ", 1)[1]) for line in shown), shown)
        self.assertEqual(self.posts, [])
        self.assertEqual(notify.tell("toy", DAY, None, new, 100, self.path, {}, self.post, show=shown.append), (0, 0))
        self.assertEqual(len(shown), 2)  # not printed a second time
        self.assertFalse(notify.has_topic({}))
        self.assertTrue(notify.has_topic(self.env))
        self.assertEqual(notify.tell("toy", "2026-12-13", None, new, 100, self.path, self.env, self.post, show=shown.append), (1, 0))
        self.assertEqual(len(shown), 2)  # with a topic nothing is printed: it is sent

    def test_an_old_credit_reading_is_told_once_a_week_and_credits_that_ended_once_a_day(self):
        # the owner, 2026-12-12: the reading is a weekly notice that only informs; credits that ended are told
        self.assertEqual(notify.credit_notes("toy", DAY, "muse", 6, None), [])
        self.assertEqual(notify.credit_notes("toy", DAY, "muse", None, None), [])
        (due,) = notify.credit_notes("toy", DAY, "muse", 9, None)
        self.assertIn("9 days old", due.text)
        self.assertIn("Nothing stops", due.text)
        self.assertEqual(due.key, notify.credit_notes("toy", "2026-12-14", "muse", 11, None)[0].key)   # the same week: once
        self.assertNotEqual(due.key, notify.credit_notes("toy", "2026-12-19", "muse", 16, None)[0].key)  # the next week: again
        (ended,) = notify.credit_notes("toy", DAY, "muse", 9, DAY)
        self.assertIn("no usage credits left", ended.text)
        self.assertEqual(notify.credit_notes("toy", DAY, "muse", 3, "2026-01-01"), [])  # ended on another day: not told today
        shown = []
        for _ in range(2):
            notify.tell("toy", DAY, None, state(), 100, self.path, {}, self.post, show=shown.append, extra=[due, ended])
        self.assertEqual(sum("credit" in line for line in shown), 2)  # each once, not again at the next look

    def test_a_message_that_was_not_sent_is_tried_again(self):
        self.fail = True
        self.assertEqual(self.tell(state(kill=True)), (0, 2))
        self.fail = False
        self.assertEqual(self.tell(state(kill=True)), (2, 0))

    def test_a_broken_state_file_is_the_empty_state_and_the_file_is_private(self):
        self.path.write_text("not json")
        self.assertEqual(notify.load_sent(self.path), {"sent": [], "digest": "", "records": []})
        self.tell(state(kill=True))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(TOPIC, self.path.read_text())
        self.assertFalse(notify.save_sent(Path(self.tmp.name) / "no" / "dir" / "s.json", {"sent": []}))


class RootStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_an_empty_root_reads_as_nothing_and_no_spend(self):
        s = rs.read(self.root, DAY)
        self.assertEqual((s.kill, s.spent_uu, s.owner_rows, s.tasks, s.plans, s.pulls), (False, 0, (), {}, (), {}))

    def test_spend_is_used_plus_reserved_today_rounded_up(self):
        for run, micros, day in (("c" * 16, 990_000, "2026-12-10"), ("a" * 16, 15_000, DAY), ("b" * 16, 20_000, DAY)):
            logbook.append(self.root, budget.entry(day, budget.reserve_text(run, "x", "claude-code", micros), "x", "x"))
        reading = units.Reading(units.MEASURED, 4_001, "x")
        logbook.append(self.root, budget.entry(DAY, budget.settle_text("a" * 16, "x", "claude-code", 15_000, reading, None), "x", "x"))
        self.assertEqual(rs.spent_today_uu(self.root, DAY), 3)  # 4001 used + 20000 reserved = 2.4 UU, rounded up
        (self.root / "LOGBOOK.md").write_text("edited by hand\n")
        self.assertIsNone(rs.spent_today_uu(self.root, DAY))

    def test_the_kill_switch_and_open_decisions_are_seen(self):
        kill.turn_on(self.root, DAY)
        row = taskqueue.add(self.root, "decision", "Decide a thing", "Recommended: yes.", DAY)
        taskqueue.add(self.root, "task", "Build a thing", "x", DAY)
        s = rs.read(self.root, DAY)
        self.assertEqual((s.kill, s.owner_rows), (True, (row.id,)))


if __name__ == "__main__":
    unittest.main()
