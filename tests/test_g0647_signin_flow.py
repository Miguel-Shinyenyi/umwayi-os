"""G-0647: the sign in flow (docs/modal-deploy.md). Steps: a detect, b trigger and tell once, c wait, d auto pickup, e a one word
answer read from ntfy, f the helper is drawn again. Fake probes, fake ntfy, no network, no real CLI."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import notify, signin_assist, signinwatch
from umwayi import roleseats

TOPIC = "t" * 20
ENV = {notify.TOPIC_ENV: TOPIC, signinwatch.REPLY_TOPIC_ENV: TOPIC}
BY_CLI = {"droid": ["u-droid", "u-droid-build"], "codex": ["u-codex"]}


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = str(Path(self.tmp.name) / "root")
        Path(self.root).mkdir()
        self.state = str(Path(self.tmp.name) / "watch.json")
        self.lines, self.sent = [], []
        p = mock.patch.object(signinwatch, "agents_by_cli", return_value=BY_CLI)
        p.start()
        self.addCleanup(p.stop)
        self.now = 1_000_000

    def mark(self, cli="droid"):
        for n in BY_CLI[cli]:
            self.assertTrue(roleseats.mark_not_ready(self.root, n, "sign_in", now=self.now, cli=cli, home=self.tmp.name))

    def post(self, url, data, headers):
        self.sent.append(data.decode())
        return 200

    def run_step(self, probe, fetch=None, env=ENV, when=None, fresh=()):
        return signinwatch.step(self.root, self.state, env, when or self.now, probe, self.lines.append, post=self.post,
                                fetch=fetch or (lambda url: ""), home=self.tmp.name, just_checked=fresh)

    def drawn(self):
        return roleseats.not_ready(self.root, now=self.now, home=self.tmp.name)

    # a: detect
    def test_a_probe_words(self):
        self.assertEqual(signin_assist.judge(1, "not logged in"), signin_assist.NOT_SIGNED)  # G-0706g: the text must say it; judge(1, "x") is now not known
        self.assertEqual(signin_assist.judge(0, "ok"), signin_assist.SIGNED)
        self.assertEqual(signin_assist.judge(None, "", True), signin_assist.UNKNOWN)

    def test_a_muse_usage_failure_is_not_a_sign_in_proof(self):
        def runner(argv, **kw):
            return mock.Mock(returncode=1, stdout=b"muse usage: usage refresh failed (x)", stderr=b"")
        word = signin_assist.state_of("muse", "/h", {}, runner, which=lambda p: "/bin/muse")
        self.assertEqual(word, signin_assist.UNKNOWN)

    def test_a_signed_out_helper_is_found_by_its_mark(self):
        self.mark()
        self.assertEqual(signinwatch.signed_out(self.root, BY_CLI, now=self.now, home=self.tmp.name), ["droid"])

    # b: trigger, tell once per cooldown
    def test_b_told_once_per_cooldown_with_the_command(self):
        self.mark()
        r = self.run_step(lambda c: False)
        self.assertEqual(r["told"], ["droid"])
        self.assertEqual(len(self.sent), 1)
        self.assertIn("python3 -m deploy.signin_assist --only droid", self.sent[0])
        self.assertTrue(notify.safe(self.sent[0]))
        self.run_step(lambda c: False, when=self.now + 60)
        self.assertEqual(len(self.sent), 1)
        self.mark()
        self.run_step(lambda c: False, when=self.now + signinwatch.COOLDOWN_S + 1)
        self.assertEqual(len(self.sent), 2)

    def test_b_no_topic_prints_the_words_and_sends_nothing(self):
        self.mark()
        self.run_step(lambda c: False, env={})
        self.assertEqual(self.sent, [])
        self.assertTrue(any("Sign in needed for droid" in x for x in self.lines))

    # c: wait, bounded probes
    def test_c_probe_is_not_run_every_step_and_is_bounded(self):
        self.mark()
        calls = []
        self.run_step(lambda c: calls.append(c) or False)
        self.run_step(lambda c: calls.append(c) or False, when=self.now + 30)
        self.assertEqual(calls, ["droid"])
        self.run_step(lambda c: calls.append(c) or False, when=self.now + signinwatch.POLL_S + 1)
        self.assertEqual(calls, ["droid", "droid"])

    def test_c_a_fresh_check_is_not_repeated(self):
        self.mark()
        calls = []
        self.run_step(lambda c: calls.append(c) or False, fresh=("droid",))
        self.assertEqual(calls, [])

    # d: automatic pickup
    def test_d_a_passing_probe_draws_the_helper_again(self):
        self.mark()
        self.assertEqual(set(self.drawn()), {"u-droid", "u-droid-build"})
        r = self.run_step(lambda c: True)
        self.assertEqual(r["back"], ["droid"])
        self.assertEqual(self.drawn(), {})
        self.assertEqual(self.sent, [])

    # e: the one word answer
    def fetch_of(self, *texts):
        rows = [json.dumps({"id": f"id{i}", "event": "message", "message": t}) for i, t in enumerate(texts)]
        rows.insert(0, json.dumps({"id": "o", "event": "open"}))
        return lambda url: "\n".join(rows)

    def test_e_the_poll_url_and_ids(self):
        urls = []

        def fetch(url):
            urls.append(url)
            return json.dumps({"id": "abc", "event": "message", "message": "done"})
        texts, newest = signinwatch.read_replies(ENV, "prev", fetch)
        self.assertEqual((texts, newest), (["done"], "abc"))
        self.assertTrue(urls[0].endswith("/json?poll=1&since=prev"))
        self.assertEqual(signinwatch.read_replies({}, None, fetch), ([], None))

    def test_e_a_failing_fetch_is_quiet(self):
        def boom(url):
            raise OSError(TOPIC)
        self.assertEqual(signinwatch.read_replies(ENV, None, boom), ([], None))

    def test_e_done_probes_now_and_continues(self):
        self.mark()
        self.run_step(lambda c: False)
        r = self.run_step(lambda c: True, fetch=self.fetch_of("done"), when=self.now + 5)
        self.assertEqual(r["back"], ["droid"])
        self.assertEqual(self.drawn(), {})

    def test_e_skip_stops_asking_and_probing(self):
        self.mark()
        self.run_step(lambda c: False)
        calls = []
        self.run_step(lambda c: calls.append(c) or True, fetch=self.fetch_of("skip droid"), when=self.now + signinwatch.POLL_S + 1)
        self.assertEqual(calls, [])
        self.assertTrue(self.drawn())
        self.assertEqual(len(self.sent), 1)

    def test_e_other_text_is_data_and_runs_nothing(self):
        for text in ("rm -rf /", "done; ls", "done nosuchcli", "please run this", "DONE now now"):
            self.assertIsNone(signinwatch.parse_reply(text, ["droid"]), text)
        self.assertEqual(signinwatch.parse_reply(" Done ", ["droid"]), ("done", None))
        self.assertEqual(signinwatch.parse_reply("skip droid", ["droid"]), ("skip", "droid"))

    def test_e_own_notice_is_not_read_as_an_answer(self):
        self.mark()
        self.run_step(lambda c: False, fetch=self.fetch_of(signinwatch.TEXT % ("droid", "droid", "droid")))
        self.assertEqual(self.drawn() != {}, True)

    # f: continue
    def test_f_state_forgets_a_helper_that_signed_in_by_another_way(self):
        self.mark()
        self.run_step(lambda c: False)
        roleseats.mark_ready(self.root, "u-droid")
        roleseats.mark_ready(self.root, "u-droid-build")
        self.run_step(lambda c: False, when=self.now + 10)
        self.assertEqual(json.loads(Path(self.state).read_text())["clis"], {})


class Bugs(unittest.TestCase):
    def test_the_judge_pick_skips_a_marked_agent(self):
        from deploy import shadow
        src = Path(shadow.__file__).read_text()
        self.assertIn("roleseats.not_ready(root)", src)

    def test_a_usage_limit_is_not_worded_as_a_refusal(self):
        from deploy import judgelog
        self.assertIn("usage limit", judgelog.LINE_SLOW_PRIMER_LIMIT)
        self.assertNotIn("refusal", judgelog.LINE_SLOW_PRIMER_LIMIT)


if __name__ == "__main__":
    unittest.main()
