"""G-0431 (e2e four): `opencode acp` answered session/new with an error on Modal and the line named nothing. The line now carries the JSON-RPC
error code and one fixed class word; no message text. The class words map to the exit classes of the judge and task lines."""
import types
import unittest

from umwayi import acp, verdictwhy


def err(code, message, data=None):
    return {"error": {"code": code, "message": message, "data": data}}


class ErrorTagTests(unittest.TestCase):
    def test_the_code_and_a_class_word(self):
        cases = (
            (err(-32000, "Authentication required"), "auth_required"),
            (err(-32603, "Internal error"), "internal"),
            (err(-32602, "Invalid params"), "bad_params"),
            (err(-32603, "no such file or directory: cwd"), "invalid_cwd"),
            (err(-32603, "Model not found: foo/bar"), "model_not_found"),
            (err(429, "Rate limit hit"), "rate_limited"),
            (err(1, "weird"), "other"),
        )
        for msg, word in cases:
            self.assertIn(f"class {word})", acp.error_tag(msg), msg)

    def test_the_message_text_is_never_returned(self):
        tag = acp.error_tag(err(-32603, "secret-looking text sk-abcdef0123456789 in /Users/someone/x", {"path": "/Users/someone"}))
        self.assertEqual(tag, " (code -32603, class other)")
        self.assertNotIn("secret", tag)
        self.assertNotIn("Users", tag)

    def test_a_bad_code_and_a_missing_error_are_total(self):
        self.assertEqual(acp.error_tag(err("x", "boom")), " (code none, class other)")
        self.assertEqual(acp.error_tag(err(True, "boom")), " (code none, class other)")
        self.assertEqual(acp.error_tag({"result": {}}), "")
        self.assertEqual(acp.error_tag(None), "")
        self.assertEqual(acp.error_tag({"error": "text"}), "")


class LineTests(unittest.TestCase):
    def failed(self, msg, method="session/new"):
        fake = types.SimpleNamespace(sign_in=None, _is_auth_error=acp.Chat._is_auth_error)
        with self.assertRaises(acp._Failed) as caught:
            acp.Chat._check_error(fake, msg, method)
        return caught.exception.lines[0]

    def test_session_new_error_line_names_code_and_class(self):
        line = self.failed(err(-32603, "Internal error"))
        self.assertEqual(line, "The agent answered session/new with an error (code -32603, class internal). The chat ended (exit 2).")

    def test_the_line_still_maps_to_the_session_class(self):
        line = self.failed(err(-32603, "Internal error"))
        self.assertEqual(verdictwhy.exit_class(line), "acp_session")

    def test_class_words_map_to_the_exit_classes(self):
        self.assertEqual(verdictwhy.exit_class("The agent answered session/new with an error (code 1, class model_not_found). The run ended (exit 2)."), "no_model")
        self.assertEqual(verdictwhy.exit_class("The agent answered the prompt with an error (code 1, class auth_required). The run ended (exit 2)."), "no_login")
        self.assertEqual(verdictwhy.exit_class("The agent answered the prompt with an error (code 1, class rate_limited). The run ended (exit 2)."), "usage_limit")
        self.assertEqual(verdictwhy.exit_class("The agent answered the prompt with an error (code 1, class other). The run ended (exit 2)."), "acp_prompt")


if __name__ == "__main__":
    unittest.main()
