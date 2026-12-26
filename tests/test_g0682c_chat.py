"""G-0682c: the web chat goes through research, a three member vote and the user's agree. Fakes only: no network, no helper.

Pins: nothing is saved before `agree`; every member must carry a `Sources:` line; the research topic is fixed, never the user's
words; main-goal.md is backed up before it is replaced; a project with code is absorbed with one fixed line."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from deploy import accountwire, chatwire, maingoal
from umwayi import accountchat as chat
from umwayi import accounts, research
from umwayi import accountprojects as projects

NOW_S = 1_800_000_000
TODAY = chatwire._today(NOW_S)
GOAL = ("# Main goal\n\nA small clinic booking site.\n\n## Where this ends\n\n- Patients can book a visit.\n\n## Booking\n\n"
        "Booking pages.\n\n## Current module\n\nBooking\n\n## Context\n\nNotes.\n")
VIEW = {"feasible": "yes", "why": "It can be built.", "change": [], "ask": []}
USER_WORDS = "Please build my zebra clinic secret plan"


class Fake:
    """The helper path. A lead prompt carries UMWAYI-GOAL NONCE, a vote prompt carries three panel members and Nonce: N."""

    def __init__(self, goal=GOAL, views=None, sources=True, vote_sources=None):
        self.calls, self.goal, self.sources = [], goal, sources
        self.views = views or {}
        self.vote_sources = vote_sources if vote_sources is not None else {}

    def __call__(self, agent, prompt):
        self.calls.append((agent, prompt))
        if "one of three panel members" in prompt:
            n = re.search(r"Nonce: (\w+)", prompt).group(1)
            view = self.views.get(agent, VIEW)
            body = "Fine.\n" + ("Sources: R-0001\n" if self.vote_sources.get(agent, True) else "")
            return body + "%s %s %s" % (maingoal.VIEW_TAG, n, json.dumps(view))
        n = re.search(r"UMWAYI-GOAL (\w+)", prompt).group(1)
        text = "Here is a goal.\n" + ("Sources: R-0001\n" if self.sources else "")
        return text + ("UMWAYI-GOAL %s\n%s" % (n, self.goal) if self.goal else "")

    def votes(self):
        return [a for a, p in self.calls if "one of three panel members" in p]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0682c-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root"
        self.work = Path(tmp.name) / "work"
        self.root.mkdir()
        self.work.mkdir()
        research.append(self.root, chatwire.TOPIC, "https://example.org/elicit", "Confirm requirements with the user before a spec.",
                        "test", TODAY)

    def reply(self, fake, agents=("a", "b", "c"), may_read=lambda n: True, **kw):
        kw.setdefault("search_agents", ("s1",))
        return chatwire.make_chat_reply(fake, self.root, agents, may_read, clock=lambda: NOW_S, nonce=iter("n%d" % i for i in range(99)).__next__,
                                        environ={}, **kw)

    def say(self, fn, text, **ctx):
        context = {"project": "P", "goal": None, "outline": {}, "blocked_agents": [], "work_root": str(self.work),
                   "recent": [{"role": "user", "text": text}]}
        context.update(ctx)
        return fn(context)


class Flow(Base):
    def test_a_goal_waits_for_the_vote_and_the_users_agree(self):
        fake = Fake()
        fn = self.reply(fake)
        out = self.say(fn, USER_WORDS)
        self.assertIsNone(out["goal"])  # never saved by the proposal
        self.assertIn("The panel's verdict: yes. Type agree", out["text"])
        self.assertEqual(sorted(fake.votes()), ["a", "b", "c"])
        self.assertFalse((self.work / "main-goal.md").exists())
        n = len(fake.calls)
        done = self.say(fn, "Agree.")
        self.assertEqual(len(fake.calls), n)  # no helper and no user text on the agree turn
        self.assertEqual(done["goal"], GOAL.strip())
        written = (self.work / "main-goal.md").read_text(encoding="utf-8")
        self.assertIn("Agreed between the owner and the panel on " + TODAY, written)
        self.assertIn("The user typed agree in the chat", written)
        self.assertIsNone(chatwire.held(self.work, NOW_S))
        self.assertEqual(self.say(fn, "agree")["text"], chatwire.AGREE_NONE_LINE)  # one agree, one write

    def test_no_verdict_holds_nothing(self):
        no = {"feasible": "no", "why": "Too big.", "change": [], "ask": []}
        fn = self.reply(Fake(views={"b": no, "c": no}))
        out = self.say(fn, "x")
        self.assertIn(chatwire.NO_VERDICT_LINE, out["text"])
        self.assertIsNone(out["goal"])
        self.assertEqual(self.say(fn, "agree")["text"], chatwire.AGREE_NONE_LINE)
        self.assertFalse((self.work / "main-goal.md").exists())

    def test_a_member_with_no_sources_is_missing_and_there_is_no_verdict(self):
        fn = self.reply(Fake(vote_sources={"c": False}))
        out = self.say(fn, "x")
        self.assertIn("c: not accepted: no research", out["text"])
        self.assertIn(chatwire.NO_VERDICT_LINE, out["text"])
        self.assertIsNone(chatwire.held(self.work, NOW_S))

    def test_a_lead_with_no_sources_is_refused_and_nobody_votes(self):
        fake = Fake(sources=False)
        out = self.say(self.reply(fake), "x")
        self.assertEqual(out, {"text": research.LINE_NO_RESEARCH, "goal": None})
        self.assertEqual(fake.votes(), [])

    def test_a_goal_not_in_the_shape_of_a_main_goal_is_not_put_to_the_vote(self):
        fake = Fake(goal="Just build me a site.")
        out = self.say(self.reply(fake), "x")
        self.assertIn(chatwire.SHAPE_LINE, out["text"])
        self.assertEqual(fake.votes(), [])

    def test_fewer_than_three_helpers_answer_but_propose_nothing(self):
        fake = Fake()
        out = self.say(self.reply(fake, agents=("a", "b")), "x")
        self.assertIn(chatwire.NEED_THREE_LINE % 2, out["text"])
        self.assertIsNone(out["goal"])
        self.assertEqual(fake.votes(), [])

    def test_the_data_rule_and_the_block_list_still_apply(self):
        fake = Fake()
        self.assertEqual(self.say(self.reply(fake, may_read=lambda n: False), "x")["text"], accountwire.NO_SAFE_HELPER_LINE)
        self.assertEqual(self.say(self.reply(fake), "x", blocked_agents=None)["text"], accountwire.ALL_BLOCKED_LINE)
        self.assertEqual(self.say(self.reply(fake), "x", blocked_agents=["a", "b", "c"])["text"], accountwire.ALL_BLOCKED_LINE)
        self.assertEqual(fake.calls, [])
        out = self.say(self.reply(fake), "x", blocked_agents=["a"])  # the lead is the first helper not blocked
        self.assertEqual(fake.calls[0][0], "b")
        self.assertIsNone(out["goal"])

    def test_an_old_proposal_cannot_be_agreed(self):
        fn = self.reply(Fake())
        self.say(fn, "x")
        self.assertIsNone(chatwire.held(self.work, NOW_S + chatwire.PROPOSAL_TTL_S + 5))
        rec = json.loads((self.work / chatwire.PROPOSAL).read_text())
        rec["goal"] += "\nChanged."  # a changed goal no longer matches its hash
        (self.work / chatwire.PROPOSAL).write_text(json.dumps(rec))
        self.assertIsNone(chatwire.held(self.work, NOW_S))
        self.assertEqual(self.say(fn, "agree")["text"], chatwire.AGREE_NONE_LINE)

    def test_an_existing_main_goal_is_backed_up_before_it_is_replaced(self):
        (self.work / "main-goal.md").write_text("OLD GOAL\n", encoding="utf-8")
        fn = self.reply(Fake())
        self.say(fn, "x")
        self.assertEqual((self.work / "main-goal.md").read_text(), "OLD GOAL\n")  # the proposal alone changes nothing
        self.assertEqual(self.say(fn, "agree")["goal"], GOAL.strip())
        self.assertIn("Booking", (self.work / "main-goal.md").read_text())
        olds = list(self.work.glob(".umwayi/**/old/main-goal.md")) + list(self.work.glob("**/old/main-goal.md"))
        self.assertTrue(olds)
        self.assertEqual(olds[0].read_text(), "OLD GOAL\n")

    def test_a_linked_main_goal_is_never_written(self):
        elsewhere = self.work.parent / "elsewhere.md"
        elsewhere.write_text("keep\n")
        (self.work / "main-goal.md").symlink_to(elsewhere)
        fn = self.reply(Fake())
        self.say(fn, "x")
        out = self.say(fn, "agree")
        self.assertIsNone(out["goal"])
        self.assertIn("Nothing was saved", out["text"])
        self.assertEqual(elsewhere.read_text(), "keep\n")


class Privacy(Base):
    def test_the_search_query_is_the_fixed_topic_never_the_users_words(self):
        other = Path(self.root.parent) / "root2"
        other.mkdir()
        queries, runs = [], []
        fake = Fake()
        fn = chatwire.make_chat_reply(fake, other, ("a", "b", "c"), lambda n: True, clock=lambda: NOW_S, environ={},
                                      search=lambda q: queries.append(q) or [{"url": "https://example.org/x", "excerpt": "Confirm first."}],
                                      run=lambda r, n, p: runs.append(p) or "", search_agents=("s1",))
        self.say(fn, USER_WORDS)
        self.assertEqual(queries, [chatwire.TOPIC])
        self.assertFalse(any("zebra" in p for p in runs))
        self.assertFalse(any("zebra" in q for q in queries))
        self.assertTrue(any("zebra" in p for _a, p in fake.calls))  # only the project's own helpers see it


class Absorb(Base):
    def test_a_project_with_code_is_absorbed_with_one_fixed_line_and_the_draft_is_voted(self):
        (self.work / "README.md").write_text("# Clinic\n\nA booking site.\n", encoding="utf-8")
        (self.work / "app.py").write_text("print('x')\n", encoding="utf-8")
        fake = Fake(goal=None)
        fn = self.reply(fake, build=lambda base: {"areas": [{"area": "app", "files": [{"path": "app.py", "lines": 1}]}]})
        out = self.say(fn, "Take over this project.")
        self.assertTrue(out["text"].startswith(chatwire.ABSORB_LINE))
        self.assertTrue((self.work / ".umwayi" / "absorbed.json").is_file())
        self.assertTrue((self.work / maingoal.DRAFT_FILE).is_file())
        self.assertEqual(len(fake.votes()), 3)
        self.assertIn("Type agree", out["text"])
        again = self.say(fn, "Anything else?")  # absorbed once: the draft is there, so no second absorb
        self.assertNotIn(chatwire.ABSORB_LINE, again["text"])
        self.assertIn("Refactor", self.say(fn, "agree") and (self.work / "main-goal.md").read_text())

    def test_an_empty_folder_is_not_absorbed(self):
        out = self.say(self.reply(Fake(goal=None)), "Hello")
        self.assertNotIn(chatwire.ABSORB_LINE, out["text"])
        self.assertFalse((self.work / ".umwayi").exists())


class EndToEnd(unittest.TestCase):
    def test_accountchat_send_saves_the_goal_only_after_agree(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0682c-e2e-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        panel_root = root / "panel"
        panel_root.mkdir()
        research.append(panel_root, chatwire.TOPIC, "https://example.org/elicit", "Confirm first.", "test", TODAY)
        store = accounts.FileStore.open(root / "store")
        user = accounts.create_user(store, "a@example.test", "A", ["owner@example.test"], 1700000000)
        pid = projects.create_project(store, user, "Clinic", 1700000000)["id"]
        fn = chatwire.make_chat_reply(Fake(), panel_root, ("a", "b", "c"), lambda n: True, clock=lambda: NOW_S, environ={},
                                      search_agents=("s1",))
        chat.send(store, user, pid, USER_WORDS, 1700000001, fn)
        self.assertIsNone(projects.current_goal(store, user, pid, 1700000002))
        last = chat.send(store, user, pid, "agree", 1700000003, fn)
        self.assertEqual(last["goal_version"], 1)
        self.assertEqual(projects.current_goal(store, user, pid, 1700000004)["text"], GOAL.strip())
        work = Path(projects.project_root(store, user, pid))
        self.assertTrue((work / "main-goal.md").is_file())


RECORD = {"areas": [{"area": "core", "files": [
    {"path": "src/big.py", "lang": "py", "lines": 900, "tests_total": 0},
    {"path": "src/mid.py", "lang": "py", "lines": 450, "tests_total": 3},
    {"path": "src/small.py", "lang": "py", "lines": 30},
    {"path": "src/tiny.py", "lang": "py", "lines": 10},
    {"path": "tests/test_big.py", "lang": "py", "lines": 500},
    {"path": "web/app.js", "lang": "js", "lines": 60, "tests": ["a"]},
    {"path": "notes.md", "lang": "md", "lines": 999},
    {"path": 5, "lang": "py", "lines": 999}]}]}


class AbsorbToday(unittest.TestCase):
    """G-0682c (ledger F-6): characterize deploy/absorb.py as it is today, before anything is refactored. These pin behavior."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0682c-abs-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_candidates_sieve(self):
        from deploy import absorb
        big, bare = absorb.candidates(RECORD)
        self.assertEqual(big, [("src/big.py", 900), ("tests/test_big.py", 500), ("src/mid.py", 450)])  # sorted by size, tests included
        self.assertEqual(bare, [("src/big.py", 900), ("src/small.py", 30)])  # a test file, a file with tests, under 20 lines, a non code file, a bad path: out
        self.assertEqual(absorb.candidates({"areas": "x"}), ([], []))
        self.assertEqual(absorb.candidates(None), ([], []))

    def test_draft_text_shape(self):
        from deploy import absorb
        text = absorb.draft_text(self.root, RECORD, "2026-12-25")
        self.assertTrue(text.startswith("# Main goal\n"))
        self.assertEqual(maingoal.current_module(text), "Refactor")  # the Refactor module is first and current
        self.assertIn("- big: src/big.py (900 lines)", text)
        self.assertIn("- no test found: src/small.py (30 lines)", text)
        self.assertIn("Taken in on 2026-12-25: 8 tracked files.", text)
        self.assertIn("No README.md was found.", text)

    def test_due_reads_names_only(self):
        from deploy import absorb
        self.assertEqual(absorb.due(self.root), (False, ""))
        (self.root / "app.py").write_text("x = 1\n", encoding="utf-8")
        go, why = absorb.due(self.root)
        self.assertTrue(go)
        self.assertTrue(why)
        (self.root / maingoal.FILE).write_text("# Main goal\n", encoding="utf-8")
        self.assertEqual(absorb.due(self.root), (False, ""))  # a main goal that is there is never touched

    def test_absorb_writes_exactly_three_things_and_no_more(self):
        from deploy import absorb
        said = []
        result = absorb.absorb(self.root, today="2026-12-25", out=said.append, build=lambda base: RECORD)
        self.assertEqual((result["ok"], result["draft"], result["files"]), (True, True, 8))
        self.assertEqual(said, [result["line"]])
        found = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(found, [".umwayi/absorbed.json", ".umwayi/code-map.json", maingoal.DRAFT_FILE])
        self.assertEqual(json.loads((self.root / ".umwayi/absorbed.json").read_text()), {"files": 8, "made": "2026-12-25"})
        self.assertEqual(json.loads((self.root / ".umwayi/code-map.json").read_text()), RECORD)

    def test_a_second_absorb_keeps_the_draft_and_a_main_goal_is_never_written(self):
        from deploy import absorb
        absorb.absorb(self.root, today="2026-12-25", out=lambda _l: None, build=lambda base: RECORD)
        (self.root / maingoal.DRAFT_FILE).write_text("MY EDIT\n", encoding="utf-8")
        result = absorb.absorb(self.root, today="2026-12-26", out=lambda _l: None, build=lambda base: RECORD)
        self.assertEqual((result["ok"], result["draft"]), (True, False))
        self.assertEqual((self.root / maingoal.DRAFT_FILE).read_text(), "MY EDIT\n")
        self.assertFalse((self.root / maingoal.FILE).exists())

    def test_a_failed_build_writes_nothing(self):
        from deploy import absorb

        def boom(base):
            raise RuntimeError("secret detail")
        said = []
        result = absorb.absorb(self.root, today="2026-12-25", out=said.append, build=boom)
        self.assertFalse(result["ok"])
        self.assertNotIn("secret detail", said[0])  # one word of the fault, never its text
        self.assertEqual(list(self.root.rglob("*")), [])


class Page(unittest.TestCase):
    def test_the_agree_button_is_in_the_page_and_its_mark_is_the_verdict_line(self):
        ui = Path(__file__).resolve().parents[1] / "accounts-ui"
        html = (ui / "project.html").read_text(encoding="utf-8")
        js = (ui / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="chat-agree" hidden', html)
        mark = re.search(r'AGREE_MARK = "([^"]+)"', js).group(1)
        self.assertIn(mark, chatwire.VERDICT_LINE)  # the page and the reply agree on the words
        self.assertIn('{ text: "agree" }', js)  # the button sends the word through the same chat send


class Source(unittest.TestCase):
    def test_the_fixed_words_the_chat_says_have_no_em_dash_and_no_shadow_word(self):
        words = {n: v for n, v in vars(chatwire).items() if isinstance(v, str) and n.isupper()}
        self.assertTrue(words)
        for name, text in words.items():
            self.assertNotIn(chr(0x2014), text, name)
            self.assertNotIn("UMWAYI_" + "SHADOW", text, name)


if __name__ == "__main__":
    unittest.main()
