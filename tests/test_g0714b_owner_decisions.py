"""G-0714b: the owner decisions of 2026-12-27. Real functions, scratch roots, fake guides and judges, no network, no helper.
S1 Sources check (Q-1622): the proxy_body end comes before a Sources refusal; one in-try re-ask, only a second miss counts;
S2 the OpenCode plugin passes the hook's own deny text (Q-1623, Q-1492);
S3 an unparseable open question answer is asked once more with a new nonce, then `none` (Q-1624);
S4 an ask that ends on deadline_passed files one open question, keep the denial, and approves nothing (Q-1625);
S5 an owner file is written by the panel only after the owner's Yes row (Q-1626): merges, plans, amendments; a guard only PR gets a backup (Q-1454)."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import amendlane, amendvote, openqlane, panelstep
from tests.test_g0689b_partials import ON, Stop, TOPIC, fake_run
from umwayi import amend, goallog, goalrun, goalstate as gs, openq, panel, panelbackup, pinning, research, taskqueue

REPO = Path(__file__).resolve().parents[1]
TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")  # the real UTC date: a fixed date fails after a UTC midnight on the real logbook


class Scratch(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="g714b"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "rules.yaml").write_text("rules: []\n", encoding="utf-8")

    def shadow(self):
        (self.root / "main-goal.md").write_text("# Goal\n\n## Current module\n`Shadow mode`\n", encoding="utf-8")


def report_with(fake, tail, reader=None):
    res = NS(reader=reader or NS(tail=tail, out=[], err_tail=[]))
    with mock.patch.dict(os.environ, ON):
        goalrun._Run.check_builder_report(fake, res)
    return res


class SourcesReask(Scratch):
    """S1."""

    def stored(self):
        return research.append(self.root, TOPIC, "https://docs.example.org/widget", "a widget runner copies queues", "x", TODAY)

    def test_a_first_miss_sends_one_more_prompt_and_a_cited_id_passes(self):
        item = self.stored()
        fake, said, events = fake_run(self.root, today=TODAY)
        asked = []
        fake.start_role_again = lambda role, prompt: asked.append((role, prompt)) or NS(reader=NS(tail=["Sources: " + item["id"]]))
        fake.after_stop = fake.after_block = fake.after_exit = lambda *a, **k: None
        fake.source_reask = lambda ids: goalrun._Run.source_reask(fake, ids)
        report_with(fake, ["Research: none"])
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0][0], "builder")
        self.assertIn(item["id"], asked[0][1])  # the prompt names the stored research id
        self.assertEqual(events, [], "a re-ask that cites is no refusal")
        self.assertEqual(fake.__dict__["_cited"], (item["id"],))
        self.assertTrue(any(goalrun.SOURCE_REASK_OK in x for x in said if isinstance(x, str)), said)

    def test_only_a_second_miss_is_a_refusal_and_it_counts_once(self):
        self.stored()
        fake, said, events = fake_run(self.root, today=TODAY)
        asked = []
        fake.start_role_again = lambda role, prompt: asked.append(prompt) or NS(reader=NS(tail=["still nothing"]))
        fake.after_stop = fake.after_block = fake.after_exit = lambda *a, **k: None
        fake.source_reask = lambda ids: goalrun._Run.source_reask(fake, ids)
        with self.assertRaises(Stop) as e:
            report_with(fake, ["Research: none"])
        self.assertEqual(str(e.exception), "no_research_source")
        self.assertEqual(len(asked), 1, "one re-ask, never two")
        self.assertEqual(events, [(goallog.SOURCE_REFUSED_KIND, {"n": 1})])

    def test_the_refusal_bound_stays_and_a_task_past_it_gets_no_re_ask(self):
        self.stored()
        fake, said, events = fake_run(self.root, refused=goalrun.SOURCE_REFUSALS_MAX, today=TODAY)
        asked = []
        fake.start_role_again = lambda role, prompt: asked.append(prompt)
        report_with(fake, ["Research: none"])  # a note, no raise
        self.assertEqual(asked, [])
        self.assertEqual(events, [(goallog.SOURCE_NOTE_KIND, {"by": "umwayi"})])

    def test_a_proxy_body_end_comes_before_a_sources_failure(self):
        """E39-29: the first try ended on the proxy's refusal and the Sources check hid it."""
        self.stored()
        fake, said, events = fake_run(self.root, today=TODAY)
        asked = []
        fake.start_role_again = lambda role, prompt: asked.append(prompt)

        def proxy(role, res=None):
            if goalrun.proxy_body_line(getattr(res, "reader", None)):
                raise Stop(goalrun.PROXY_BODY_CAUSE)
        fake.end_on_proxy_body = proxy
        reader = NS(tail=["Bedrock proxy: the body is over the outer limit (status 413, 1323752 bytes, limit 512000 bytes)"], out=[], err_tail=[])
        with self.assertRaises(Stop) as e:
            report_with(fake, None, reader=reader)
        self.assertEqual(str(e.exception), "proxy_body")
        self.assertEqual(events, [], "no Sources refusal is counted for a proxy end")
        self.assertEqual(asked, [])

    def test_the_prompt_changes_no_file_and_names_the_ids(self):
        text = goalrun.source_reask_prompt("G-0001", "T-01", ["R-0001", "R-0002"])
        self.assertIn("R-0001, R-0002", text)
        self.assertIn("Do not change any file", text)
        self.assertIn("Sources:", text)


class PluginText(unittest.TestCase):
    """S2: the pin of tests/adapters/test_opencode_plugin.py is the hook's own text; this checks the source."""

    def test_the_plugin_throws_the_reason_of_the_hook_and_keeps_the_fixed_text_for_doubt(self):
        src = (REPO / "adapters" / "opencode" / "plugin" / "index.js").read_text(encoding="utf-8")
        self.assertIn("throw new Error(deniedText(got.reason))", src)
        self.assertIn("function reasonOf(", src)
        self.assertIn("const DENIED =", src)  # the fallback stays


class OpenqRetry(Scratch):
    """S3."""

    def setUp(self):
        super().setUp()
        from tests.test_g0712c_open_question_trigger import Case
        self.c = Case()
        self.c.root = self.root
        self.c.asked, self.c.lines, self.c.reply = [], [], ["Sorry, I think so.", "UMWAYI-OWNERQ NONCE none"]
        self.addCleanup(self.c.doCleanups)

    def test_a_bad_shape_is_asked_once_more_with_a_new_nonce_then_none(self):
        self.c.gap()
        got = self.c.run_lane()
        self.assertEqual(got, [])
        self.assertEqual(len(self.c.asked), 2)
        nonces = [re.search(r"UMWAYI-OWNERQ ([0-9a-f]+) ", p).group(1) for p in self.c.asked]
        self.assertEqual(len(set(nonces)), 2, "a new nonce for the second try")
        tried = json.loads((self.root / openq.DIR / openqlane.TRIED).read_text(encoding="utf-8"))
        self.assertEqual(sorted(tried.values()), ["none", "none"], tried)  # both tries are recorded
        self.assertEqual(len(tried), 2)
        self.assertTrue([x for x in self.c.lines if "asked once more" in x], self.c.lines)

    def test_a_bad_first_answer_and_a_good_second_one_files_the_question(self):
        self.c.gap()
        from tests.test_g0712c_open_question_trigger import answer
        self.c.reply = ["no shape", answer()]
        self.assertEqual(len(self.c.run_lane()), 1)
        self.assertEqual(len(self.c.asked), 2)

    def test_a_first_answer_none_is_not_asked_again(self):
        self.c.gap()
        self.c.reply = ["UMWAYI-OWNERQ NONCE none"]
        self.c.run_lane()
        self.assertEqual(len(self.c.asked), 1)


class AskEnded(Scratch):
    """S4."""

    def test_an_ask_that_ends_on_the_deadline_files_one_question_and_approves_nothing(self):
        taskqueue.add_row(self.root, "task", "seed row", "x", TODAY, True)
        row = openq.file_ask_ended(self.root, "G-M0001", "T-01", "deadline_passed", TODAY, environ={"UMWAYI_RESEARCH": "1"})
        self.assertIsNotNone(row)
        again = openq.file_ask_ended(self.root, "G-M0001", "T-01", "deadline_passed", TODAY, environ={"UMWAYI_RESEARCH": "1"})
        self.assertEqual(again.id, row.id, "one question for one ask")
        self.assertEqual(openq.count(self.root), 1)
        self.assertIn("Keep the denial", row.recommendation)
        self.assertEqual(openq.approved_files(self.root), (), "a filed question approves nothing")
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), "rules: []\n")
        self.assertTrue(research.load(self.root), "research is mandatory: a stored id backs the question")

    def test_the_denial_of_an_expired_ask_files_the_question(self):
        calls = []
        with mock.patch("umwayi.openq.file_ask_ended", lambda *a, **k: calls.append(a)), mock.patch.object(gs, "change_state"), \
                mock.patch.object(gs, "approval_denied_entry", return_value="e"), mock.patch.object(gs, "_dt", return_value="d"):
            (self.root / "queue.md").write_text("x", encoding="utf-8")
            gs._deny_task(self.root, "G-M0001", "T-01", {"deadline": 1, "row": "Q-0001"}, TODAY, 5)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][3], "deadline_passed")


class OwnerFileWrite(Scratch):
    """S5."""

    def agree(self, path="rules.yaml"):
        row, _ = openq.file_question(self.root, path, "a", "b", "Q-1234", "e", "w", "o", "r", "keep", [], TODAY, environ={"UMWAYI_RESEARCH": "0"})
        taskqueue.answer(self.root, row.id, "Yes", TODAY, revisit_if="none")
        return row

    def test_in_shadow_an_owner_file_needs_the_owner_row_and_other_paths_do_not(self):
        for p in ("rules.yaml", "agents.yaml", "main-goal.md", "queue.md", ".github/workflows/ci.yml", "deploy/projects.json"):
            self.assertEqual(panel.never_delegated([p], shadow=True), "owner_file", p)
            self.assertIsNone(panel.never_delegated([p], shadow=True, approved=(p,)), p)
        for p in ("umwayi/panel.py", "tools/x.py", "deploy/safety.py", "docs/a.md", ".env"):
            self.assertIsNone(panel.never_delegated([p], shadow=True), p)  # G-0631 stays for every path that is not an owner file
        self.assertIsNotNone(panel.never_delegated(["rules.yaml"]))  # outside shadow mode the list holds as before

    def test_an_owner_row_is_listed_used_and_closed(self):
        self.assertEqual(openq.approved_files(self.root), ())
        row = self.agree()
        self.assertEqual(openq.approved_files(self.root), ("rules.yaml",))
        self.assertEqual(openq.consume_files(self.root, ["rules.yaml", "docs/a.md"], TODAY, "used"), [row.id])
        self.assertEqual(openq.approved_files(self.root), (), "one Yes covers one write")

    def test_a_no_or_an_open_question_is_no_approval(self):
        row, _ = openq.file_question(self.root, "rules.yaml", "a", "b", "Q-1234", "e", "w", "o", "r", "keep", [], TODAY, environ={"UMWAYI_RESEARCH": "0"})
        self.assertEqual(openq.approved_files(self.root), ())
        taskqueue.answer(self.root, row.id, "No", TODAY, revisit_if="none")
        self.assertEqual(openq.approved_files(self.root), ())

    def test_a_merge_of_an_owner_file_stops_without_the_row_and_closes_it_after(self):
        self.shadow()
        self.assertEqual(panelstep._approved(self.root), ())
        self.assertEqual(panel.never_delegated(["rules.yaml"], shadow=panelbackup.shadow_on(self.root), approved=panelstep._approved(self.root)), "owner_file")
        self.agree()
        self.assertIsNone(panel.never_delegated(["rules.yaml"], shadow=True, approved=panelstep._approved(self.root)))
        lines = []
        panelstep._consume_owner_rows(self.root, ["rules.yaml"], 7, lines.append)
        self.assertEqual(panelstep._approved(self.root), ())
        self.assertTrue(lines and "pull request #7" in lines[0], lines)

    def test_a_guard_only_pull_request_gets_a_backup_and_is_not_blocked(self):
        """Q-1454: shadow mode, guard files only (panel.py, a tool, the safety file): not blocked, and the original is saved first."""
        self.shadow()
        for rel in ("umwayi/panel.py", "tools/x.py", "deploy/safety.py"):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text("old", encoding="utf-8")
        paths = ["umwayi/panel.py", "tools/x.py", "deploy/safety.py"]
        self.assertIsNone(panel.never_delegated(paths, shadow=True, approved=()))
        lines = []
        self.assertTrue(panelstep.shadow_backup(self.root, "pr", "pull request #3", paths, "merged by the panel vote", lines.append, clock=lambda: datetime(2026, 12, 27, 10)))
        listed = panelbackup.listing(self.root)
        self.assertEqual((len(listed), listed[0]["files"]), (1, 3))
        self.assertTrue(lines and "backup" in lines[0])


JUDGE = None


def accepts(root, name, prompt):
    nonce = re.search(r"UMWAYI-VERDICT ([0-9a-f]{8,64})", prompt).group(1)
    return f'UMWAYI-VERDICT {nonce} {{"verdict": "accept", "codes": ["ok"], "line": "Read only."}}'


class AmendNeedsOwner(Scratch):
    """S5 amend path: an accepted amendment of rules.yaml is not written until the owner says Yes."""

    def setUp(self):
        super().setUp()
        from tests.test_g0702b_unmatched_calls import ROOT_RULES
        (self.root / "rules.yaml").write_text(ROOT_RULES, encoding="utf-8")
        taskqueue.add(self.root, "task", "seed row", "x", TODAY)
        self.said = []
        self.aid = amend.propose_new_rule(self.root, "opencode", "tool_list", "none", "shadow", TODAY)["id"]  # a read only tool shape
        # the proposal needs evidence to be open: take it open by hand
        rec = amend._load(self.root, self.aid)
        rec.update({"status": amend.OPEN, "evidence": {"harms": 3, "tasks": 2, "failed_or_capped": 0, "by_task": {}}})
        amend._save(self.root, rec)

    def ensure(self, root, topic, today, out=print):
        research.append(root, topic, "https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/",
                        "If any of the controllers in either phase reject the request, the entire request is rejected immediately.", "t", today)

    def lane(self):
        roles = mock.Mock(judges=("judge-a", "judge-b"))
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=True), mock.patch("deploy.shadow.judges_for", return_value=roles), \
                mock.patch("deploy.shadow.platforms_of", return_value=["opencode", "claude-code", "muse"]), \
                mock.patch.object(amendvote, "_send", return_value=True):
            return amendlane.run(self.root, ["author", "judge-a", "judge-b"], today=TODAY, now=1000.0, out=self.said.append, ask=accepts, ensure=self.ensure)

    def test_the_rule_is_not_written_until_the_owner_says_yes(self):
        before = (self.root / "rules.yaml").read_bytes()
        self.lane()
        self.assertEqual(amend.list_all(self.root)[0][3], amend.ACCEPTED)
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before, "the rule is NOT written on the panel vote alone")
        self.assertEqual(openq.count(self.root), 1)
        self.assertTrue([x for x in self.said if "waits for the owner's Yes" in x], self.said)
        self.lane()  # again: still waiting, still one question
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)
        self.assertEqual(openq.count(self.root), 1)
        with self.assertRaises(amend.AmendError):
            amend.apply_in_shadow(self.root, self.aid, today=TODAY)
        qrow = openq.open_rows(self.root)[0]
        taskqueue.answer(self.root, qrow.id, "Yes", TODAY, revisit_if="none")
        self.lane()
        self.assertEqual(amend.list_all(self.root)[0][3], amend.APPLIED, self.said)
        self.assertNotEqual((self.root / "rules.yaml").read_bytes(), before)
        self.assertEqual(openq.approved_files(self.root), (), "the Yes row is closed by the write")


if __name__ == "__main__":
    unittest.main()
