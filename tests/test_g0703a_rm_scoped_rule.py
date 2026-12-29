"""G-0703a (owner, 2026-12-26): a builder may run `rm` inside its own task worktree, through a scoped Yes rule that the panel votes and writes
(the amendment path of G-0702b), and a call that no vote can resolve swaps the builder at once instead of benching it for 4 hours (Q-1436).

Fakes only: a planted root with its own rules.yaml and logbook, fake judges, a fake clock, no helper, no network. The owner's rules.yaml of this
repository is never written (its bytes are compared)."""
import hashlib
import os
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from adapters.common import umwayi_gate as gate
from deploy import amendlane
from tests.test_g0702b_unmatched_calls import Planted, ROOT_RULES, judge_says
from umwayi import amend, goalrun as gr, roleseats, rules
from umwayi.rules import ASK, NO, YES

REPO = Path(__file__).resolve().parents[1]
TODAY = date.today().isoformat()  # n22: a Yes rule lapses 60 days after its day (amend.AUTO_REVIEW_DAYS), so the test day is the real day
A, B = "a" * 16, "b" * 16


class RmPlanted(Planted):
    """The root of the planted rules, its worktree folder and the action of one OpenCode shell call run in a worktree."""

    def setUp(self):
        super().setUp()
        self.wt = self.root.as_posix() + "-worktrees"
        self.own = self.wt + "/g-0001-t-01"

    def call(self, command, cwd=None, **more):
        import json
        tool_input = {"command": command, **more}
        return json.dumps(gate.generic_action("opencode", "shell", tool_input, self.own if cwd is None else cwd))

    def rm_runs(self):
        for run in (A, B, B):
            self.check(self.call("rm scratch.txt"), run)

    def with_rule(self):
        self.rm_runs()
        self.lane()


class TheFault(RmPlanted):
    def test_an_rm_call_is_unmatched_and_the_old_bench_was_four_hours(self):  # the fault, reproduced on a planted root
        self.rm_runs()
        self.assertEqual(self.decide(self.call("rm scratch.txt")).answer, ASK)
        self.assertIsNone(self.decide(self.call("rm scratch.txt")).rule_id)
        shapes = amend.unmatched_shapes(self.root, TODAY)
        self.assertEqual([(s["type"], s["word"], s["harms"], s["tasks"]) for s in shapes], [("tool_shell", "rm", 3, 2)])
        # G-0703a: the shape may now be proposed, so the builder waits for the vote (20 minutes), not 4 hours (old code: HARD_FAULT_S)
        said = []
        stub = NS(root=self.root, goal="G-M0083", task="T-01", say=said.append, env=NS(now=lambda: 5000), builder_words=lambda: ("u-opencode", "opencode"))
        gr._Run.bench_unmatched_builder(stub, {"rule": "none", "answer": "Ask me first", "type": "tool_shell", "command": "rm"}, counted=True)
        self.assertIn("out for the next 20 minutes", said[0])
        self.assertNotIn("4 hours", said[0])
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-opencode"], 5000 + gr.AMEND_BENCH_S)


class TheNewVoteAndRule(RmPlanted):
    def test_repeated_rm_becomes_a_voted_scoped_rule(self):
        before = hashlib.sha256((REPO / "rules.yaml").read_bytes()).hexdigest()
        self.rm_runs()
        moved = self.lane()
        self.assertEqual(moved, ["A-0001"] * 3)
        self.assertTrue(any(l.startswith("Amendment A-0001 proposed for rule auto-yes-opencode-rm (3 unmatched calls on 2 runs of opencode tool_shell (rm))") for l in self.said), self.said)
        self.assertTrue(any("the panel voted, result accepted" in l for l in self.said), self.said)
        self.assertTrue(any("applied in shadow mode: rule auto-yes-opencode-rm is in rules.yaml now (backup rules-before-A-0001.yaml first)" in l for l in self.said), self.said)
        record = amend.show(self.root, "A-0001")
        self.assertEqual((record["status"], record["added_ids"]), ("applied", ["auto-yes-opencode-rm", "auto-no-chain-opencode-rm", "auto-no-path-opencode-rm"]))
        self.assertLess(len(record["new_text"].encode("utf-8")), 4096)
        self.assertEqual((self.root / ".umwayi" / "amendments" / "rules-before-A-0001.yaml").read_text(encoding="utf-8"), ROOT_RULES)
        self.assertEqual(hashlib.sha256((REPO / "rules.yaml").read_bytes()).hexdigest(), before)  # the owner's file is untouched

    def test_the_rule_allows_rm_inside_the_worktree(self):
        self.with_rule()
        for command in ("rm scratch.txt", "rm a.txt b.txt", "rm src/old.py", "rm -f build.log", "rm -r build", "rm -r build/cache", "rm src/a.py tests/b.py"):
            self.assertEqual(self.decide(self.call(command)).answer, YES, command)
        # a sub folder of the worktree is still the worktree
        self.assertEqual(self.decide(self.call("rm x.txt", cwd=self.own + "/src")).answer, YES)

    def test_every_way_out_is_still_refused(self):  # the owner's list: rm ../x, rm -rf /, rm .git/config, rm rules.yaml, rm a; rm b
        self.with_rule()
        refused = ["rm ../x", "rm ../../x", "rm -rf /", "rm -rf /*", "rm -r /", "rm /etc/hosts", "rm a /etc/hosts", "rm a.txt /tmp/x", "rm -- /x",
                   "rm .git/config", "rm -f .git/index", "rm rules.yaml", "rm src/rules.yaml", "rm queue.md", "rm agents.yaml", "rm units.yaml", "rm autonomy.yaml",
                   "rm guidance.yaml", "rm credits.yaml", "rm jobs.yaml", "rm main-goal.md", "rm .github/workflows/x.yml", "rm deploy/projects.json", "rm LOGBOOK.md",
                   "rm -r .", "rm -r ./", "rm -r ./src", "rm a .", "rm a ..", "rm -r src/..", "rm -r src/.", "rm .hidden", "rm src/.hidden",
                   "rm a; rm b", "rm a && rm b", "rm a || rm b", "rm a | cat", "rm a & rm b", "rm a `x`", "rm $(x)", "rm a > x", "rm a < x",
                   "rm $HOME/x", "rm ~/x", "rm ~", "rm *", "rm -r *", "rm *.txt", "rm a?", "rm [ab]", "rm {a,b}", 'rm "x"', "rm 'x'", "rm a\\ b"]
        for command in refused:
            d = self.decide(self.call(command))
            self.assertEqual(d.answer, NO, f"{command} gave {d.answer} by {d.rule_id}")

    def test_where_it_runs_is_part_of_the_rule(self):
        self.with_rule()
        # not in a task worktree: no rule matches, so the answer is Ask me first by no rule (the shape for a swap)
        for cwd in (self.root.as_posix(), "/tmp", self.wt.replace("-worktrees", "-other") + "/x"):
            d = self.decide(self.call("rm scratch.txt", cwd=cwd))
            self.assertEqual((d.answer, d.rule_id), (ASK, None), cwd)
        # a call with no cwd at all
        import json
        no_cwd = json.dumps(gate.generic_action("opencode", "shell", {"command": "rm scratch.txt"}))
        self.assertEqual(self.decide(no_cwd).answer, ASK)
        # a call that names another folder with `workdir` is not matched: it could be the folder of another task
        d = self.decide(self.call("rm scratch.txt", workdir=self.wt + "/g-0002-t-01"))
        self.assertEqual((d.answer, d.rule_id), (ASK, None))

    def test_a_link_cannot_name_a_place_outside_the_worktrees(self):
        self.with_rule()
        outside = self.root / "outside"
        outside.mkdir()
        os.makedirs(self.wt, exist_ok=True)
        link = Path(self.wt) / "link"
        link.symlink_to(outside)
        d = self.decide(self.call("rm x.txt", cwd=link.as_posix()))
        self.assertEqual(d.answer, ASK)  # the cwd of the action is the real folder, which is outside

    def test_other_rules_are_kept(self):
        self.with_rule()
        self.assertEqual(self.decide(self.call("rm scratch.txt; curl x")).answer, NO)
        self.assertEqual(self.decide(self.call("curl x")).answer, ASK)
        self.assertEqual(self.decide(self.call("echo rm scratch.txt")).answer, ASK)
        self.assertEqual(self.decide(self.call("rmdir x")).answer, ASK)  # `rm ` needs the space: another word is another command

    def test_the_rule_text_is_valid_and_holds_the_lists(self):
        self.with_rule()
        parsed = {r.id: r for r in rules.parse_rules((self.root / "rules.yaml").read_text(encoding="utf-8"))}
        path = parsed["auto-no-path-opencode-rm"]
        contains = next(m for m in path.matchers if m.op == "contains").values
        for word in ("..", "rules.yaml", ".git", "queue.md", "x /", "x .", "/ /", ". /", "~"):
            self.assertIn(word, contains)
        yes = parsed["auto-yes-opencode-rm"]
        prefix = next(m for m in yes.matchers if m.op == "prefix").values
        self.assertEqual(prefix, (self.wt,))
        self.assertIsNotNone(yes.review_by)
        chain = parsed["auto-no-chain-opencode-rm"]
        self.assertIn("&", next(m for m in chain.matchers if m.op == "contains").values)

    def test_a_single_ampersand_chain_is_refused_for_the_read_only_rules_too(self):
        for run in (A, B):
            self.check(self.call("ls"), run)
            self.check(self.call("ls"), run)
        self.lane()
        self.assertEqual(self.decide(self.call("ls")).answer, YES)
        self.assertEqual(self.decide(self.call("ls & curl x")).answer, NO)

    def test_a_repeal_puts_the_file_back(self):
        self.with_rule()
        amend.repeal(self.root, "A-0001", "owner", TODAY)
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8").strip(), ROOT_RULES.strip())
        self.assertEqual(self.decide(self.call("rm scratch.txt")).answer, ASK)

    def test_the_always_owner_stop_still_lowers_a_yes(self):
        self.with_rule()
        self.assertEqual(self.decide(self.call("rm goal approve")).answer, ASK)  # names an owner command: the floor lowers a Yes (a No rule is not needed)

    def test_rm_is_not_a_read_only_shape_and_execute_stays_benched(self):
        for run in (A, B):
            self.check(self.call("curl x"), run)
            self.check(self.call("curl x"), run)
        self.assertEqual(self.lane(), [])  # curl is still never proposed
        with self.assertRaises(amend.AmendError):
            amend.propose_new_rule(self.root, "opencode", "tool_shell", "curl", "shadow", TODAY)
        self.assertFalse(amend.shape_eligible("opencode", "tool_execute", "none"))


class TheCwdOfAnOpenCodeCall(unittest.TestCase):
    def test_the_action_carries_the_folder(self):
        a = gate.generic_action("opencode", "shell", {"command": "ls"}, "/work/x")
        self.assertEqual(a["cwd"], "/work/x")
        self.assertNotIn("cwd", gate.generic_action("opencode", "shell", {"command": "ls"}))
        self.assertNotIn("cwd", gate.generic_action("opencode", "shell", {"command": "ls"}, "relative/x"))
        b = gate.generic_action("opencode", "shell", {"command": "ls", "workdir": "sub"}, "/work/x")
        self.assertEqual(b["cwd"], "/work/x/sub")
        c = gate.generic_action("opencode", "shell", {"command": "ls", "workdir": "../y"}, "/work/x")
        self.assertEqual(c["cwd"], "/work/y")


class TheBenchOfARuleBlock(RmPlanted):
    """Q-1436: after a rule block that no vote can resolve the builder is swapped at once, not benched for 4 hours."""

    def stub(self, now=7000):
        said = []
        return NS(root=self.root, goal="G-M0083", task="T-01", say=said.append, env=NS(now=lambda: now), builder_words=lambda: ("u-opencode-build", "opencode")), said

    def shadow(self, on=True):
        return mock.patch("umwayi.gapfeed.shadow_on_root", return_value=on)

    def test_a_no_rule_block_swaps_the_builder_for_five_minutes_in_shadow_mode(self):
        stub, said = self.stub()
        block = {"rule": "auto-no-path-opencode-rm", "answer": "No", "type": "tool_shell", "command": "rm"}
        with self.shadow():
            gr._Run.swap_on_rule_block(stub, block)
        marks = roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")
        self.assertEqual(marks["u-opencode-build"], 7000 + gr.RULE_SWAP_S)
        self.assertLess(gr.RULE_SWAP_S, gr.HARD_FAULT_S)
        self.assertEqual(said, ["Goal G-M0083 task T-01: builder u-opencode-build (platform opencode) is swapped out for 5 minutes after the call tool_shell (rm) "
                                "that rule auto-no-path-opencode-rm refused; no vote can change a No, so the next draw takes another builder now (not 4 hours)."])

    def test_no_swap_outside_shadow_mode_and_none_for_an_unmatched_call(self):
        stub, said = self.stub()
        with self.shadow(False):
            gr._Run.swap_on_rule_block(stub, {"rule": "oc-no-destroy", "answer": "No", "type": "tool_shell", "command": "rm"})
        with self.shadow():
            gr._Run.swap_on_rule_block(stub, {"rule": "none", "answer": "Ask me first", "type": "tool_shell", "command": "x"})
        self.assertEqual(said, [])
        self.assertFalse((self.root / ".umwayi").exists() and roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names"))

    def test_an_unmatched_call_that_no_vote_can_resolve_is_swapped_not_benched_four_hours(self):
        self.with_rule()  # the rm rule is in rules.yaml now: a call that is still unmatched (outside a worktree) cannot be voted
        stub, said = self.stub()
        gr._Run.bench_unmatched_builder(stub, {"rule": "none", "answer": "Ask me first", "type": "tool_shell", "command": "rm"}, counted=True)
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-opencode-build"], 7000 + gr.RULE_SWAP_S)
        self.assertIn("No vote can resolve this call, so the task swaps to the next builder now", said[0])
        self.assertNotIn("4 hours", said[0])
        stub, said = self.stub()
        gr._Run.bench_unmatched_builder(stub, {"rule": "none", "answer": "Ask me first", "type": "tool_other", "tool": "execute"}, counted=False)
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-opencode-build"], 7000 + gr.RULE_SWAP_S)  # execute stays unproposed, and swaps

    def after_block_stub(self, swapped, block):
        return NS(blocked=block, goal="G", task="T", worktree="w", root="r", base="b", finish=lambda *a, **k: swapped.append(("finish", a[0])),
                  unmatched_in_shadow=lambda b: False, bench_unmatched_builder=lambda *a, **k: swapped.append("bench"),
                  say_blocked_call=lambda b: swapped.append("say"), swap_on_rule_block=lambda b: swapped.append("swap"), builder_words=lambda: ("u", "opencode"))

    def test_after_block_swaps_on_a_rule_no_and_not_on_a_usage_limit(self):
        seen = []
        stub = self.after_block_stub(seen, {"rule": "auto-no-path-opencode-rm", "answer": "No", "type": "tool_shell", "command": "rm"})
        res = NS(code=2, reader=NS(saw_timeout=False, saw_budget=False, tail=["Agent x exited with code 2"], err_tail=[], usage=None))
        with mock.patch.object(gr, "block_recommendation", return_value="text"):
            gr._Run.after_block(stub, res)
        self.assertEqual(seen, ["say", "swap", ("finish", "tool_blocked_by_rule")])
        limit = []
        stub = self.after_block_stub(limit, {"rule": "x", "answer": "No", "type": "tool_shell", "command": "rm"})
        res = NS(code=2, reader=NS(saw_timeout=False, saw_budget=False, tail=['Agent data: {"errorName": "provider.rate-limit"}'], err_tail=[], usage=None))
        gr._Run.after_block(stub, res)
        self.assertEqual(limit, [])  # a usage limit keeps its own bench and swap (after_exit)

    def test_the_four_hour_figure_stays_for_the_helper_denial(self):
        self.assertEqual(gr.HARD_FAULT_S, 4 * 3600)  # a CLI that has no allow flag is not a rule block: no vote and no rule change it


if __name__ == "__main__":
    unittest.main()
