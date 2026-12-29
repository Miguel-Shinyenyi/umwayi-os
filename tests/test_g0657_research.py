"""G-0657: research is enforced by code (owner 2026-12-25: agents do not answer from memory). Fakes only: no network."""
import ast
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import maingoal, researchstep
from umwayi import research

TOPIC = "queue scheduling for coding agents"
TODAY = "2026-12-25"
NAMES = ("u-search", "u-search2")  # G-0658: the helpers are roster names, not platform words
VIEW = {"feasible": "yes", "why": "It can be built.", "change": [], "ask": []}
DRAFT = ("# Main goal\n\nA small open site.\n\n## Where this ends\n\nThe site is public and has a page.\n\n## Context\n\nNotes.\n\n"
         "## Current module\n\nSite\n\n## Site\n\nThe site work.\n")


def store(root, topic=TOPIC, n=1):
    return [research.append(root, topic, "https://example.org/queues", "A merge queue tests each change on top of the queue.",
                            "test", __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%d")) for _ in range(n)]  # G-0687e: a vote ignores items over 30 days old, so a stored item takes the real day, not the fixed TODAY


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_append_load_get_and_ids(self):
        a, b = store(self.root, n=2)
        self.assertEqual((a["id"], b["id"]), ("R-0001", "R-0002"))
        self.assertEqual([i["id"] for i in research.load(self.root)], ["R-0001", "R-0002"])
        self.assertEqual(research.get(self.root, "R-0002")["source"], "https://example.org/queues")
        self.assertIsNone(research.get(self.root, "R-0009"))

    def test_validate_refuses_bad_items(self):
        for source in ("http://example.org/x", "https://nodot/x", "/etc/passwd", "../x", "two words"):
            with self.assertRaises(research.ResearchError, msg=source):
                research.append(self.root, TOPIC, source, "text", "me", TODAY)
        with self.assertRaises(research.ResearchError):
            research.append(self.root, TOPIC, "https://example.org/x", "", "me", TODAY)
        with self.assertRaises(research.ResearchError):
            research.append(self.root, TOPIC, "https://example.org/x", "text", "me", "yesterday")

    def test_secret_refused(self):
        secret = "gh" + "p_" + "A" * 12
        with self.assertRaises(research.ResearchError):
            research.append(self.root, TOPIC, "https://example.org/x", "token " + secret, "me", TODAY)
        self.assertEqual(research.load(self.root), [])

    def test_caps(self):
        item = research.append(self.root, "t" * 500 + " queue", "https://example.org/x", "e" * 5000, "w" * 100, TODAY)
        self.assertLessEqual(len(item["excerpt"]), research.MAX_EXCERPT)
        self.assertLessEqual(len(item["topic"]), research.MAX_TOPIC)
        self.assertLessEqual(len(research.block(self.root, "queue", TODAY)), research.MAX_BLOCK_CHARS + 1)

    def test_lookup_and_age(self):
        store(self.root)
        self.assertTrue(research.matching(self.root, "a queue for agents"))
        self.assertFalse(research.matching(self.root, "gardening tomatoes"))
        real = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).date()  # n14: store() takes the real day, so the days asked about count from it (a fixed 2027 day broke from 2027-01-11)
        day = lambda n: (real + __import__("datetime").timedelta(days=n)).isoformat()
        self.assertFalse(research.needs_collect(self.root, TOPIC, day(5)))
        self.assertTrue(research.needs_collect(self.root, TOPIC, day(40)))  # older than 30 days
        self.assertTrue(research.needs_collect(self.root, "gardening tomatoes", TODAY))

    def test_block_lists_items_or_says_none(self):
        self.assertIn("nothing is stored", research.block(self.root, TOPIC, TODAY))
        store(self.root)
        text = research.block(self.root, TOPIC, TODAY)
        self.assertIn("R-0001", text)
        self.assertIn("https://example.org/queues", text)


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        store(self.root)
        self.on = {"UMWAYI_RESEARCH": "1"}

    def test_memory_answer_is_accepted_only_with_the_check_off(self):
        """The fault: today a reply with no sources counts. Off it still does, on it is refused."""
        reply = "I know this from memory. It can be built."
        self.assertEqual(research.check_reply(self.root, reply, TOPIC, TODAY, {"UMWAYI_RESEARCH": "0"}), (True, ""))
        ok, line = research.check_reply(self.root, reply, TOPIC, TODAY, self.on)
        self.assertFalse(ok)
        self.assertIn("Sources:", line)

    def test_good_unknown_and_wrong_topic_ids(self):
        self.assertEqual(research.check_reply(self.root, "ok\nSources: R-0001", TOPIC, TODAY, self.on), (True, ""))
        ok, line = research.check_reply(self.root, "Sources: R-0007", TOPIC, TODAY, self.on)
        self.assertFalse(ok)
        self.assertIn("not in the research store", line)
        ok, line = research.check_reply(self.root, "Sources: R-0001", "gardening tomatoes", TODAY, self.on)
        self.assertFalse(ok)
        self.assertIn("does not match", line)

    def test_none_possible_only_when_the_step_said_so(self):
        reply = "Sources: none possible, because no helper had web search"
        ok, _ = research.check_reply(self.root, reply, "gardening tomatoes", TODAY, self.on)
        self.assertFalse(ok)  # research was never declared impossible
        research.set_state(self.root, "gardening tomatoes", False, "no helper with web search was ready", TODAY)
        ok, line = research.check_reply(self.root, reply, "gardening tomatoes", TODAY, self.on)
        self.assertTrue(ok)
        self.assertIn("none possible", line)

    def test_ask_checked_re_asks_once_with_the_refusal(self):
        prompts, replies = [], iter(["from memory", "better\nSources: R-0001"])

        def ask(p):
            prompts.append(p)
            return next(replies)
        reply, ok, line = research.ask_checked(ask, "Q", self.root, TOPIC, TODAY, self.on)
        self.assertTrue(ok)
        self.assertEqual(len(prompts), 2)
        self.assertIn("was refused", prompts[1])

    def test_ask_checked_gives_up_after_one_re_ask(self):
        prompts = []

        def ask(p):
            prompts.append(p)
            return "from memory"
        _r, ok, line = research.ask_checked(ask, "Q", self.root, TOPIC, TODAY, self.on)
        self.assertFalse(ok)
        self.assertEqual(line, research.LINE_NO_RESEARCH)
        self.assertEqual(len(prompts), 2)


class Step(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.on = {"UMWAYI_RESEARCH": "1"}

    def test_fake_helper_items_are_stored(self):
        seen, said = [], []
        reply = json.dumps({"url": "https://example.org/a", "excerpt": "Read this."}) + "\nnoise\n" + \
            json.dumps({"url": "ftp://bad", "excerpt": "no"})

        def run(root, agent, prompt):
            seen.append(agent)
            return reply
        self.assertTrue(researchstep.ensure(self.root, TOPIC, TODAY, agents=NAMES, run=run, out=said.append, environ=self.on))
        self.assertEqual([i["id"] for i in research.load(self.root)], ["R-0001"])
        self.assertEqual(seen, [NAMES[0]])
        calls = []
        researchstep.ensure(self.root, TOPIC, TODAY, agents=NAMES, run=lambda *a: calls.append(a) or "", out=said.append, environ=self.on)
        self.assertEqual(calls, [])  # fresh item: no second collection

    def test_no_helper_says_so_and_allows_none_possible(self):
        said = []
        self.assertFalse(researchstep.ensure(self.root, TOPIC, TODAY, agents=NAMES, run=lambda *a: "", out=said.append, environ=self.on))
        self.assertEqual(said, [researchstep.LINE_NONE])
        self.assertIn("none possible", research.block(self.root, TOPIC, TODAY))
        ok, _ = research.check_reply(self.root, "Sources: none possible, because no search", TOPIC, TODAY, self.on)
        self.assertTrue(ok)

    def test_helper_that_raises_is_skipped(self):
        def run(root, agent, prompt):
            if agent == NAMES[0]:
                raise OSError("down")
            return json.dumps({"url": "https://example.org/a", "excerpt": "Read this."})
        self.assertTrue(researchstep.ensure(self.root, TOPIC, TODAY, agents=NAMES, run=run, out=lambda _l: None, environ=self.on))

    def test_off_does_nothing(self):
        self.assertTrue(researchstep.ensure(self.root, TOPIC, TODAY, agents=NAMES, run=lambda *a: 1 / 0, environ={"UMWAYI_RESEARCH": "0"}))


class Talk(unittest.TestCase):
    NAMES = ("a", "b", "c")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        self.draft = Path(self.tmp.name) / "draft.md"
        self.draft.write_text(DRAFT, encoding="utf-8")

    def talk(self, tail, env):
        out, prompts = [], []

        def run(root, agent, prompt):
            prompts.append(prompt)
            n = prompt.rsplit("Nonce: ", 1)[1].strip()
            return f"thinking\n{tail}\n{maingoal.VIEW_TAG} {n} {json.dumps(VIEW)}"
        with mock.patch.dict(os.environ, env):
            with mock.patch("deploy.researchstep.ensure", return_value=True):
                maingoal.talk(self.root, self.draft, self.NAMES, TODAY, run=run, read_line=lambda _p: "stop",
                              out=out.append, tty=lambda: True, nonce=lambda: "nn")
        return out, prompts

    def test_memory_reply_counted_today_refused_now(self):
        out, _ = self.talk("", {"UMWAYI_RESEARCH": "0"})
        self.assertTrue(any("a: yes." in line for line in out), out)  # the fault: accepted with no sources
        out, prompts = self.talk("", {"UMWAYI_RESEARCH": "1"})
        self.assertTrue(any("not accepted: no research" in line for line in out), out)
        self.assertFalse(any("a: yes." in line for line in out))
        self.assertEqual(len(prompts), 6)  # three members, one re-ask each

    def test_sourced_reply_is_accepted_and_prompt_carries_the_block(self):
        topic = maingoal._research_topic(DRAFT)
        research.append(self.root, topic, "https://example.org/a", "Read this.", "test", TODAY)
        out, prompts = self.talk("Sources: R-0001", {"UMWAYI_RESEARCH": "1"})
        self.assertTrue(any("a: yes." in line for line in out), out)
        self.assertIn("R-0001", prompts[0])
        self.assertEqual(len(prompts), 3)


class Judge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def vote(self, tail, env, extra=""):
        from types import SimpleNamespace
        from deploy import panelstep
        from umwayi import panel
        prompts = []

        def run(root, agent, prompt):
            prompts.append(prompt)
            n = prompt.rsplit("Nonce: ", 1)[1].strip()
            return f'{tail}\n{panel.TAG} {n} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'
        with mock.patch.dict(os.environ, env), mock.patch("deploy.researchstep.ensure", return_value=True):
            got = panelstep._vote_text(str(self.root), "the plan of goal G-1", "Is it good?", SimpleNamespace(judges=("a", "b")), run,
                                       data=TOPIC + extra)
        return got, prompts

    def test_accept_without_sources_is_silent_and_with_sources_stands(self):
        (first, second, _r), prompts = self.vote("", {"UMWAYI_RESEARCH": "0"})
        self.assertEqual(first.verdict, "accept")  # the fault today
        (first, second, _r), prompts = self.vote("", {"UMWAYI_RESEARCH": "1"}, " one")
        self.assertIsNone(first)
        self.assertIsNone(second)
        store(self.root)
        (first, second, _r), prompts = self.vote("Sources: R-0001", {"UMWAYI_RESEARCH": "1"}, " two")
        self.assertEqual((first.verdict, second.verdict), ("accept", "accept"))
        self.assertIn("R-0001", prompts[0])


class Plan(unittest.TestCase):
    def test_plan_accepts_the_sources_key_only_as_text(self):
        from umwayi import goalpacket as gp
        task = {"goal": "Write the one thing that the plan asks for here.", "context": [], "checks": ["Run the test and see it pass fully."],
                "size": 30, "files": ["tests/test_x.py"]}
        for ok, obj in ((True, {"tasks": [task], "sources": "Sources: R-0001"}), (False, {"tasks": [task], "sources": 5}),
                        (False, {"tasks": [task], "other": "x"})):
            try:
                gp.parse_plan(json.dumps(obj).encode("utf-8"))
                got = True
            except gp.PlanError as err:
                got = err.word != "field"
            self.assertEqual(got, ok, obj)

    def test_research_word_refuses_a_plan_without_sources(self):
        from types import SimpleNamespace
        from umwayi import goalrun
        with tempfile.TemporaryDirectory() as tmp:
            store(Path(tmp))
            me = SimpleNamespace(root=Path(tmp), g={"text": TOPIC}, env=SimpleNamespace(when=lambda: TODAY), goal="G-1", packets=["x"],
                                 say=lambda _l: None)
            me.research_topic = lambda: goalrun._Run.research_topic(me)
            me.ensure_research = lambda: None  # G-0658: the collection has its own tests (test_g0658_research_plan)
            with mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "1"}):
                word = goalrun._PlanRun.research_word(me, json.dumps({"tasks": []}))
                self.assertEqual((word, me.refused_shape["rule"], me.packets), ("no_research", "no_research", None))
                me.packets = ["x"]
                self.assertIsNone(goalrun._PlanRun.research_word(me, json.dumps({"tasks": [], "sources": "Sources: R-0001"})))
            with mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "0"}):
                self.assertIsNone(goalrun._PlanRun.research_word(me, json.dumps({"tasks": []})))


class Rules(unittest.TestCase):
    def test_no_network_import_in_umwayi_research(self):
        tree = ast.parse(Path("umwayi/research.py").read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        self.assertFalse(names & {"socket", "ssl", "urllib", "http", "requests", "subprocess", "deploy"})


if __name__ == "__main__":
    unittest.main()
