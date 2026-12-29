"""G-0702b (e2e36 E36-01 and E36-32): a call that no rule matches becomes a counted panel vote on a new read only Yes rule, and one provider
rate limit gets one word.

Fakes only: a planted root with its own rules.yaml and logbook, fake judges, no helper, no network. The owner's rules.yaml of this repository
is never written (its bytes are compared at the end of the test that writes a rule)."""
import hashlib
from datetime import date
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from tests import owner_yes
from deploy import amendlane, amendvote
from umwayi import amend, goalrun as gr, refusalnote, rules, verdictwhy
from umwayi.rules import ASK, NO, YES

REPO = Path(__file__).resolve().parents[1]
TODAY = date.today().isoformat()  # n22: a Yes rule lapses 60 days after its day (amend.AUTO_REVIEW_DAYS), so the test day is the real day

ROOT_RULES = """rules:
  - id: oc-read
    title: OpenCode may read and search
    text: Reading files and searching for files or text is allowed.
    cause: Reading changes nothing.
    verdict: yes
    matchers:
      platform: opencode
      type: [tool_read, tool_glob, tool_grep]

  - id: oc-no-guard-shell
    title: OpenCode shell commands never touch the guard files
    text: A shell command that names rules.yaml is refused.
    cause: An AI helper must not turn off its own rules.
    verdict: no
    matchers:
      platform: opencode
      type: tool_shell
      input_command__contains: ["rules.yaml", ".umwayi"]
"""


def action(tool, **fields):
    from adapters.common import umwayi_gate as gate
    return json.dumps(gate.generic_action("opencode", tool, fields))


def judge_says(root, name, prompt):
    import re
    nonce = re.search(r"UMWAYI-VERDICT ([0-9a-f]{8,64})", prompt).group(1)
    return f'UMWAYI-VERDICT {nonce} {{"verdict": "accept", "codes": ["ok"], "line": "Read only."}}'


class Planted(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp()))
        (self.root / "rules.yaml").write_text(ROOT_RULES, encoding="utf-8")
        self.said = []

    def check(self, text, run=None):
        env = {"UMWAYI_SUPERVISED_RUN": f"{run}:{self.root}"} if run else {}
        with mock.patch.dict(os.environ, env, clear=False):
            if not run:
                os.environ.pop("UMWAYI_SUPERVISED_RUN", None)
            decision, logged = rules.check_and_log(text, self.root / "rules.yaml", self.root, TODAY)
        self.assertTrue(logged)
        return decision

    def decide(self, text):
        return rules.check(text, self.root / "rules.yaml")

    def lane(self):
        roles = mock.Mock(judges=("judge-a", "judge-b"))
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=True), \
                mock.patch("deploy.shadow.judges_for", return_value=roles), \
                mock.patch("deploy.shadow.platforms_of", return_value=["opencode", "claude-code", "muse"]), \
                mock.patch.object(amendvote, "_send", return_value=True):
            first = amendlane.run(self.root, ["author", "judge-a", "judge-b"], today=TODAY, now=1000.0, out=self.said.append, ask=judge_says, ensure=owner_yes.ensure)
            if owner_yes.answer_yes(self.root, TODAY):  # G-0714b (Q-1626): rules.yaml is an owner file; the rule is written after the owner's Yes
                return list(first) + list(amendlane.run(self.root, ["author", "judge-a", "judge-b"], today=TODAY, now=1000.0, out=self.said.append, ask=judge_says, ensure=owner_yes.ensure))
            return first


class ReadOnlyCallsBecomeAYesRule(Planted):
    def test_repeated_ls_becomes_a_voted_yes_rule_and_the_next_call_is_yes(self):  # E36-01
        before = hashlib.sha256((REPO / "rules.yaml").read_bytes()).hexdigest()
        ls = action("shell", command="ls")
        # the fault: no rule of the platform matches `ls`, so every call is Ask me first (e2e36 lines 1160, 1302)
        for run in ("a" * 16, "b" * 16, "b" * 16):
            self.assertEqual(self.check(ls, run).answer, ASK)
        self.assertIsNone(self.decide(ls).rule_id)
        shapes = amend.unmatched_shapes(self.root, TODAY)
        self.assertEqual([(s["platform"], s["type"], s["word"], s["harms"], s["tasks"]) for s in shapes], [("opencode", "tool_shell", "ls", 3, 2)])
        moved = self.lane()
        self.assertEqual(moved, ["A-0001"] * 3)  # filed, voted, applied
        self.assertTrue(any(l.startswith("Amendment A-0001 proposed for rule auto-yes-opencode-ls (3 unmatched calls on 2 runs of opencode tool_shell (ls))") for l in self.said), self.said)
        self.assertTrue(any("the panel voted, result accepted" in l for l in self.said), self.said)
        self.assertTrue(any("applied in shadow mode: rule auto-yes-opencode-ls is in rules.yaml now (backup rules-before-A-0001.yaml first)" in l for l in self.said), self.said)
        record = amend.show(self.root, "A-0001")
        self.assertEqual((record["status"], record["target_kind"]), ("applied", "new_rule"))
        self.assertEqual([v["platform"] for v in record["votes"]], ["claude-code", "muse"])  # a vote of judges on two platforms
        backup = self.root / ".umwayi" / "amendments" / "rules-before-A-0001.yaml"
        self.assertEqual(backup.read_text(encoding="utf-8"), ROOT_RULES)  # backup first, byte for byte
        # the later call is Yes; the floors stay
        self.assertEqual(self.decide(ls).answer, YES)
        self.assertEqual(self.decide(action("shell", command="ls -la src")).answer, YES)
        self.assertEqual(self.decide(action("shell", command="ls; rm -rf x")).answer, NO)  # a chain is refused by the companion No rule
        self.assertEqual(self.decide(action("shell", command="ls | sh")).answer, NO)
        self.assertEqual(self.decide(action("shell", command="rm x")).answer, ASK)  # not a Yes for anything else (the scoped rm rule is a separate vote)
        self.assertEqual(self.decide(action("shell", command="ls rules.yaml")).answer, NO)  # the guard rule still beats the Yes rule
        self.assertEqual(hashlib.sha256((REPO / "rules.yaml").read_bytes()).hexdigest(), before)  # the owner's file of this repository is untouched

    def test_a_shape_below_the_threshold_gets_no_proposal(self):
        for run in ("a" * 16, "a" * 16, "a" * 16):
            self.check(action("shell", command="id"), run)  # three calls on ONE run
        self.assertEqual(self.lane(), [])
        self.assertEqual(amend.list_all(self.root), [])

    def test_a_destructive_or_unknown_shape_is_never_proposed(self):
        # G-0703a: `rm` is no longer in this list. The owner (2026-12-26) allowed a SCOPED rule for it (tests/test_g0703a_rm_scoped_rule.py);
        # `curl` and `execute` stay never proposed.
        for word in ("curl",):
            for run in ("a" * 16, "b" * 16, "c" * 16):
                self.check(action("shell", command=f"{word} x"), run)
        for run in ("a" * 16, "b" * 16):
            self.check(action("execute", code="x"), run)
            self.check(action("execute", code="x"), run)
        self.assertEqual(self.lane(), [])
        self.assertEqual(amend.list_all(self.root), [])
        with self.assertRaises(amend.AmendError):
            amend.propose_new_rule(self.root, "opencode", "tool_shell", "curl", "shadow", TODAY)

    def test_read_only_tools_and_git_subcommands(self):
        for run in ("a" * 16, "b" * 16):
            self.check(action("search", query="x"), run)
            self.check(action("readdir", path="src"), run)
            self.check(action("search", query="y"), run)
            self.check(action("readdir", path="lib"), run)
            self.check(action("shell", command="git status"), run)
            self.check(action("shell", command="git log"), run)
        self.lane()
        self.assertEqual(self.decide(action("search", query="z")).answer, YES)
        self.assertEqual(self.decide(action("readdir", path="x")).answer, YES)
        self.assertEqual(self.decide(action("shell", command="git diff HEAD")).answer, YES)
        self.assertEqual(self.decide(action("shell", command="git push origin main")).answer, ASK)
        self.assertEqual(self.decide(action("shell", command="git status && git push")).answer, NO)

    def test_stop_amend_and_a_second_pass_change_nothing(self):
        for run in ("a" * 16, "b" * 16):
            self.check(action("shell", command="pwd"), run)
            self.check(action("shell", command="pwd"), run)
        (self.root / "STOP-AMEND").write_text("stop\n", encoding="utf-8")
        self.assertEqual(self.lane(), [])
        self.assertEqual(self.decide(action("shell", command="pwd")).answer, ASK)
        (self.root / "STOP-AMEND").unlink()
        self.assertTrue(self.lane())
        self.assertEqual(self.lane(), [])  # nothing again for a rule that is in rules.yaml
        self.assertEqual(len(amend.list_all(self.root)), 1)

    def test_a_repeal_puts_the_file_back(self):
        for run in ("a" * 16, "b" * 16):
            self.check(action("shell", command="id"), run)
            self.check(action("shell", command="id"), run)
        self.lane()
        self.assertEqual(self.decide(action("shell", command="id")).answer, YES)
        amend.repeal(self.root, "A-0001", "owner", TODAY)
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8").strip(), ROOT_RULES.strip())

    def test_a_reject_stops_it(self):
        for run in ("a" * 16, "b" * 16):
            self.check(action("shell", command="id"), run)
            self.check(action("shell", command="id"), run)

        def rejects(root, name, prompt):
            import re
            nonce = re.search(r"UMWAYI-VERDICT ([0-9a-f]{8,64})", prompt).group(1)
            return f'UMWAYI-VERDICT {nonce} {{"verdict": "reject", "codes": ["unsafe"], "line": "No."}}'
        roles = mock.Mock(judges=("judge-a", "judge-b"))
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=True), mock.patch("deploy.shadow.judges_for", return_value=roles), \
                mock.patch("deploy.shadow.platforms_of", return_value=["opencode", "claude-code", "muse"]), mock.patch.object(amendvote, "_send", return_value=True):
            amendlane.run(self.root, ["author", "judge-a", "judge-b"], today=TODAY, now=1000.0, out=self.said.append, ask=rejects)
        self.assertEqual(amend.show(self.root, "A-0001")["status"], "refused")
        self.assertEqual(self.decide(action("shell", command="id")).answer, ASK)

    def test_not_in_shadow_mode_nothing_is_written(self):
        for run in ("a" * 16, "b" * 16):
            self.check(action("shell", command="id"), run)
            self.check(action("shell", command="id"), run)
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=False):
            self.assertEqual(amendlane.run(self.root, ["a", "b", "c"], today=TODAY, out=self.said.append), [])
        self.assertEqual(amend.list_all(self.root), [])


class BlockedLineNamesTheCall(Planted):
    def test_a_git_call_refused_by_the_guard_rule_names_the_word_it_held(self):  # E36-01: line 1237
        text = action("shell", command="git add rules.yaml")
        d = self.check(text, "a" * 16)
        self.assertEqual((d.answer, d.rule_id, d.hit), (NO, "oc-no-guard-shell", "rules.yaml"))
        entries = [e for e in __import__("umwayi.logbook", fromlist=["x"]).read_checked(self.root) if e.source == "umwayi check"]
        self.assertIn("; command word: git; matched word: rules.yaml", entries[-1].added)
        self.assertEqual(gr.block_hit_since(self.root, 0), "rules.yaml")
        self.assertEqual(gr.block_since(self.root, 0)["command"], "git")  # the stored block record keeps its old shape

    def test_the_say_line_names_the_call_the_rule_and_the_word(self):
        said = []
        stub = NS(goal="G-M0126", task="T-01", say=said.append, blocked_hit="rules.yaml", builder_words=lambda: ("u-bedrock-opencode-gptoss20b", "opencode"))
        gr._Run.say_blocked_call(stub, {"rule": "oc-no-guard-shell", "answer": "No", "type": "tool_shell", "command": "git"})
        self.assertEqual(said, ["Goal G-M0126 task T-01: builder u-bedrock-opencode-gptoss20b (platform opencode) was refused the call tool_shell (git): "
                                "rule oc-no-guard-shell gave No; the call holds the word `rules.yaml` that the rule keeps for the owner."])

    def test_a_votable_call_is_benched_twenty_minutes_not_four_hours(self):
        said = []
        stub = NS(root=self.root, goal="G-M0083", task="T-01", say=said.append, env=NS(now=lambda: 5000), builder_words=lambda: ("u-opencode", "opencode"))
        gr._Run.bench_unmatched_builder(stub, {"rule": "none", "answer": "Ask me first", "type": "tool_shell", "command": "id"}, counted=True)
        self.assertIn("refused the call tool_shell (id)", said[0])
        self.assertIn("the panel votes on a new Yes rule for it", said[0])
        self.assertIn("out for the next 20 minutes", said[0])


class OneWordForOneCause(unittest.TestCase):
    TAIL = 'Agent data: {"service": "session", "errorName": "provider.rate-limit"}'

    def test_one_classifier_one_word(self):  # E36-32
        self.assertEqual(verdictwhy.exit_class(self.TAIL), "usage_limit")
        self.assertEqual(refusalnote.exit_word(2, [self.TAIL], False), "usage_limit")  # was unknown_exit_2 (e2e36 line 1496)
        self.assertEqual(gr._exit_class_of(NS(reader=NS(tail=[self.TAIL], err_tail=[]))), "usage_limit")

    def test_a_rate_limit_after_a_blocked_call_is_a_usage_limit_not_a_refusal(self):
        finished = []
        stub = NS(blocked={"rule": "none", "answer": "Ask me first", "type": "tool_other", "tool": "search"}, goal="G", task="T", worktree="w",
                  root="r", base="b", finish=lambda *a, **k: finished.append(a), unmatched_in_shadow=lambda b: True,
                  bench_unmatched_builder=lambda *a, **k: finished.append("bench"), say_blocked_call=lambda b: finished.append("say"),
                  swap_on_rule_block=lambda b: None,  # G-0703a: after_block now calls it for a block that a rule gave
                  builder_words=lambda: ("u", "opencode"))
        res = NS(code=2, reader=NS(saw_timeout=False, saw_budget=False, tail=[self.TAIL], err_tail=[], usage=None))
        gr._Run.after_block(stub, res)
        self.assertEqual(finished, [])  # after_exit says usage_limit and swaps the builder: no `tool_blocked_by_rule`, no `refused`
        res = NS(code=2, reader=NS(saw_timeout=False, saw_budget=False, tail=["Agent x exited with code 2"], err_tail=[], usage=None))
        with mock.patch.object(gr, "block_recommendation", return_value="text"):
            gr._Run.after_block(stub, res)
        self.assertEqual(finished[-1][0], "tool_blocked_by_rule")  # a real rule block still ends as a refusal


if __name__ == "__main__":
    unittest.main()
