"""G-0689d: (1) the owner's reversal of 2026-12-26, a public (open source) root sends the user's text to every known agent, a non
public root keeps the hard rule; (2) Gemini CLI is installed in the Modal image at one exact npm version (e2e34: its agents were
marked `not_installed`). Real functions, temp roots, no network, no modal. Each test fails on the code before G-0689d."""
import ast
import re
import tempfile
import unittest
from pathlib import Path

from deploy import container
from umwayi import datarule

REPO = Path(__file__).resolve().parent.parent
MODAL = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")

AGENTS = ("agents:\n"
          "  - name: u-claude\n    platform: claude-code\n    command: claude\n    workdir: {w}\n"
          "  - name: u-muse\n    platform: muse\n    command: muse\n    workdir: {w}\n"
          "  - name: u-free\n    platform: opencode\n    command: opencode\n    provider: opencode\n    model: opencode/some-model\n    workdir: {w}\n"
          "  - name: u-codex\n    platform: codex\n    command: codex\n    workdir: {w}\n")
UNITS = ("version: 1\n{public}providers:\n  muse:\n    cost_kind: free_credits\n    limit:\n      credits_uu: 10000\n"
         "    acceptance:\n      accepted_free: true\n      date: 2026-11-24\n      amount_uu: 10000\n      source: owner\n")


def planted(case, public):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0689d-")
    case.addCleanup(tmp.cleanup)
    root = Path(tmp.name) / "root"
    work = Path(tmp.name) / "work"
    root.mkdir()
    work.mkdir()
    (root / "agents.yaml").write_text(AGENTS.format(w=work), encoding="utf-8")
    (root / "units.yaml").write_text(UNITS.format(public="public: true\n" if public else ""), encoding="utf-8")
    return root


class PublicRootTests(unittest.TestCase):
    def test_a_public_root_sends_the_text_to_every_known_agent(self):
        root = planted(self, True)
        for name in ("u-claude", "u-muse", "u-free", "u-codex"):  # muse: free credits; u-free: the signed out OpenCode route; u-codex: no providers row
            self.assertTrue(datarule.reads_user_text(root, name), name)

    def test_a_non_public_root_keeps_the_hard_rule(self):
        root = planted(self, False)
        self.assertTrue(datarule.reads_user_text(root, "u-claude"))
        for name in ("u-muse", "u-free", "u-codex"):
            self.assertFalse(datarule.reads_user_text(root, name), name)

    def test_a_public_root_still_fails_closed_for_an_unknown_helper_and_an_unreadable_file(self):
        root = planted(self, True)
        self.assertFalse(datarule.reads_user_text(root, "u-nobody"))
        self.assertFalse(datarule.reads_user_text(str(root) + "-missing", "u-claude"))
        (root / "agents.yaml").write_text("agents: [not: valid", encoding="utf-8")
        self.assertFalse(datarule.reads_user_text(root, "u-claude"))

    def test_an_invalid_units_file_fails_closed_even_with_the_public_key(self):
        root = planted(self, True)
        (root / "units.yaml").write_text("version: 1\npublic: maybe\n", encoding="utf-8")
        self.assertFalse(datarule.reads_user_text(root, "u-claude"))


def extra_helpers():
    for node in ast.parse(MODAL).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "EXTRA_HELPERS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("EXTRA_HELPERS")


class GeminiImageTests(unittest.TestCase):
    def test_gemini_cli_is_an_exact_npm_version_in_the_image(self):
        found = dict(extra_helpers())
        self.assertIn("@google/gemini-cli", found)
        self.assertRegex(found["@google/gemini-cli"], r"^\d+\.\d+\.\d+$")

    def test_gemini_is_added_last_so_the_layers_of_the_other_helpers_keep_their_order(self):
        names = [p for p, _v in extra_helpers()]
        self.assertEqual(names[:5], ["@openai/codex", "@github/copilot", "@moonshot-ai/kimi-code", "@sourcegraph/amp", "@xai-official/grok"])
        self.assertEqual(names[-1], "@google/gemini-cli")

    def test_no_key_is_set_for_gemini_in_the_image(self):
        code = "\n".join(line for line in MODAL.splitlines() if not line.lstrip().startswith("#"))
        self.assertIsNone(re.search(r"GEMINI_API_KEY|GOOGLE_API_KEY", code))

    def test_the_container_counts_gemini_as_a_helper_to_install_check(self):
        self.assertIn("gemini", container.COUNT_CLIS)


if __name__ == "__main__":
    unittest.main()
