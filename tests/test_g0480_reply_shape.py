"""G-0480: the private judge note shows the shape of a reply with no tag line, and a tag line later in prose is read."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import judgeprime, shadow
from umwayi import panel

NONCE = "0123456789abcdef"
VOTE = f"You are a judge. You only read.\nEnd with exactly one line: {panel.TAG} {NONCE} {{...}}\nNonce: {NONCE}"


class ShapeNoteTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def run_judge(self, out, err="", code=0):
        with mock.patch.object(shadow, "_proc", lambda r, h, t: SimpleNamespace(returncode=code, stdout=out, stderr=err)):
            return shadow._code_run(self.root, "judge-a", VOTE)

    def note(self):
        path = Path(self.root) / judgeprime.WHY_FILE
        return path.read_text() if path.exists() else ""

    def test_a_prose_reply_leaves_one_scrubbed_shape_line(self):
        home = os.path.expanduser("~")
        prose = ("Accept. The change looks fine.\n\n" + f"See {home}/x.py and mail me@example.com " + "y" * 400 + "\nsecond line")
        out = '{"model": "gpt-5-mini", "type": "x"}\n' + prose
        self.run_judge(out, code=0)
        text = self.note()
        shape = [ln for ln in text.splitlines() if ln.startswith("  shape:")]
        self.assertEqual(len(shape), 1)
        self.assertIn("lines", shape[0])
        self.assertIn("verdict word at a line start: yes", shape[0])
        self.assertIn("exit 0", shape[0])
        for secret in (home, "me@example.com", "y" * 201):
            self.assertNotIn(secret, text)
        self.assertLessEqual(len(shape[0].split("head: ", 1)[1]), judgeprime.SHAPE_HEAD)

    def test_model_name_is_read_from_the_jsonl(self):
        line = judgeprime.reply_shape("hello there", stdout='{"model": "gpt-5-mini"}\nhello there', code=0)
        self.assertIn("model gpt-5-mini", line)
        self.assertIn("verdict word at a line start: no", line)
        self.assertIn("model none", judgeprime.reply_shape("hello", None, 3))

    def test_a_tag_that_does_not_parse_is_noted_too(self):
        self.run_judge(f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["bogus"], "line": "x"}}')
        self.assertIn("  shape:", self.note())

    def test_a_good_reply_leaves_no_note(self):
        self.run_judge(f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "x"}}')
        self.assertEqual(self.note(), "")


class LateTagTests(unittest.TestCase):
    def test_a_tag_line_after_two_paragraphs_of_prose_is_the_verdict(self):
        reply = ("I read the diff.\nThe tests look right.\n\nOne more thing: the docs are fine.\nNothing else stands out.\n\n"
                 f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "Fine."}}\n')
        v = panel.parse_verdict(reply, NONCE)
        self.assertIsNotNone(v)
        self.assertEqual((v.verdict, v.codes), ("accept", ("ok",)))
        self.assertEqual(panel.parse_lenient(reply, NONCE)[1], "strict")


if __name__ == "__main__":
    unittest.main()
