"""G-0648 B4: the sign in reply is data. Only `done` and `skip` (and `done NAME`, `skip NAME` with a name of a signed out helper) are read.
A hostile line is never run and never written to a file, and the topic value is never in any output, log line, state file or exception
text. A fake fetch returns the hostile lines. No network, no subprocess."""
import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from deploy import notify, signinwatch
from umwayi import roleseats

TOPIC = "secrettopic" + "z" * 12
ENV = {notify.TOPIC_ENV: TOPIC, signinwatch.REPLY_TOPIC_ENV: TOPIC}
BY_CLI = {"droid": ["u-droid"], "codex": ["u-codex"]}
HOSTILE = ["rm -rf /", "done; touch x", "done && touch x", "done\ntouch x", "skip `touch x`", "$(touch x)", "done " + "a" * 5000, "x" * 100000,
           "done droid; rm -rf /", "done ../../etc/passwd", "done DROID_extra", "skip  codex  extra", "{\"a\": 1", "[1,2,3]", "null", "",
           "done\x00", "DONE‮", "ok", "done now", "Done droid codex"]


def body(messages, ids=True):
    return "\n".join(json.dumps({"id": f"id{i}" if ids else 5, "event": "message", "message": m}) for i, m in enumerate(messages))


class Hostile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = str(self.base / "root")
        Path(self.root).mkdir()
        self.state = str(self.base / "watch.json")
        self.lines, self.sent = [], []
        p = mock.patch.object(signinwatch, "agents_by_cli", return_value=BY_CLI)
        p.start()
        self.addCleanup(p.stop)
        self.now = 1_000_000
        for n in BY_CLI["droid"]:
            roleseats.mark_not_ready(self.root, n, "sign_in", now=self.now, cli="droid", home=self.tmp.name)

    def tree(self):
        return sorted(str(p.relative_to(self.base)) for p in self.base.rglob("*"))

    def post(self, url, data, headers):
        self.sent.append((url, data.decode(), headers))
        return 200

    def run_step(self, fetch, probe=lambda cli: False):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            result = signinwatch.step(self.root, self.state, ENV, self.now, probe, self.lines.append, post=self.post, fetch=fetch,
                                      home=self.tmp.name)
        return result, buf.getvalue()

    def assert_clean(self, printed):
        every = "\n".join(self.lines) + printed
        self.assertNotIn(TOPIC, every)
        for bad in ("rm -rf", "touch x", "passwd", "$(", "‮"):
            self.assertNotIn(bad, every)
        self.assertLess(len(every), 5000)

    def test_hostile_lines_are_never_read_run_or_written(self):
        before = self.tree()
        res, printed = self.run_step(lambda url: body(HOSTILE))
        self.assert_clean(printed)
        self.assertEqual(self.tree().count("x"), 0)
        self.assertFalse(any(Path(p).name == "x" for p in self.tree()))
        self.assertFalse(os.path.exists("x"))
        created = [p for p in self.tree() if p not in before]
        self.assertTrue(all(Path(p).name not in ("x", "passwd") for p in created), created)  # the state file and the role marks only
        state = Path(self.state).read_text(encoding="utf-8")
        self.assertNotIn(TOPIC, state)
        for bad in HOSTILE:
            if len(bad) > 3 and bad not in ("null", "done"):
                self.assertNotIn(bad, state)
        # only the words `Done droid codex` is not a word (two names); `done now` is not a name of a signed out helper
        self.assertFalse(any("reply" in line for line in self.lines), self.lines)

    def test_the_exact_words_are_read(self):
        res, printed = self.run_step(lambda url: body(["done", "DONE droid"]))
        self.assertEqual([line for line in self.lines if "reply" in line], ["Sign in watch: reply done read for droid.", "Sign in watch: reply done read for droid."])
        self.lines.clear()
        res, printed = self.run_step(lambda url: body(["skip", "skip droid"]))
        self.assertEqual(sum("reply skip" in line for line in self.lines), 2)
        self.assertEqual(signinwatch.parse_reply("done codex", ["droid"]), None)  # a helper that is not signed out
        self.assertEqual(signinwatch.parse_reply("done ../x", ["droid"]), None)
        self.assertEqual(signinwatch.parse_reply("done droid", ["droid"]), ("done", "droid"))
        self.assertIsNone(signinwatch.parse_reply("done\ndroid", ["droid"]))
        self.assertIsNone(signinwatch.parse_reply("done;", ["droid"]))
        self.assertIsNone(signinwatch.parse_reply(5, ["droid"]))
        self.assertIsNone(signinwatch.parse_reply("done " + "a" * 100, ["a" * 100]))

    def test_a_fetch_that_raises_the_topic_prints_nothing_and_raises_nothing(self):
        def boom(url):
            raise urllib.error.URLError(f"cannot reach {url}")
        res, printed = self.run_step(boom)
        self.assert_clean(printed)
        self.assertEqual(res["waiting"], ["droid"])
        texts, newest = signinwatch.read_replies(ENV, None, fetch=boom)
        self.assertEqual((texts, newest), ([], None))

    def test_poll_get_error_text_never_leaves_read_replies(self):
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError(f"x {TOPIC}")):
            self.assertEqual(signinwatch.read_replies(ENV, None), ([], None))

    def test_junk_ids_and_json_do_not_reach_the_state_file(self):
        evil = [json.dumps({"id": "a b; touch x", "event": "message", "message": "done"}), json.dumps({"id": "ok1", "event": "message", "message": 7}),
                "not json at all", json.dumps(["list"]), json.dumps({"event": "open"}), json.dumps({"id": "good_1", "event": "message", "message": "skip"})]
        res, printed = self.run_step(lambda url: "\n".join(evil))
        state = json.loads(Path(self.state).read_text(encoding="utf-8"))
        self.assertEqual(state["since"], "good_1")
        self.assertNotIn("touch", json.dumps(state))
        self.assert_clean(printed)

    def test_a_topic_that_is_not_a_plain_name_makes_no_request(self):
        calls = []
        for topic in ("a b", "x;touch x", "x" * 300, "", "../x"):
            texts, _ = signinwatch.read_replies({signinwatch.REPLY_TOPIC_ENV: topic}, None, fetch=lambda u: calls.append(u) or "")
            self.assertEqual(texts, [])
        self.assertEqual(calls, [])

    def test_the_notice_and_the_log_never_hold_the_topic(self):
        out = []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
            res, printed = self.run_step(lambda url: "")
        self.assertEqual(res["told"], ["droid"])
        self.assertTrue(self.sent)
        every = "\n".join(self.lines + out) + printed
        self.assertNotIn(TOPIC, every)
        self.assertIn("sent", every)  # the notify log line says sent, with the topic masked


if __name__ == "__main__":
    unittest.main()
