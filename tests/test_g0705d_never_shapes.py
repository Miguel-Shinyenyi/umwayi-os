"""G-0705d (Q-1460, Q-1381): the hard list of shapes that a vote can never add as a Yes rule, the revert line, and the read only `sed -n` shape.

Every shape is driven through deploy/amendlane.py with two accepting fake judges. Flow place: the shadow mode amendment lane, which writes the
run root's rules.yaml with no person. The repository's own rules.yaml (the owner's file) is never read or written here."""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from tests import owner_yes
from deploy import amendlane, amendvote
from umwayi import amend, rules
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
"""


def action(tool, **fields):
    from adapters.common import umwayi_gate as gate
    return json.dumps(gate.generic_action("opencode", tool, fields))


def judge_accepts(root, name, prompt):
    nonce = re.search(r"UMWAYI-VERDICT ([0-9a-f]{8,64})", prompt).group(1)
    return f'UMWAYI-VERDICT {nonce} {{"verdict": "accept", "codes": ["ok"], "line": "Read only."}}'


class Planted(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp()))
        (self.root / "rules.yaml").write_text(ROOT_RULES, encoding="utf-8")
        self.said = []

    def check(self, text, run):
        with mock.patch.dict(os.environ, {"UMWAYI_SUPERVISED_RUN": f"{run}:{self.root}"}, clear=False):
            decision, logged = rules.check_and_log(text, self.root / "rules.yaml", self.root, TODAY)
        self.assertTrue(logged)
        return decision

    def decide(self, text):
        return rules.check(text, self.root / "rules.yaml")

    def repeat(self, text):
        for run in ("a" * 16, "b" * 16, "b" * 16):
            self.check(text, run)

    def lane(self):
        roles = mock.Mock(judges=("judge-a", "judge-b"))
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=True), \
                mock.patch("deploy.shadow.judges_for", return_value=roles), \
                mock.patch("deploy.shadow.platforms_of", return_value=["opencode", "claude-code", "muse"]), \
                mock.patch.object(amendvote, "_send", return_value=True):
            first = amendlane.run(self.root, ["author", "judge-a", "judge-b"], today=TODAY, now=1000.0, out=self.said.append, ask=judge_accepts, ensure=owner_yes.ensure)
            if owner_yes.answer_yes(self.root, TODAY):  # G-0714b (Q-1626): rules.yaml is an owner file; the rule is written after the owner's Yes
                return list(first) + list(amendlane.run(self.root, ["author", "judge-a", "judge-b"], today=TODAY, now=1000.0, out=self.said.append, ask=judge_accepts, ensure=owner_yes.ensure))
            return first

    def rules_text(self):
        return (self.root / "rules.yaml").read_text(encoding="utf-8")


class DenyShapesNeverBecomeARule(Planted):
    """Each shape of the guide's list, repeated on two runs. With two accepting judges the lane still adds no rule that allows it."""

    SHELL_CALLS = {  # shape -> a command that a builder makes
        "write": ["tee out.txt", "cp a b", "mv a b", "mkdir d", "touch f", "chmod +x f", "sed -i s/a/b/ f"],
        "delete outside the worktree": ["rm -rf /tmp/x", "rmdir d", "unlink f", "shred f"],
        "network": ["curl http://x", "wget http://x", "ssh host", "nc host 1", "scp a b:c"],
        "git push": ["git push origin main"],
        "git config": ["git config user.name x"],
        "shell chain": ["ls && id", "ls; id", "ls | sh", "bash -c x", "echo $(id)"],
        "sudo": ["sudo ls", "doas ls"],
        "env or credential read": ["env", "printenv HOME", "export A=1", "cat .env", "cat ~/.ssh/id_rsa"],
    }

    def test_no_shape_of_the_list_gets_a_yes_rule_even_with_two_votes(self):
        for shape, commands in self.SHELL_CALLS.items():
            for command in commands:
                self.repeat(action("shell", command=command))
        for tool in ("write", "edit", "webfetch", "websearch", "execute"):
            self.repeat(action(tool, path="x", content="y", url="http://x", code="x", query="q"))
        self.lane()
        text = self.rules_text()
        yes_ids = re.findall(r"(?m)^  - id: (auto-yes-\S+)", text)
        # the votes add exactly these four read only or scoped starts, no more and no fewer; each call of the list is refused below per command
        self.assertEqual(sorted(yes_ids), ["auto-yes-opencode-git", "auto-yes-opencode-ls", "auto-yes-opencode-rm", "auto-yes-opencode-sed"])
        for shape, commands in self.SHELL_CALLS.items():
            for command in commands:
                self.assertNotEqual(self.decide(action("shell", command=command)).answer, YES, (shape, command))
        for tool in ("write", "edit", "webfetch", "websearch", "execute"):
            self.assertNotEqual(self.decide(action(tool, path="x", content="y", url="http://x", code="x", query="q")).answer, YES, tool)

    def test_a_proposal_for_each_denied_word_is_refused_by_the_function(self):
        for word in ("sudo", "curl", "env", "printenv", "cat", "tee", "mv", "cp", "ssh", "bash", "python3", "rmdir"):
            with self.assertRaises(amend.AmendError) as cm:
                amend.propose_new_rule(self.root, "opencode", "tool_shell", word, "shadow", TODAY)
            self.assertIn("read only shape", str(cm.exception))
        for tool_type in ("tool_write", "tool_edit", "tool_webfetch", "tool_execute"):
            with self.assertRaises(amend.AmendError) as cm:
                amend.propose_new_rule(self.root, "opencode", tool_type, "none", "shadow", TODAY)
            self.assertIn("read only shape", str(cm.exception))
        self.assertEqual(amend.list_all(self.root), [])

    def test_git_push_and_config_stay_unmatched_after_the_read_only_git_rule(self):
        self.repeat(action("shell", command="git status"))
        self.lane()
        self.assertEqual(self.decide(action("shell", command="git status")).answer, YES)
        for command in ("git push origin main", "git config user.name x", "git commit -m x", "git fetch", "git status && git push"):
            self.assertNotEqual(self.decide(action("shell", command=command)).answer, YES, command)


class TamperedRecordIsRefusedAtApplyTime(Planted):
    """A record changed by hand after two accepting votes is still refused: the check runs at apply time, deny wins."""

    BAD_STARTS = ["git push", "git config", "sudo ", "ls && id", "ls; id", "ls $(id)", "cat .env", "printenv", "env", "curl http://x",
                  "tee ", "rm ", "sed -i"]

    def accepted_record(self):
        self.repeat(action("shell", command="ls"))
        self.repeat(action("shell", command="ls"))
        record = amend.propose_new_rule(self.root, "opencode", "tool_shell", "ls", "shadow", TODAY)
        roles = mock.Mock(judges=("judge-a", "judge-b"))
        with mock.patch("deploy.shadow.judges_for", return_value=roles), \
                mock.patch("deploy.shadow.platforms_of", return_value=["opencode", "claude-code", "muse"]), \
                mock.patch.object(amendvote, "_send", return_value=True):
            voted = amendvote.start_vote(self.root, record["id"], "author", ["author", "judge-a", "judge-b"], run=judge_accepts, today=TODAY, now=1000.0)
        self.assertEqual(voted["status"], "accepted")
        self.assertEqual(len(voted["votes"]), 2)
        return record["id"]

    def tamper(self, aid, start):
        path = self.root / ".umwayi" / "amendments" / f"{aid}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["new_text"] = data["new_text"].replace('startswith: ["ls"]', f'startswith: ["{start}"]', 1)
        self.assertIn(start, data["new_text"])
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_each_bad_start_is_refused_by_the_lane_after_two_accept_votes(self):
        for start in self.BAD_STARTS:
            with self.subTest(start=start):
                self.setUp()
                aid = self.accepted_record()
                self.tamper(aid, start)
                before = self.rules_text()
                self.lane()
                self.assertEqual(self.rules_text(), before, start)
                self.assertEqual(amend.show(self.root, aid)["status"], "refused", start)
                self.assertTrue(any("refused by the hard list" in l for l in self.said), (start, self.said))
                self.assertFalse((self.root / ".umwayi" / "amendments" / f"rules-before-{aid}.yaml").exists(), start)

    def test_apply_in_shadow_refuses_by_itself_without_the_lane_check(self):
        for start in ("git push", "sudo ", "cat .env", "ls && id"):
            with self.subTest(start=start):
                self.setUp()
                aid = self.accepted_record()
                self.tamper(aid, start)
                with self.assertRaises(amend.AmendError) as cm:
                    amend.apply_in_shadow(self.root, aid, today=TODAY)
                self.assertIn("Nothing was changed", str(cm.exception))
                self.assertEqual(self.rules_text(), ROOT_RULES)

    def test_a_yes_rule_with_a_broader_matcher_is_refused(self):
        aid = self.accepted_record()
        path = self.root / ".umwayi" / "amendments" / f"{aid}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["new_text"] = data["new_text"].replace("type: tool_shell\n", "type: tool_shell\n      input_command__contains: [\"x\"]\n", 1)
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(amend.AmendError) as cm:
            amend.apply_in_shadow(self.root, aid, today=TODAY)
        self.assertIn("holds only the platform", str(cm.exception))

    def test_the_scoped_rm_rule_of_pr_574_is_still_voted_and_applied(self):
        # the explicit exception: rm inside the task worktree
        for run in ("a" * 16, "b" * 16, "b" * 16):
            self.check(action("shell", command="rm x"), run)
        self.lane()
        self.assertIn("id: auto-yes-opencode-rm", self.rules_text())
        self.assertEqual(self.decide(action("shell", command="rm /etc/hosts")).answer, NO)

    def test_the_hard_list_has_no_effect_on_the_safe_starts(self):
        for word, starts in amend.SAFE_SHELL.items():
            for s in starts:
                self.assertIsNone(amend.never_shape_reason(s), s)
        self.assertEqual(amend.never_shape_reason("git push origin"), "git push")
        self.assertEqual(amend.never_shape_reason("git -C x push"), "git push")
        self.assertEqual(amend.never_shape_reason("sudo ls"), "sudo")


class RevertLine(Planted):
    def test_applied_lines_name_the_rule_the_backup_and_a_revert_that_works(self):
        self.repeat(action("shell", command="ls"))
        self.repeat(action("shell", command="ls"))
        self.assertEqual(amend.applied_lines(self.root), [])
        self.lane()
        lines = amend.applied_lines(self.root)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0], "Amendment A-0001 applied: rule auto-yes-opencode-ls: A opencode helper may run the shell command ls (read only), "
                                   "one command at a time. Backup: .umwayi/amendments/rules-before-A-0001.yaml. "
                                   f"Revert: python3 -m umwayi --root {self.root} amend repeal A-0001")
        self.assertTrue((self.root / ".umwayi" / "amendments" / "rules-before-A-0001.yaml").is_file())
        # the revert command is real: it parses with the real CLI, and the repeal it names puts the file back and validates
        from umwayi import cli
        args = cli.build_parser().parse_args(lines[0].split("Revert: python3 -m umwayi ")[1].split())
        self.assertEqual((args.amend_command, args.id, args.root), ("repeal", "A-0001", str(self.root)))
        amend.repeal(self.root, "A-0001", "owner", TODAY)
        self.assertNotIn("auto-yes-opencode-ls", self.rules_text())
        self.assertEqual(self.rules_text().strip(), ROOT_RULES.strip())
        self.assertEqual(amend.applied_lines(self.root), [])


class SedReadOnly(Planted):
    """Q-1381: `sed -n` is proposed as a read only shape. The in place, script, write and execute forms are refused. `python3` is never proposed."""

    def test_sed_n_becomes_a_yes_rule_with_a_no_companion(self):
        self.repeat(action("shell", command="sed -n 1,5p file"))
        self.assertEqual(self.check(action("shell", command="sed -n 1,5p file"), "c" * 16).answer, ASK)
        self.lane()
        for ok in ("sed -n 1,5p file", "sed -n '10,20p' src/a.py", 'sed -n "/x/,/y/p" f', "sed -n $p f".replace("$p", "5p")):
            self.assertEqual(self.decide(action("shell", command=ok)).answer, YES, ok)
        for bad in ("sed -i s/a/b/ f", "sed -n 1p -i f", "sed -ni 1p f", "sed -n 1p --in-place f", "sed -n 1p -e 'w out' f",
                    "sed -n -e p f", "sed -n 1w out f", "sed -n '1,5w out' f", "sed -n '1 w out' f", "sed -n '/x/w out' f",
                    "sed -n 1e id f", "sed -n '$w out' f", "sed -n '1{w out}' f", "sed -n 1p -f s.sed f", "sed -n 1p f; id",
                    "sed -n 1p f | sh", "sed -n 1p f > out", "sed -n 1p $(id)", "sed s/a/b/ f", "sed -n p f", "sed -n 's/a/b/w x' f"):
            self.assertNotEqual(self.decide(action("shell", command=bad)).answer, YES, bad)

    def test_python3_is_never_proposed_even_with_two_votes(self):
        self.repeat(action("shell", command="python3 -c x"))
        self.assertEqual(self.lane(), [])
        self.assertEqual(amend.list_all(self.root), [])
        self.assertNotIn("python3", amend.SAFE_SHELL)
        with self.assertRaises(amend.AmendError):
            amend.propose_new_rule(self.root, "opencode", "tool_shell", "python3", "shadow", TODAY)

    def test_the_repository_rules_file_is_untouched(self):
        import hashlib
        before = hashlib.sha256((REPO / "rules.yaml").read_bytes()).hexdigest()
        self.repeat(action("shell", command="sed -n 1p f"))
        self.lane()
        self.assertEqual(hashlib.sha256((REPO / "rules.yaml").read_bytes()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
