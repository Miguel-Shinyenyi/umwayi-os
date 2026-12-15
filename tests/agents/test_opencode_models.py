"""The owner, 2026-12-12: "have it change across the free multiple models when one is used up".

An OpenCode agent may name further models (`models:` in agents.yaml). A model that answers a prompt with a usage limit
error is written down for the day in the root's state folder, and the run is done again with the next one. The run
tests start `python -m umwayi agent run o` as a real child process with the fake `opencode acp`.
"""

import json
import tempfile
import unittest
from pathlib import Path

from umwayi import acp, agents, kill, modelturn

from tests.agents.test_agents_opencode_file import oc
from tests.agents.test_agents_opencode_run import RunCase

A, B, C = "ollama/m", "ollama/second", "ollama/third"



class TheErrorTests(unittest.TestCase):
    def test_only_a_usage_limit_error_counts_as_used_up(self):
        yes = ({"error": {"code": -32603, "message": "Free usage limit reached. Connect a provider."}},
               {"error": {"code": 1, "message": "Internal error", "data": {"details": "Rate limit exceeded"}}},
               {"error": {"code": 1, "message": "quota exceeded"}})
        no = ({"error": {"code": -32603, "message": "Internal error"}}, {"error": "usage limit"}, {"result": {}},
              {"error": {"code": 1, "message": None}})
        self.assertTrue(all(acp._is_limit_error(m) for m in yes))
        self.assertFalse(any(acp._is_limit_error(m) for m in no))


class TheExcludeLineTests(unittest.TestCase):
    """The one line umwayi adds to info/exclude leaves every byte that was there before as it was."""

    LINE = ("/" + modelturn.NOTES_FILE).encode("ascii")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        (self.work / ".git").mkdir()
        self.exclude = self.work / ".git" / "info" / "exclude"

    def update(self, before: bytes) -> bytes:
        self.exclude.parent.mkdir(exist_ok=True)
        self.exclude.write_bytes(before)
        modelturn._exclude_notes(str(self.work))
        return self.exclude.read_bytes()

    def test_other_lines_stay_byte_identical(self):
        for before in (b"# mine\n*.log\n\n  spaced  \n", b"*.log\r\nbuild/\r\n", b"one\r\ntwo\nthree\r",
                       b"caf\xe9/\n\xff\xfe\n", "café/\n".encode("utf-8")):
            with self.subTest(before=before):
                self.assertEqual(self.update(before), before + (b"" if before.endswith(b"\n") else b"\n")
                                 + self.LINE + b"\n")

    def test_a_last_line_with_no_newline_is_kept_as_its_own_line(self):
        self.assertEqual(self.update(b"*.log"), b"*.log\n" + self.LINE + b"\n")

    def test_an_empty_file_gains_only_the_notes_line(self):
        self.assertEqual(self.update(b""), self.LINE + b"\n")

    def test_a_missing_file_gains_only_the_notes_line(self):
        modelturn._exclude_notes(str(self.work))  # neither info/ nor exclude exists yet
        self.assertEqual(self.exclude.read_bytes(), self.LINE + b"\n")

    def test_repeated_updates_add_the_line_once(self):
        for before in (b"", b"*.log", b"*.log\r\n", b"caf\xe9\n", b"a\r\n" + self.LINE + b"\r\nb\r\n",
                       self.LINE):
            with self.subTest(before=before):
                first = self.update(before)
                modelturn._exclude_notes(str(self.work))
                modelturn._exclude_notes(str(self.work))
                self.assertEqual(self.exclude.read_bytes(), first)
                self.assertEqual(first.splitlines().count(self.LINE), 1)


class TheFileAndTheTurnTests(RunCase):
    def models(self, *more):
        self.write_agents(oc(provider="ollama", model=A, workdir=str(self.deep),
                             extra="    models:\n" + "".join(f"      - {m}\n" for m in more)))

    def used_up(self):
        path = self.root / kill.STATE_DIR / modelturn.MODELS_USED_UP
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def test_the_models_key_is_checked(self):
        self.models(B, C)
        [agent] = agents.load(self.root)
        self.assertEqual((agent.model, agent.models), (A, (B, C)))
        for bad in ((A,), (B, B), ("other/x",), ("no-slash",)):
            self.models(*bad)
            with self.assertRaises(Exception):
                agents.load(self.root)

    def test_the_model_in_use_is_the_first_one_not_used_up_today(self):
        self.models(B, C)
        [agent] = agents.load(self.root)
        (self.root / kill.STATE_DIR).mkdir(exist_ok=True)
        self.assertEqual(modelturn.model_now(self.root, agent, "2026-12-12"), A)
        self.assertTrue(modelturn.mark_used_up(self.root, agent, A, "2026-12-12"))
        self.assertEqual(modelturn.model_now(self.root, agent, "2026-12-12"), B)
        self.assertEqual(modelturn.model_now(self.root, agent, "2026-12-13"), A)  # a new day: the first one again
        modelturn.mark_used_up(self.root, agent, B, "2026-12-12")
        modelturn.mark_used_up(self.root, agent, C, "2026-12-12")
        self.assertEqual(modelturn.model_now(self.root, agent, "2026-12-12"), A)  # every one used up: the first again
        (self.root / kill.STATE_DIR / modelturn.MODELS_USED_UP).write_text("not json", encoding="utf-8")
        self.assertEqual(modelturn.model_now(self.root, agent, "2026-12-12"), A)  # an unreadable file changes nothing

    def test_a_used_up_model_is_written_down_and_the_run_is_done_again_with_the_next_one(self):
        self.models(B, C)
        r = self.run_run("Vote.", acp_spec={"limit_models": [A], "turns": [[{"chunk": "UMWAYI-VERDICT n {}"}]]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"the model {A} is used up for today. The run is done again with {B}.", r.stdout)
        self.assertIn("UMWAYI-VERDICT n {}", r.stdout)
        self.assertEqual(list(self.used_up()["o"]), [A])
        self.assertEqual(len(self.prompts()), 2)               # one refused by the limit, one answered
        first, second = (q["params"]["prompt"][0]["text"] for q in self.prompts())
        self.assertEqual(first, "Vote.")
        # the owner, 2026-12-12: the model that takes over is told where to continue from
        self.assertIn("Handover note from umwayi", second)
        self.assertIn(f"Another model ({A}) began this very task", second)
        self.assertTrue(second.endswith("The task:\n\nVote."))
        kept = (self.root / kill.STATE_DIR / modelturn.HANDOVER_DIR / "o.md").read_text(encoding="utf-8")
        self.assertIn(f"Another model ({A})", kept)
        self.assertIn("a handover note for the next model is in", r.stdout)
        r = self.run_run("Vote.", acp_spec={"limit_models": [A], "turns": [[{"chunk": "second run"}]]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("is used up", r.stdout)                # the next run starts on the second model at once
        self.assert_agent_gone()

    def test_the_handover_note_names_what_is_changed_and_the_notes_the_stopped_model_kept(self):
        import subprocess
        from unittest import mock
        work = self.tmp / "tree"
        work.mkdir()
        subprocess.run(["git", "-C", str(work), "init", "-q"], check=True, capture_output=True)
        agent = agents.Agent("o", "opencode", "opencode", "acp", str(work), provider="ollama", model=A, models=(B,))
        # a folder that is not a task's worktree of the root is not listed: only the fixed git command of goalgit is used
        note = modelturn.handover_note(self.root, agent, A, "2026-12-12")
        self.assertIn("no change that is not committed", note)
        self.assertIn("kept no notes", note)
        (work / modelturn.NOTES_FILE).write_text("Done: the parser. Next: its test.\n", encoding="utf-8")
        with mock.patch.object(modelturn, "_changed_in", lambda root, folder: "?? a.py\n M b.py"):
            note = modelturn.handover_note(self.root, agent, A, "2026-12-12")
        self.assertIn("?? a.py\n M b.py", note)
        self.assertIn("Done: the parser. Next: its test.", note)
        self.assertIn(f"Another model ({A}) began this very task", note)
        modelturn._exclude_notes(str(work))
        modelturn._exclude_notes(str(work))                  # a second call adds no second line
        exclude = (work / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertEqual(exclude.count("/" + modelturn.NOTES_FILE), 1)
        shown = subprocess.run(["git", "-C", str(work), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertNotIn(modelturn.NOTES_FILE, shown)        # the notes file is kept out of git
        modelturn._exclude_notes(str(self.tmp))              # not a git tree: nothing happens

    def test_when_every_model_is_used_up_the_run_fails_once_for_each_and_says_so(self):
        self.models(B)
        r = self.run_run("Vote.", acp_spec={"limit_models": [A, B]})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("no further model is left for today", r.stdout + r.stderr)
        self.assertEqual(sorted(self.used_up()["o"]), [A, B])
        self.assertEqual(len(self.prompts()), 2)

    def test_a_run_is_refused_before_it_starts_when_every_model_is_used_up_today(self):
        import datetime
        self.models(B)
        [agent] = agents.load(self.root)
        today = datetime.date.today().isoformat()
        (self.root / kill.STATE_DIR).mkdir(exist_ok=True)
        self.assertTrue(modelturn.mark_used_up(self.root, agent, A, today))
        self.assertTrue(modelturn.mark_used_up(self.root, agent, B, today))
        before = [e for e in self.entries() if e.source == "umwayi budget" and "Reserved run" in e.added]
        r = self.run_run("Vote.", acp_spec={"turns": [[{"chunk": "never"}]]})
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.prompts(), [])
        after = [e for e in self.entries() if e.source == "umwayi budget" and "Reserved run" in e.added]
        self.assertEqual(after, before)
        self.assertNotIn("100 UU", "\n".join(e.added for e in after[len(before):]))
        lines = [ln for ln in (r.stdout + r.stderr).splitlines() if "o" in ln and modelturn.ALL_USED_UP in ln]
        self.assertTrue(lines, r.stdout + r.stderr)
        self.assertNotIn(" ", modelturn.ALL_USED_UP)

    def test_a_run_on_the_next_day_is_not_refused_and_uses_the_first_model(self):
        import datetime
        self.models(B)
        [agent] = agents.load(self.root)
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        (self.root / kill.STATE_DIR).mkdir(exist_ok=True)
        self.assertTrue(modelturn.mark_used_up(self.root, agent, A, yesterday))
        self.assertTrue(modelturn.mark_used_up(self.root, agent, B, yesterday))
        self.assertFalse(modelturn.all_used_up(self.root, agent, datetime.date.today().isoformat()))
        r = self.run_run("Vote.", acp_spec={"turns": [[{"chunk": "next day"}]]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.prompts()), 1)
        self.assertEqual(json.loads(self.start_record()["config_content"])["model"], A)

    def test_a_run_is_not_refused_when_the_file_is_unreadable_or_one_model_is_free(self):
        import datetime
        self.models(B)
        [agent] = agents.load(self.root)
        today = datetime.date.today().isoformat()
        (self.root / kill.STATE_DIR).mkdir(exist_ok=True)
        self.assertTrue(modelturn.mark_used_up(self.root, agent, A, today))
        r = self.run_run("Vote.", acp_spec={"turns": [[{"chunk": "second"}]]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.prompts()), 1)
        self.assertNotIn(modelturn.ALL_USED_UP, r.stdout + r.stderr)
        self.setUp()
        self.models(B)
        (self.root / kill.STATE_DIR).mkdir(exist_ok=True)
        (self.root / kill.STATE_DIR / modelturn.MODELS_USED_UP).write_text("not json", encoding="utf-8")
        r = self.run_run("Vote.", acp_spec={"turns": [[{"chunk": "readable"}]]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.prompts()), 1)
        self.assertNotIn(modelturn.ALL_USED_UP, r.stdout + r.stderr)

    def test_an_agent_with_no_further_models_fails_as_before_and_names_the_limit(self):
        self.write_agent(model=A)
        r = self.run_run("Vote.", acp_spec={"limit_models": [A]})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("usage limit is reached", r.stdout + r.stderr)
        self.assertEqual(self.used_up(), {})
        self.assertEqual(len(self.prompts()), 1)

    def test_another_error_is_not_taken_for_a_used_up_model(self):
        self.models(B)
        r = self.run_run("Vote.", acp_spec={"auth_required": "prompt"})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.used_up(), {})


class TheSwitchLogTests(unittest.TestCase):
    """Each model switch is one logbook entry with the run id and both model names only."""

    def make_root(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / kill.STATE_DIR).mkdir()
        return root

    def agent(self):
        return agents.Agent("o", "opencode", "opencode", "acp", str(Path.cwd()),
                            provider="ollama", model=A, models=(B, C))

    def seed_run(self, root, run, day):
        from umwayi import budget, logbook
        logbook.append(root, logbook.Entry(day, "umwayi budget",
                                            budget.reserve_text(run, "o", "opencode", 1000000),
                                            "the limits fit for the test",
                                            "Nothing is spent until the agent runs."))

    def switches(self, root):
        from umwayi import logbook
        return [e for e in logbook.read_checked(root)
                if e.source == "umwayi agent run" and "model switch" in e.added]

    def test_a_switch_entry_names_the_run_and_both_models_only(self):
        from umwayi import logbook
        root, day, run = self.make_root(), "2026-12-12", "a" * 16
        self.seed_run(root, run, day)
        self.assertTrue(modelturn.mark_used_up(root, self.agent(), A, day))
        [entry] = self.switches(root)
        self.assertRegex(entry.added, r"run [0-9a-f]{16}")
        self.assertIn(run, entry.added)
        self.assertIn(A, entry.added)
        self.assertIn(B, entry.added)
        whole = entry.added + "\n" + entry.checked + "\n" + entry.not_done
        self.assertNotIn("Vote.", whole)
        self.assertNotIn("Handover note", whole)
        self.assertNotIn("handover", whole)

    def test_a_second_switch_appends_a_second_entry(self):
        root, day = self.make_root(), "2026-12-12"
        self.seed_run(root, "a" * 16, day)
        agent = self.agent()
        self.assertTrue(modelturn.mark_used_up(root, agent, A, day))
        self.seed_run(root, "b" * 16, day)
        self.assertTrue(modelturn.mark_used_up(root, agent, B, day))
        entries = self.switches(root)
        self.assertEqual(len(entries), 2)
        self.assertIn(A, entries[0].added)
        self.assertIn(B, entries[0].added)
        self.assertIn(B, entries[1].added)
        self.assertIn(C, entries[1].added)

    def test_the_return_to_the_first_model_is_logged_as_a_switch(self):
        """The reject of pull request 426: the story names the fall back to the first model, once every listed model is
        used up for the day, as the switch that stayed silent. It is one more entry, from the last model to the first."""
        root, day = self.make_root(), "2026-12-12"
        self.seed_run(root, "a" * 16, day)
        agent = self.agent()
        for model in (A, B, C):
            self.assertTrue(modelturn.mark_used_up(root, agent, model, day))
        self.assertEqual(modelturn.model_now(root, agent, day), A)
        entries = self.switches(root)
        self.assertEqual(len(entries), 3)
        self.assertIn(f"model switch from {C} to {A} ", entries[2].added)
        self.assertIn(f"model switch from {B} to {C} ", entries[1].added)

    def test_two_switches_under_one_run_id_are_two_entries(self):
        """The tester's doubt on this task: the second switch was only tested after a new run id was written."""
        root, day, run = self.make_root(), "2026-12-12", "a" * 16
        self.seed_run(root, run, day)
        agent = self.agent()
        self.assertTrue(modelturn.mark_used_up(root, agent, A, day))
        self.assertTrue(modelturn.mark_used_up(root, agent, B, day))
        entries = self.switches(root)
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(f"(run {run})" in e.added for e in entries), [e.added for e in entries])

    def test_a_mark_that_changes_no_model_writes_no_entry(self):
        root, day = self.make_root(), "2026-12-12"
        self.seed_run(root, "a" * 16, day)
        self.assertTrue(modelturn.mark_used_up(root, self.agent(), B, day))  # B is not the working model: A stays
        self.assertEqual(self.switches(root), [])


if __name__ == "__main__":
    unittest.main()
