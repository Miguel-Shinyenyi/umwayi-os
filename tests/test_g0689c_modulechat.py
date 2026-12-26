"""G-0689c (Q-1375): the module talk of a person at the terminal (`deploy/modulechat.py`).

Made up guide and scripted person: no network, no subprocess. What is shown: the guide suggests one module at a time, the person
agrees, edits or refuses each, the list is written core first with the headings `advance_module` follows, the old file is backed up
and read back first, nothing is written without a terminal, a suggestion with no stored research is refused, and the person's
answers never come from anywhere but `read_line`."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import maingoal, modulechat
from umwayi import research

WHEN = "2026-12-26"
GOAL = ("# Main goal\n\nA small shop.\n\n## Where this ends\n\nThe shop sells one item.\n\n## Context\n\nNothing else.\n")
OLD_MODULES = GOAL.replace("## Context", "## Old\n\nOld text.\n\n## Current module\n\nOld\n\n## Context")


def suggestion(name, body=("it holds the item list",), deps=()):
    return {"name": name, "body": list(body), "depends_on": list(deps)}


def guide(items, calls=None, sources=""):
    """A made up guide: one JSON suggestion per call, in order. `items` entries are dicts or the string 'done' or None (no tag)."""
    queue = list(items)

    def run(root, agent, prompt):
        if calls is not None:
            calls.append((agent, prompt))
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        item = queue.pop(0)
        if item is None:
            return "no tagged line"
        body = {"done": True, "why": "the modules cover it"} if item == "done" else item
        return (sources + "\n" if sources else "") + f"{modulechat.SUGGEST_TAG} {nonce} " + json.dumps(body)
    return run


def person(answers, asked=None):
    queue = list(answers)

    def read_line(prompt=""):
        if asked is not None:
            asked.append(prompt)
        if not queue:
            raise EOFError
        return queue.pop(0)
    return read_line


class Case(unittest.TestCase):
    ENV = {"UMWAYI_RESEARCH": "0"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0689c-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / maingoal.FILE
        self.file.write_text(GOAL, encoding="utf-8")
        self.out = []

    def talk(self, run, answers, text=None, tty=lambda: True, **kw):
        if text is not None:
            self.file.write_text(text, encoding="utf-8")
        nonces = iter(f"{i:04d}" for i in range(1, 100))
        return modulechat.talk(self.root, "guide", WHEN, run=run, read_line=person(answers), out=self.out.append, tty=tty,
                               nonce=lambda: next(nonces), environ=self.ENV, warm=lambda root, out: None, **kw)


class ConversationTests(Case):
    def test_a_person_agrees_edits_and_refuses_and_the_modules_are_written_core_first(self):
        calls = []
        run = guide([suggestion("Core"), suggestion("Shipping"), suggestion("Orders", deps=("Core",)), "done"], calls)
        ok = self.talk(run, ["agree", "no too early", "edit Orders and carts | carts hold items | orders rest on them", "agree"])
        self.assertTrue(ok, self.out)
        text = self.file.read_text(encoding="utf-8")
        self.assertEqual(maingoal.modules(text), ["Core", "Orders and carts"])
        self.assertIn("carts hold items", text)
        self.assertEqual(maingoal.current_module(text), "Core")  # the first in build order is the current module
        self.assertEqual(maingoal.module_order(text), ["Core", "Orders and carts"])
        self.assertIn("## Where this ends", text)  # the fixed parts stay
        self.assertIn("## Context", text)
        # the refused module and the person's reason reached the guide as data, one suggestion per call
        self.assertIn("Shipping: too early", calls[2][1])
        self.assertEqual(len(calls), 4)

    def test_a_remark_makes_the_guide_revise_and_the_person_sees_one_suggestion_at_a_time(self):
        calls = []
        run = guide([suggestion("Everything"), suggestion("Core"), "done"], calls)
        self.assertTrue(self.talk(run, ["split this smaller", "agree", "agree"]))
        self.assertIn("about Everything: split this smaller", calls[1][1])
        self.assertEqual(maingoal.modules(self.file.read_text(encoding="utf-8")), ["Core"])
        self.assertEqual(sum(1 for l in self.out if str(l).startswith("Suggestion: ")), 2)

    def test_the_old_file_is_backed_up_and_read_back_before_the_write(self):
        run = guide([suggestion("Core"), "done"])
        self.assertTrue(self.talk(run, ["agree", "agree"]))
        backups = list((self.root / ".umwayi" / "backup").glob("*-main-goal.md"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), GOAL)

    def test_a_backup_that_differs_refuses_and_leaves_the_file(self):
        run = guide([suggestion("Core"), "done"])
        with mock.patch.object(Path, "read_bytes", side_effect=[GOAL.encode(), b"other"]):
            self.assertFalse(self.talk(run, ["agree", "agree"]))
        self.assertEqual(self.file.read_text(encoding="utf-8"), GOAL)
        self.assertTrue(any("backup does not match" in str(l) for l in self.out))

    def test_stop_or_a_closed_input_writes_nothing(self):
        for answers in (["stop"], ["agree"], [""]):
            self.out.clear()
            self.assertFalse(self.talk(guide([suggestion("Core"), suggestion("More")]), answers))
            self.assertEqual(self.file.read_text(encoding="utf-8"), GOAL)

    def test_a_final_answer_other_than_agree_writes_nothing(self):
        self.assertFalse(self.talk(guide([suggestion("Core"), "done"]), ["agree", "not yet"]))
        self.assertEqual(self.file.read_text(encoding="utf-8"), GOAL)

    def test_a_bad_edit_asks_again_and_done_needs_a_module(self):
        run = guide([suggestion("Core"), "done"])
        self.assertTrue(self.talk(run, ["done", "edit Context | x", "edit | holds the list", "agree"]))
        text = self.file.read_text(encoding="utf-8")
        self.assertEqual(maingoal.modules(text), ["Core"])
        self.assertIn("holds the list", text)


class SafetyTests(Case):
    def test_without_a_terminal_nothing_starts_and_no_guide_runs(self):
        calls = []
        self.assertFalse(self.talk(guide([suggestion("Core")], calls), ["agree"], tty=lambda: False))
        self.assertEqual(calls, [])
        self.assertIn(modulechat.LINE_NOT_TTY, self.out)
        self.assertEqual(self.file.read_text(encoding="utf-8"), GOAL)

    def test_modules_already_there_need_replace_and_the_replace_keeps_the_fixed_parts(self):
        calls = []
        self.assertFalse(self.talk(guide([suggestion("Core")], calls), ["agree"], text=OLD_MODULES))
        self.assertEqual(calls, [])
        self.assertTrue(self.talk(guide([suggestion("Core"), "done"]), ["agree", "agree"], replace=True))
        text = self.file.read_text(encoding="utf-8")
        self.assertEqual(maingoal.modules(text), ["Core"])
        self.assertNotIn("Old text", text)

    def test_a_guide_that_gives_nothing_readable_twice_ends_the_talk(self):
        self.assertFalse(self.talk(guide([None, None]), []))
        self.assertEqual(self.file.read_text(encoding="utf-8"), GOAL)

    def test_a_name_that_is_a_fixed_part_or_taken_is_not_a_suggestion(self):
        for name in ("Context", "Current module", "# Core", "Agreed 2026-12-26"):
            self.assertIsNone(modulechat.parse_suggestion(
                f"{modulechat.SUGGEST_TAG} 0001 " + json.dumps(suggestion(name)), "0001"))
        self.assertIsNone(modulechat.parse_suggestion(
            f"{modulechat.SUGGEST_TAG} 0001 " + json.dumps(suggestion("core")), "0001", taken=["Core"]))

    def test_a_missing_main_goal_starts_nothing(self):
        self.file.unlink()
        calls = []
        self.assertFalse(self.talk(guide([suggestion("Core")], calls), ["agree"]))
        self.assertEqual(calls, [])


class ResearchTests(Case):
    ENV = {"UMWAYI_RESEARCH": "1"}

    def test_a_suggestion_with_no_sources_line_is_refused_and_a_cited_one_counts(self):
        topic = maingoal._research_topic(GOAL)
        research.append(self.root, topic, "https://example.org/decompose", "split work by what can be checked alone", "test", WHEN)
        calls = []
        run = guide([suggestion("Core"), suggestion("Core"), "done"], calls)
        self.assertFalse(self.talk(run, ["agree"]))  # no Sources line twice: no suggestion, nothing written
        self.assertEqual(self.file.read_text(encoding="utf-8"), GOAL)
        run = guide([suggestion("Core"), "done"], sources="Sources: R-0001")
        self.assertTrue(self.talk(run, ["agree", "agree"]))
        self.assertEqual(maingoal.modules(self.file.read_text(encoding="utf-8")), ["Core"])


class CommandTests(Case):
    def test_the_main_goal_command_routes_modules_and_checks_usage(self):
        self.assertEqual(maingoal.main(["modules", str(self.root)], out=self.out.append), 64)
        nonces = iter(f"{i:04d}" for i in range(1, 9))
        with mock.patch.dict("os.environ", {"UMWAYI_RESEARCH": "0"}):
            code = maingoal.main(["modules", str(self.root), "--guide", "guide"], out=self.out.append, today=WHEN,
                                 run=guide([suggestion("Core"), "done"]), read_line=person(["agree", "agree"]),
                                 tty=lambda: True, nonce=lambda: next(nonces), warm=lambda root, out: None)
        self.assertEqual(code, 0, self.out)
        self.assertEqual(maingoal.modules(self.file.read_text(encoding="utf-8")), ["Core"])


if __name__ == "__main__":
    unittest.main()
