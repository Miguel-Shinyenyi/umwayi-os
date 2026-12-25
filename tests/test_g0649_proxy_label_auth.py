"""G-0649: the proxy path word `TOKEN~RUN~LABEL` (G-0643). A wrong token never passes, an empty token never passes, and the compare is constant time.
Calls Proxy.route directly: no socket, no network."""
from __future__ import annotations

import hmac
import inspect
import unittest

from deploy import bedrockproxy as bp
from umwayi import proxyaccess

LOCAL = "L0calTokenForTests_0123456789"
MODEL = "openai.gpt-oss-120b-1%3A0"
TAIL = f"/model/{MODEL}/converse"


def make():
    return bp.Proxy("AKIAXXXXXXXXXXXXXXXX", "s" * 40, LOCAL, usage_file=None, stop_file=None, log=lambda t: None)


class LabelAuthTests(unittest.TestCase):
    def route(self, word):
        return make().route("POST", f"/p/{word}{TAIL}")

    def test_a_good_label_path_is_accepted(self):
        for word in (LOCAL, f"{LOCAL}~run1", f"{LOCAL}~run1~builder", f"{LOCAL}~~builder"):
            self.assertEqual(self.route(word), (bp.unquote(MODEL), "converse"), word)

    def test_a_wrong_token_with_a_label_is_refused(self):
        for word in ("WrongToken_0123456789012345~run1~builder", "WrongToken_0123456789012345~~builder", f"{LOCAL}x~run1~builder", f"{LOCAL[:-1]}~run1~builder"):
            self.assertEqual(self.route(word), (403, bp.LINES["token"]), word)

    def test_an_empty_token_is_refused(self):
        for word in ("~", "~run1~builder", "~~builder", "~run1", ""):
            self.assertEqual(self.route(word), (403, bp.LINES["token"]), word)

    def test_a_bare_tilde_after_the_token_is_refused(self):
        self.assertEqual(self.route(f"{LOCAL}~"), (403, bp.LINES["token"]))

    def test_an_empty_label_after_the_second_tilde_is_refused(self):
        self.assertEqual(self.route(f"{LOCAL}~run1~"), (403, bp.LINES["token"]))

    def test_a_label_with_odd_characters_is_refused(self):
        for label in ("a b", "a.b", "a%41", "a;b", "a" * 41, "é", "a~b"):
            self.assertEqual(self.route(f"{LOCAL}~run1~{label}"), (403, bp.LINES["token"]), label)

    def test_a_label_never_decides_the_token(self):
        self.assertEqual(make().label_of(f"/p/{LOCAL}~run1~builder{TAIL}"), "builder")
        self.assertEqual(make().run_of(f"/p/{LOCAL}~~builder{TAIL}"), bp.NO_RUN)

    def test_the_compare_is_constant_time(self):
        src = inspect.getsource(bp.Proxy.route)
        self.assertIn("hmac.compare_digest(token.encode(), self.local_token.encode())", src)
        self.assertNotIn("token ==", src)
        self.assertNotIn("== self.local_token", src)
        self.assertIs(bp.hmac.compare_digest, hmac.compare_digest)

    def test_proxyaccess_builds_what_the_proxy_accepts(self):
        env = {proxyaccess.URL_ENV: "http://127.0.0.1:4000", proxyaccess.TOKEN_ENV: LOCAL}
        url, token = proxyaccess.found(env, run="run1", label="builder")
        self.assertEqual(token, f"{LOCAL}~run1~builder")
        self.assertEqual(proxyaccess.found(env, label="builder")[1], f"{LOCAL}~~builder")
        for bad in ("a b", "", "x" * 41):
            self.assertEqual(proxyaccess.found(env, run="run1", label=bad)[1], f"{LOCAL}~run1")
        for run, label in (("run1", "builder"), (None, "builder"), ("run1", None)):
            word = proxyaccess.found(env, run=run, label=label)[1]
            self.assertIsInstance(self.route(word)[0], str)


if __name__ == "__main__":
    unittest.main()
