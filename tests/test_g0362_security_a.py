"""G-0362 (guide G-0338 points 1, 2, 3 and G-0342 point 2): security lane A. Fakes and planted temp roots only.

Point 1: a corrupt sign in rate record fails CLOSED for a short lock; the shared bucket is smaller.
Point 2: a git call that carries a token also carries an empty hooks path in its environment.
Point 3: the self view refuses a missing cookie and a non admin on every route, each admin read is one audit entry, and a
panel helper with no data rule never receives the text.
G-0342 point 2: the real `feedback.redact` returns a tuple whose first item is the text, which `_gate_text` relies on.
"""
import json
import unittest
from unittest import mock

from deploy import accountwire as wire
from tests.test_muse_try_08_routes import NOW, call, make_ctx
from tests.test_q0806_self_view import make_self_ctx, plant_root
from umwayi import accountauth, accounts, feedback, goalgit, goalrun

SOURCE = "203.0.113.9"
ALL_GET = ("/api/self/state", "/api/self/board", "/api/self/mindmap", "/api/self/chat")
ALL_POST = (("/api/self/queue", {"title": "Do a thing"}), ("/api/self/chat", {"text": "hello"}))


class SigninRateFailsClosedTests(unittest.TestCase):
    def corrupt(self, store, text="not json"):
        store.counter_path("signin-rate").write_text(text, encoding="utf-8")

    def test_a_corrupt_record_refuses_and_locks_every_source_for_a_short_time(self):
        ctx, store, *_ = make_ctx(self)
        self.corrupt(store, "not json " + SOURCE)
        logged = []
        with self.assertRaises(accounts.AccountsError) as caught:
            accountauth.check_signin_rate(store, SOURCE, NOW, logged.append)
        self.assertEqual(str(caught.exception), accounts.RATE_LIMITED)
        self.assertEqual(logged, [accountauth.SIGNIN_RESET_LINE])
        self.assertNotIn("203.0.113", logged[0])
        for other in ("198.51.100.7", None, SOURCE):  # the lock covers every source
            with self.assertRaises(accounts.AccountsError):
                accountauth.check_signin_rate(store, other, NOW + accountauth.SIGNIN_LOCK_S - 1)
        self.assertEqual(accountauth.SIGNIN_LOCK_S, 300)

    def test_after_the_lock_the_record_is_empty_and_counting_starts_again(self):
        ctx, store, *_ = make_ctx(self)
        self.corrupt(store)
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, SOURCE, NOW)
        self.assertIsNone(accountauth.check_signin_rate(store, SOURCE, NOW + accountauth.SIGNIN_LOCK_S))
        record = json.loads(store.counter_path("signin-rate").read_text())
        self.assertEqual(sum(len(v) for v in record.values()), 1)

    def test_a_bad_shape_and_an_unreadable_lock_file_also_fail_closed(self):
        ctx, store, *_ = make_ctx(self)
        self.corrupt(store, json.dumps({"abc": "nope"}))
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, SOURCE, NOW)
        store2 = make_ctx(self)[1]
        store2.counter_path("signin-lock").write_text("garbage", encoding="utf-8")
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store2, SOURCE, NOW)

    def test_a_good_record_returns_none_and_the_unknown_bucket_is_thirty(self):
        ctx, store, *_ = make_ctx(self)
        self.assertIsNone(accountauth.check_signin_rate(store, SOURCE, NOW))
        self.assertEqual(accountauth.SIGNIN_UNKNOWN_MAX, 30)
        self.assertEqual(accountauth.SIGNIN_UNKNOWN_MAX, 3 * accountauth.SIGNIN_MAX)

    def test_the_routes_layer_logs_the_line_and_answers_429(self):
        ctx, store, *_ = make_ctx(self)
        logged = []
        ctx.log = logged.append
        self.corrupt(store)
        with mock.patch.object(accountauth, "verify_id_token", side_effect=accountauth.AuthRefused("bad")):
            status = call(ctx, "POST", "/api/signin", body={"id_token": "t"}, headers={"x-umwayi-source": SOURCE})[0]
        self.assertEqual(status, 429)
        self.assertEqual(logged, [accountauth.SIGNIN_RESET_LINE])


class GitTokenCarriesNoHooksTests(unittest.TestCase):
    def test_a_token_in_the_environment_comes_with_an_empty_hooks_path(self):
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            env = goalgit.spawn_env(home=True, environ={"PATH": "/usr/bin", "HOME": "/home/u", name: "x" * 8})
            self.assertEqual(env["GIT_CONFIG_COUNT"], "1")
            self.assertEqual((env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]), ("core.hooksPath", "/dev/null"))

    def test_without_a_token_nothing_extra_is_added_and_every_list_still_starts_with_the_hooks_word(self):
        env = goalgit.spawn_env(home=True, environ={"PATH": "/usr/bin", "HOME": "/home/u"})
        self.assertNotIn("GIT_CONFIG_COUNT", env)
        self.assertEqual(goalgit._PREFIX[1:3], ("-c", "core.hooksPath=/dev/null"))

    def test_no_other_name_of_the_callers_environment_gets_through(self):
        env = goalgit.spawn_env(home=True, environ={"PATH": "/usr/bin", "HOME": "/home/u", "GH_TOKEN": "t", "OTHER": "o"})
        self.assertNotIn("OTHER", env)


class SelfViewEveryRouteTests(unittest.TestCase):
    def test_a_missing_cookie_is_a_401_on_every_route(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        for path in ALL_GET:
            self.assertEqual(call(ctx, "GET", path)[0], 401, path)
        for path, payload in ALL_POST:
            self.assertEqual(call(ctx, "POST", path, body=payload)[0], 401, path)
        self.assertEqual(ctx.queued, [])

    def test_a_non_admin_is_refused_on_every_route_and_writes_no_audit_entry(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        for who in (user, other):
            for path in ALL_GET:
                self.assertEqual(call(ctx, "GET", path, who["id"])[0], 403, path)
            for path, payload in ALL_POST:
                self.assertEqual(call(ctx, "POST", path, who["id"], body=payload)[0], 403, path)
            self.assertEqual(accounts.audit_for(store, {"id": who["id"]}), [])

    def test_each_route_read_by_the_admin_writes_exactly_one_audit_entry(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        for number, (method, path, payload) in enumerate(
                [("GET", p, None) for p in ALL_GET] + [("POST", p, b) for p, b in ALL_POST], start=1):
            before = len([e for e in accounts.audit_for(store, {"id": admin["id"]}) if e["what"] == "self_view"])
            self.assertEqual(call(ctx, method, path, admin["id"], body=payload)[0], 200, path)
            after = len([e for e in accounts.audit_for(store, {"id": admin["id"]}) if e["what"] == "self_view"])
            self.assertEqual(after - before, 1, path)

    def test_a_panel_helper_without_the_data_rule_never_receives_the_goal_or_the_chat(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        asked = []
        for may_read in (None, lambda name: False, lambda name: "yes"):  # unset, no, and not exactly True
            ctx.panel_reply = wire.make_panel_reply(lambda agent, prompt: asked.append(prompt) or "x", ["muse"],
                                                    may_read=may_read)
            status, _h, _b, data = call(ctx, "POST", "/api/self/chat", admin["id"], body={"text": "private words"})
            self.assertEqual(status, 200)
            self.assertEqual(data["messages"][0]["text"], wire.NO_SAFE_HELPER_LINE)
        self.assertEqual(asked, [])


class RedactReturnTypeTests(unittest.TestCase):
    """G-0342 point 2: the real filter, not a fake. `_gate_text` takes item 0 of what `redact` returns."""

    def test_the_real_redact_returns_the_text_first_and_a_count_second(self):
        out = feedback.redact("mail someone@example.test now")
        self.assertIsInstance(out, tuple)
        self.assertEqual(len(out), 2)
        self.assertIsInstance(out[0], str)
        self.assertIsInstance(out[1], int)
        self.assertNotIn("someone@example.test", out[0])

    def test_gate_text_uses_that_first_item_and_cuts_at_the_limit(self):
        text = goalrun._gate_text("mail someone@example.test " + "x" * 400)
        self.assertNotIn("someone@example.test", text)
        self.assertEqual(len(text), goalrun.GATE_TEXT_MAX)

    def test_the_agent_name_is_scrubbed_like_the_detail(self):
        key = "sk" + "-" + "a1b2c3d4e5f6a7b8c9d0e1f2a3b4"  # built so no key shaped literal is in the file
        self.assertNotIn(key, goalrun._gate_text(key))


if __name__ == "__main__":
    unittest.main()
