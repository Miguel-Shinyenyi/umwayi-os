"""G-0663: a helper that searched the web and answered with URLs yields stored items; a reply with no source stays refused. Fakes only."""
import tempfile
import unittest
from pathlib import Path

from umwayi import research

TOPIC = "queue scheduling for coding agents"
TODAY = "2026-12-25"
FENCED = ('Here is what I found.\n```json\n{"url": "https://docs.github.com/merge-queue", "excerpt": "A merge queue tests each change."}\n'
          '{"url": "https://buildkite.com/docs/queues", "excerpt": "Queues hold jobs for agents."}\n```\n')
BULLETS = ("- [Merge queue docs](https://docs.github.com/en/merge-queue) tests each pull request on top of the queue.\n"
           "* https://buildkite.com/docs/queues - Agents pull jobs from named queues.\n"
           "https://docs.github.com/en/merge-queue repeated line should not store twice here\n")
NO_URL = "I could not run a search. I think merge queues are good, from memory 100%."
DENIED = "I am not allowed to use the web in this mode, permission denied."


def fake(reply):
    return lambda root, name, prompt: reply


class Parse(unittest.TestCase):
    def test_fenced_json(self):
        got = research.parse_lines(FENCED)
        self.assertEqual([u for u, _ in got], ["https://docs.github.com/merge-queue", "https://buildkite.com/docs/queues"])

    def test_json_with_other_key_names_and_a_bullet(self):
        got = research.parse_lines('- {"link": "https://example.org/a", "summary": "Text one."}')
        self.assertEqual(got, [("https://example.org/a", "Text one.")])

    def test_bullets_and_markdown_links(self):
        got = research.parse_lines(BULLETS)
        self.assertEqual([u for u, _ in got], ["https://docs.github.com/en/merge-queue", "https://buildkite.com/docs/queues"])
        self.assertIn("tests each pull request", got[0][1])
        self.assertNotIn("https://", got[1][1])

    def test_no_url_gives_nothing(self):
        for text in (NO_URL, DENIED, "", None, "http://plain.example/x some words in the line"):
            self.assertEqual(research.parse_lines(text), [])

    def test_strict_lines_still_work(self):
        got = research.parse_lines('{"url": "https://example.org/x", "excerpt": "Words."}\nnot json\n')
        self.assertEqual(got, [("https://example.org/x", "Words.")])


class Collect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def run_collect(self, runs, names):
        said = []
        ok = research.collect(self.root, TOPIC, TODAY, lambda r, n, p: runs[n], names, out=said.append, environ={})
        return ok, said

    def test_codex_style_reply_is_stored_with_source_hosts(self):
        ok, said = self.run_collect({"u-guide": DENIED, "u-codex": BULLETS}, ["u-guide", "u-codex"])
        self.assertTrue(ok)
        items = research.load(self.root)
        self.assertEqual(len(items), 2)
        self.assertEqual({i["source"].split("/")[2] for i in items}, {"docs.github.com", "buildkite.com"})
        self.assertIn("via u-codex", items[0]["who"])
        self.assertTrue(any("2 items stored" in s for s in said))

    def test_fenced_reply_stored(self):
        ok, _ = self.run_collect({"u-codex": FENCED}, ["u-codex"])
        self.assertTrue(ok)
        self.assertEqual(len(research.load(self.root)), 2)

    def test_a_reply_without_sources_is_refused(self):
        ok, said = self.run_collect({"u-guide": DENIED, "u-codex": NO_URL}, ["u-guide", "u-codex"])
        self.assertFalse(ok)
        self.assertEqual(research.load(self.root), [])
        self.assertEqual(said, [research.LINE_NONE])
        self.assertIsNotNone(research.impossible_reason(self.root, TOPIC, TODAY))


if __name__ == "__main__":
    unittest.main()
