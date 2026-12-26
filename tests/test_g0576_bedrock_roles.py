"""G-0576 (owner, 2026-12-24: "ensure the rotation assigns working agents, don't limit bedrock builders to building only, they can assume the other roles
too"): the Bedrock OpenCode rows take the tester, guide and judge seats through reader rows (`read_only: true`); the Aider rows stay builders. Real code in a
temp root, no network, no AWS call, no harness."""
from __future__ import annotations

import json
import shutil
import tempfile
import types
import unittest
from pathlib import Path

from umwayi import agents, datarule, goal, roleseats
from umwayi.errors import UmwayiError

QWEN, GPTOSS = "qwen.qwen3-coder-next", "openai.gpt-oss-120b-1:0"
ENDPOINT = "http://127.0.0.1:41234/p/" + "T" * 24
TOKEN = "abcdef0123456789abcdef0123456789"
UNITS = ("version: 1\npublic: true\nplatforms:\n  opencode:\n    reading: tokens\n  bedrock-aider:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n"
         "    region: us-east-1\n    limit:\n      cap_uu: 11400\n")


def rows(work):
    oc = lambda name, model, extra="": (f"  - name: {name}\n    platform: opencode\n    command: opencode\n    workdir: {work}\n    provider: amazon-bedrock\n"
                                         f"    model: amazon-bedrock/{model}\n{extra}")
    return ("agents:\n" + oc("u-bedrock-opencode-gptoss120b", GPTOSS, "    timeout_minutes: 140\n")
            + oc("u-bedrock-read-gptoss120b", GPTOSS, "    timeout_minutes: 10\n    read_only: true\n")
            + f"  - name: u-bedrock-aider-gptoss120b\n    platform: bedrock-aider\n    command: aider\n    workdir: {work}\n    writes: true\n    models:\n      - {GPTOSS}\n")


def config(agent):
    return json.loads(agents.opencode_inline_config(agent, "/tmp/root", TOKEN, "/tmp/canary", "/usr/bin/python3", src="/tmp/src", bedrock=(None, None, ENDPOINT)))


class Base(unittest.TestCase):
    def setUp(self):
        self.root, self.work = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [shutil.rmtree(p, ignore_errors=True) for p in (self.root, self.work)])
        (self.root / "units.yaml").write_text(UNITS, encoding="utf-8")
        (self.root / "agents.yaml").write_text(rows(self.work), encoding="utf-8")
        self.loaded = {a.name: a for a in agents.load(self.root)}


class FileTests(Base):
    def test_read_only_is_read_from_the_row_and_only_an_opencode_row_on_bedrock_has_it(self):
        self.assertTrue(self.loaded["u-bedrock-read-gptoss120b"].read_only)
        self.assertFalse(self.loaded["u-bedrock-opencode-gptoss120b"].read_only)
        self.assertFalse(self.loaded["u-bedrock-aider-gptoss120b"].read_only)

        def check(extra, provider="amazon-bedrock", model="amazon-bedrock/" + GPTOSS, platform="opencode"):
            text = (f"agents:\n  - name: u-x\n    platform: {platform}\n    command: opencode\n    workdir: {self.work}\n    provider: {provider}\n"
                    f"    model: {model}\n{extra}")
            return [p.message for p in agents.check_text(text, self.root)[1]]

        self.assertEqual(check("    read_only: true\n"), [])
        self.assertTrue(any(agents.READ_ONLY_ONLY_LINE in m for m in check("    read_only: true\n", provider="opencode", model="opencode/big-pickle")))
        self.assertTrue(any("true or false" in m for m in check("    read_only: yes please\n")))


class ConfigTests(Base):
    def test_a_reader_row_denies_every_edit_and_a_builder_row_does_not(self):
        reader, builder = config(self.loaded["u-bedrock-read-gptoss120b"]), config(self.loaded["u-bedrock-opencode-gptoss120b"])
        denies = lambda c: {(e["action"], e["resource"]) for e in c["permissions"][1:] if e["effect"] == "deny"}
        for want in agents.BEDROCK_OPENCODE_READ_DENY:
            self.assertIn(want, denies(reader))
            self.assertNotIn(want, denies(builder))
        self.assertEqual(len(reader["permissions"]), len(builder["permissions"]) + len(agents.BEDROCK_OPENCODE_READ_DENY))
        self.assertEqual(reader["permissions"][0], {"action": "*", "resource": "*", "effect": "ask"})  # the credential denies stay for the reader too
        self.assertIn(("read", "~/.aws/**"), denies(reader))
        self.assertIn(("edit", "*"), denies(reader))  # G-0581: the one name the real OpenCode 2.3.0 needs; edit and write left its tool list with it


class SeatTests(Base):
    def test_fits_by_kind(self):
        f = lambda n, k: roleseats.fits(self.loaded[n], k)
        for n, want in (("u-bedrock-opencode-gptoss120b", (True, True, True)), ("u-bedrock-read-gptoss120b", (False, True, True)),
                        ("u-bedrock-aider-gptoss120b", (True, False, False))):
            self.assertEqual((f(n, "builder"), f(n, "tester"), f(n, "guide")), want, n)

    def test_eligible_lists_the_reader_for_tester_and_guide_and_never_for_builder(self):
        self.assertEqual(roleseats.eligible(self.root, "builder", {}), ["u-bedrock-opencode-gptoss120b", "u-bedrock-aider-gptoss120b"])
        for kind in ("tester", "guide"):
            self.assertEqual(roleseats.eligible(self.root, kind, {}), ["u-bedrock-opencode-gptoss120b", "u-bedrock-read-gptoss120b"])

    def test_the_pool_of_a_project_list_keeps_the_names_and_a_switched_off_route_drops_them(self):
        listed = ["u-bedrock-read-gptoss120b", "u-bedrock-opencode-gptoss120b"]
        self.assertEqual(roleseats.pool(self.root, "tester", listed, {}), tuple(listed))
        self.assertEqual(roleseats.pool(self.root, "tester", listed, {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}), ())

    def test_a_reader_row_is_refused_as_a_builder_of_an_approval(self):
        ctx = types.SimpleNamespace(root=self.root)
        with self.assertRaises(goal.Refused) as cm:
            goal._pair_checked(ctx, "u-bedrock-opencode-gptoss120b", "u-bedrock-read-gptoss120b", "u-bedrock-opencode-gptoss120b", None, None, None, None)
        self.assertIn(agents.READ_ONLY_BUILDER_LINE, str(cm.exception))

    def test_the_same_row_may_build_one_goal_and_test_another_but_not_both_in_one(self):
        from umwayi import goalpacket as gp
        self.assertFalse(gp.roles_ok("g", "u-bedrock-opencode-gptoss120b", "u-bedrock-opencode-gptoss120b"))
        self.assertTrue(gp.roles_ok("g", "u-bedrock-opencode-gptoss120b", "u-bedrock-read-gptoss120b"))


class DataRuleTests(Base):
    def test_the_data_rule_of_the_aider_route_is_that_of_the_bedrock_row(self):
        for n in ("u-bedrock-aider-gptoss120b", "u-bedrock-opencode-gptoss120b", "u-bedrock-read-gptoss120b"):
            self.assertTrue(datarule.reads_user_text(self.root, n), n)
        # 2026-12-26: a public root sends the text to every agent (owner reversal), so the free_credits pin uses a NON public root
        (self.root / "units.yaml").write_text(UNITS.replace("public: true\n", "").replace("  bedrock:\n    cost_kind: paid", "  bedrock:\n    cost_kind: free_credits"), encoding="utf-8")
        self.assertFalse(datarule.reads_user_text(self.root, "u-bedrock-aider-gptoss120b"))


class ListTests(unittest.TestCase):
    def test_a_project_may_list_the_readers_with_the_cap_of_26(self):
        from deploy import projects
        raw = json.loads((Path(__file__).resolve().parent.parent / "deploy" / "projects.json").read_text(encoding="utf-8"))
        proj = dict(raw["projects"][0])
        readers = [f"u-bedrock-read-{m}" for m in ("gptoss120b", "qwen-coder", "qwen-next", "minimax")]
        proj["testers"] = [n for n in proj["testers"] if n not in readers] + readers  # the repo file may already list them
        proj["guides"] = [n for n in proj["guides"] if n not in readers] + readers
        got = projects.parse(json.dumps({"version": raw["version"], "projects": [proj]}))[0]
        self.assertTrue(set(readers) <= set(got.testers) and set(readers) <= set(got.guides))
        self.assertEqual((len(got.testers), len(got.guides)), (13, 14))  # G-0669: u-guide is a guide now, so the guides are 14 again (the testers stay 13)
        self.assertLessEqual(len(got.testers), projects.MAX_BUILDERS)
        self.assertLessEqual(len(got.guides), projects.MAX_BUILDERS)


if __name__ == "__main__":
    unittest.main()
