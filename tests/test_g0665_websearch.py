"""G-0665: the free web search tool and its place in the research step. Fakes only: no network, no library."""
import json
import tempfile
import unittest
from pathlib import Path

from deploy import researchstep, websearch
from umwayi import diligence, research

TOPIC = "queue scheduling for coding agents"
TODAY = "2026-12-25"
ON = {"UMWAYI_RESEARCH": "1"}


def fake(rows=None, boom=False):
    class DDGS:
        def text(self, query, **kw):
            if boom:
                raise RuntimeError("down")
            return rows
    return DDGS


ROWS = [
    {"title": "T1", "href": "https://example.org/a", "body": "A merge queue\x00 tests\x1b each change."},
    {"title": "T2", "href": "http://example.org/plain", "body": "not https"},
    {"title": "T3", "href": "https://example.org/a", "body": "duplicate"},
    {"title": "Only title", "href": "https://example.org/b", "body": ""},
    "junk",
]


class Search(unittest.TestCase):
    def test_keeps_https_cleans_and_drops_duplicates(self):
        got = websearch.search("merge queue", ddgs=fake(ROWS))
        self.assertEqual([r["url"] for r in got], ["https://example.org/a", "https://example.org/b"])
        self.assertEqual(got[0]["excerpt"], "A merge queue tests each change.")
        self.assertEqual(got[1]["excerpt"], "Only title")

    def test_caps(self):
        rows = [{"title": "t", "href": "https://example.org/" + "x" * 500, "body": "y" * 900}]
        got = websearch.search("q", ddgs=fake(rows))
        self.assertLessEqual(len(got[0]["url"]), websearch.MAX_URL)
        self.assertLessEqual(len(got[0]["excerpt"]), websearch.MAX_EXCERPT)

    def test_never_raises(self):
        self.assertEqual(websearch.search("q", ddgs=fake(boom=True)), [])
        self.assertEqual(websearch.last_cause, "failed")
        self.assertEqual(websearch.search("   ", ddgs=fake(ROWS)), [])
        self.assertEqual(websearch.last_cause, "no_query")

    def test_a_failed_try_is_tried_again_and_the_third_names_one_engine(self):
        seen = []

        class DDGS:
            def text(self, query, **kw):
                seen.append(kw.get("backend"))
                if len(seen) < 3:
                    raise RuntimeError("No results found")
                return ROWS
        self.assertTrue(websearch.search("q", ddgs=DDGS))
        self.assertEqual(seen, ["auto", "auto", "bing"])

    def test_cli_prints_json_lines_and_exits_zero(self):
        lines = []
        self.assertEqual(websearch.main(["merge", "queue"], out=lines.append, ddgs=fake(ROWS)), 0)
        self.assertEqual([json.loads(x)["url"] for x in lines], ["https://example.org/a", "https://example.org/b"])
        lines.clear()
        self.assertEqual(websearch.main(["q"], out=lines.append, ddgs=fake(boom=True)), 0)
        self.assertEqual(lines, [])


class Ensure(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_tool_first_and_helper_not_called(self):
        calls = []
        ok = researchstep.ensure(self.root, TOPIC, TODAY, run=lambda *a: calls.append(a) or "", agents=("u-search",),
                                 out=lambda _l: None, environ=ON,
                                 search=lambda q: websearch.search(q, ddgs=fake(ROWS)))
        self.assertTrue(ok)
        self.assertEqual(calls, [])
        self.assertEqual(len(research.load(self.root)), 2)

    def test_helper_only_when_tool_is_empty(self):
        calls = []
        reply = json.dumps({"url": "https://example.org/h", "excerpt": "A helper found this."})
        ok = researchstep.ensure(self.root, TOPIC, TODAY, run=lambda *a: calls.append(a) or reply, agents=("u-search",),
                                 out=lambda _l: None, environ=ON, search=lambda q: [])
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1)

    def test_a_secret_and_a_plain_http_source_are_refused(self):
        secret = "sk-" + "a1" * 20
        rows = [{"url": "https://example.org/s", "excerpt": "key " + secret}, {"url": "http://example.org/p", "excerpt": "plain"}]
        said = []
        ok = researchstep.ensure(self.root, TOPIC, TODAY, run=lambda *a: "", agents=("u-search",), out=said.append, environ=ON,
                                 search=lambda q: rows)
        self.assertFalse(ok)
        self.assertEqual(research.load(self.root), [])
        self.assertIn(research.LINE_NONE, said)


class Block(unittest.TestCase):
    def test_diligence_names_the_tool_and_stays_short(self):
        for role in ("builder", "tester", "guide"):
            text = diligence.block(role)
            self.assertIn("python3 -m deploy.websearch WORDS", text)
            self.assertLess(len(text), diligence.MAX_CHARS)


if __name__ == "__main__":
    unittest.main()
