"""G-0388 (the owner, 2026-12-21: "yes edit them and append to 535 and the other CLIs as well"): copilot sits in OpenCode's places,
and the other route CLIs whose real smoke passed on the Mac are built as platforms too.

Fakes only: no real CLI is started and no model is called."""
import json
import re
import unittest
import uuid
from pathlib import Path
from unittest import mock

from umwayi import agents, clisession, helpersession, panel, routeplatform, routetable

REPO = Path(__file__).resolve().parent.parent
BEDROCK_IDS = ["gptoss20b", "gptoss120b", "qwen-coder", "qwen-next", "minimax", "nova-lite", "nova-micro", "nova2-lite"]
BEDROCK_BUILDERS = [f"u-bedrock-{h}-{i}" for h in ("opencode", "aider") for i in BEDROCK_IDS]
UUID1 = "0f8fad5b-d9cb-469f-a165-70867728950e"
NONCE = "a1b2c3d4e5f60718"
LINE = f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'


def jsonl(*items):
    return "\n".join(json.dumps(i) for i in items) + "\n"


class BuiltTableTests(unittest.TestCase):
    def test_the_built_clis_are_the_five_that_passed_the_smoke(self):
        self.assertEqual(routeplatform.BUILT, ("copilot", "codex", "droid", "vibe", "antigravity"))
        for name in routeplatform.BUILT:
            self.assertTrue(routeplatform.is_built(name), name)
            self.assertIn(name, agents.PLATFORMS)

    def test_the_refused_clis_are_the_two_with_no_session_shape_and_the_three_off_the_free_rule(self):  # G-0391, G-0398: the others start
        refused = [n for n in routeplatform.declared() if not routeplatform.is_startable(n)]
        self.assertEqual(sorted(refused), ["amp", "auggie", "gemini", "kimi", "qwen"])
        self.assertEqual(routeplatform.refusal_word("auggie"), "not built yet (no session shape)")
        self.assertEqual(routeplatform.refusal_word("qwen"), "not built yet (no session shape)")
        for name in refused:
            self.assertIn("Nothing was started.", routeplatform.refusal(name))
            with self.assertRaises(ValueError):
                routeplatform.exec_argv(name, "/x/" + name, "P")
        self.assertEqual(routeplatform.WHY_REFUSED, {})



class ArgvTests(unittest.TestCase):
    def test_a_codex_reader_resumes_and_a_builder_starts_fresh_with_a_sandbox_word(self):  # G-0398 (Q-1164)
        reader = routeplatform.exec_argv("codex", "/x/codex", "P", UUID1, True, write=False)
        self.assertEqual(reader, ["/x/codex", "exec", "resume", "-c", 'approval_policy="never"', "--skip-git-repo-check", "--json", UUID1, "P"])
        first = routeplatform.exec_argv("codex", "/x/codex", "P", None, False, write=False)
        self.assertEqual(first, ["/x/codex", "exec", "-c", 'approval_policy="never"', "--skip-git-repo-check", "--json", "--color", "never", "-s", "read-only", "P"])
        builder = routeplatform.exec_argv("codex", "/x/codex", "P", UUID1, True, write=True)
        self.assertEqual(builder[-3:], ["-s", "workspace-write", "P"])
        self.assertNotIn("resume", builder)
        self.assertNotIn(UUID1, builder)

    def test_droid_reads_by_default_and_a_builder_adds_auto_medium(self):
        self.assertEqual(routeplatform.exec_argv("droid", "/x/droid", "P"), ["/x/droid", "exec", "-o", "json", "P"])
        self.assertEqual(routeplatform.exec_argv("droid", "/x/droid", "P", UUID1, True),
                         ["/x/droid", "exec", "-o", "json", "-s", UUID1, "P"])
        self.assertEqual(routeplatform.exec_argv("droid", "/x/droid", "P", None, False, write=True),
                         ["/x/droid", "exec", "-o", "json", "--auto", "medium", "P"])

    def test_vibe_reader_asks_and_the_builder_auto_approves(self):
        self.assertEqual(routeplatform.exec_argv("vibe", "/x/vibe", "P"),
                         ["/x/vibe", "--trust", "--approval-policy", "ask", "--output", "json", "-p", "P"])
        self.assertEqual(routeplatform.exec_argv("vibe", "/x/vibe", "P", UUID1, True, write=True),
                         ["/x/vibe", "--trust", "--auto-approve", "--output", "streaming", "--resume", UUID1, "-p", "P"])  # E37-08: a resumed turn prints this turn only

    def test_antigravity_is_the_program_agy_in_plan_mode_for_a_reader(self):
        self.assertEqual(routeplatform.exec_argv("antigravity", "/x/agy", "P"),
                         ["/x/agy", "--mode", "plan", "--output-format", "json", "-p", "P"])
        self.assertEqual(routeplatform.exec_argv("antigravity", "/x/agy", "P", UUID1, True, write=True),
                         ["/x/agy", "--mode", "auto", "--output-format", "json", "--conversation", UUID1, "-p", "P"])

    def test_the_prompt_is_the_last_word_and_no_forbidden_flag_is_used(self):
        for name in routeplatform.BUILT:
            for write in (False, True):
                argv = routeplatform.exec_argv(name, "/x/" + name, "THE PROMPT", UUID1, True, write=write)
                self.assertEqual(argv[-1], "THE PROMPT", name)
                agents._assert_allowed(argv, skip=len(argv) - 1, platform=name)  # the flag guard of every start

    def test_an_id_that_is_not_a_whole_uuid_is_never_passed(self):
        for name in ("droid", "vibe", "antigravity", "copilot"):
            argv = routeplatform.exec_argv(name, "/x/" + name, "P", "not-an-id; rm", True)
            self.assertNotIn("not-an-id; rm", argv, name)


class ReaderTests(unittest.TestCase):
    def test_a_codex_turn_gives_its_last_agent_message_and_the_thread_id(self):
        out = jsonl({"type": "thread.started", "thread_id": UUID1},
                    {"type": "item.completed", "item": {"id": "a", "type": "reasoning", "text": "x"}},
                    {"type": "item.completed", "item": {"id": "b", "type": "agent_message", "text": LINE}},
                    {"type": "turn.completed", "usage": {"input_tokens": 1}})
        self.assertEqual(routeplatform.reply_text("codex", out), LINE)
        self.assertEqual(routeplatform.session_id("codex", out), UUID1)
        self.assertIsNotNone(panel.parse_verdict(routeplatform.reply_text("codex", out), NONCE))

    def test_a_droid_object_gives_result_and_session_id(self):
        out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": LINE, "session_id": UUID1})
        self.assertEqual(routeplatform.reply_text("droid", out), LINE)
        self.assertEqual(routeplatform.session_id("droid", out), UUID1)

    def test_vibe_and_antigravity_readers_work_through_their_shape_words(self):
        vibe = json.dumps([{"role": "user", "content": LINE, "sessionId": UUID1}, {"role": "assistant", "content": LINE, "sessionId": UUID1}])
        self.assertEqual(routeplatform.reply_text("vibe", vibe), LINE)
        self.assertEqual(routeplatform.session_id("vibe", vibe), UUID1)
        agy = json.dumps({"response": LINE, "conversation_id": UUID1})
        self.assertEqual(routeplatform.reply_text("antigravity", agy), LINE)
        self.assertEqual(routeplatform.session_id("antigravity", agy), UUID1)

    def test_the_echo_of_a_prompt_is_never_the_reply(self):
        out = jsonl({"type": "thread.started", "thread_id": UUID1}, {"type": "item.completed", "item": {"type": "user_message", "text": LINE}})
        self.assertIsNone(routeplatform.reply_text("codex", out))

    def test_a_limit_word_is_found_for_a_built_cli_and_nothing_else_leaves(self):
        for name in routeplatform.BUILT:
            self.assertIs(routeplatform.limit_hit(name, "all fine"), False, name)
        self.assertIs(routeplatform.limit_hit("codex", "You've hit your usage limit"), True)


class SeatingTests(unittest.TestCase):
    def test_the_panel_may_seat_every_built_route_platform_and_the_old_three(self):
        for name in ("claude-code", "muse", "opencode") + tuple(routeplatform.BUILT):
            self.assertIn(name, panel.PANEL_PLATFORMS, name)
        for name in ("amp", "kimi", "gemini", "auggie", "qwen"):
            self.assertNotIn(name, panel.PANEL_PLATFORMS, name)
        for name in routeplatform.TRIAL:  # G-0446: the trial CLIs (cursor, grok, hermes) sit on a panel too; hermes never judges (no read only word)
            self.assertIn(name, panel.PANEL_PLATFORMS, name)

    def test_a_panel_of_claude_muse_and_copilot_is_valid(self):
        self.assertIsNone(panel.platforms_problem(["claude-code", "muse", "copilot"]))
        self.assertIsNone(panel.platforms_problem(["claude-code", "codex", "droid"]))
        self.assertEqual(panel.platforms_problem(["claude-code", "muse", "amp"]), "not_three_platforms")
        self.assertEqual(panel.platforms_problem(["copilot", "copilot", "copilot"]), "not_three_platforms")  # one helper is no panel

    def test_the_project_self_role_lists_name_copilot_in_the_places_of_opencode(self):
        raw = json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))
        project = [p for p in raw["projects"] if p.get("id") == "self"][0]
        self.assertEqual(project["panel"], ["u-guide", "u-opencode", "u-copilot", "u-droid", "u-codex", "u-vibe", "u-agy", "u-cursor", "u-grok"])  # G-0672n (owner, 2026-12-25): u-agy, u-cursor and u-grok sit too (nine of the cap of ten, panel.MAX_PANEL); they are skipped by the readiness mark while out of usage. G-0669 (owner, 2026-12-25): u-codex and u-vibe stand in when a judge is out of usage or fails; the list is at the cap of six (panel.MAX_PANEL). G-0394, Muse benched 2026-12-23; the text only rows u-bedrock-qwen and u-bedrock-nova were removed 2026-12-25 (owner)
        self.assertEqual(project["guides"], ["u-guide2", "u-guide", "u-copilot", "u-opencode"] + [f"u-{c}" for c in ['droid', 'codex', 'vibe', 'agy', 'cursor', 'grok']] + ["u-bedrock-read-gptoss120b", "u-bedrock-read-qwen-coder", "u-bedrock-read-qwen-next", "u-bedrock-read-minimax"])  # G-0672n: u-guide guides too. hermes is a builder only: a reader of it cannot start. G-0424: the other CLI agents join  # G-0391: OpenCode is unbenched
        self.assertEqual(project["builders"], ["u-builder", "u-copilot-build", "u-opencode-build"] + [f"u-{c}-build" for c in ['droid', 'codex', 'vibe', 'agy', 'cursor', 'grok', 'hermes']] + BEDROCK_BUILDERS)  # G-0559: the owner added the 16 Bedrock harness agents 2026-12-24
        self.assertEqual(project["testers"], ["u-tester", "u-copilot", "u-opencode"] + [f"u-{c}" for c in ['droid', 'codex', 'vibe', 'agy', 'cursor', 'grok']] + ["u-bedrock-read-gptoss120b", "u-bedrock-read-qwen-coder", "u-bedrock-read-qwen-next", "u-bedrock-read-minimax"])  # G-0576: the four Bedrock readers test and guide
        self.assertIn("u-copilot", project["panel"])  # G-0394: copilot and OpenCode both sit on the five name panel

    def test_every_built_platform_shares_one_session_record_for_all_its_agent_names(self):
        for name in routeplatform.BUILT:
            self.assertIn(name, helpersession.PLATFORMS)


class HintTests(unittest.TestCase):
    def test_the_slice_hint_says_a_built_route_has_agent_rows_and_a_declared_one_is_refused(self):
        src = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        self.assertIn("through an agent row (docs/helper-sessions.md)", src)
        self.assertIn("a start of it says `not built yet`", src)
        self.assertNotIn("it has no agent row", src)

    def test_the_helper_sessions_doc_holds_the_rows_of_every_built_cli(self):
        doc = (REPO / "docs" / "helper-sessions.md").read_text(encoding="utf-8")
        self.assertIn("Copilot agent rows", doc)
        for name in routeplatform.BUILT:
            short = "u-" + ("agy" if name == "antigravity" else name)
            self.assertRegex(doc, rf"name: {re.escape(short)}\b", short)
            self.assertRegex(doc, rf"name: {re.escape(short)}-build\b", short + "-build")


class BudgetTests(unittest.TestCase):
    def test_a_route_run_is_read_like_an_opencode_run_and_needs_no_provider_in_units_yaml(self):
        from types import SimpleNamespace
        from umwayi import units
        fake = SimpleNamespace(limits={"unknown_worst_case": 7}, platforms={})
        base = units.reading(fake, "opencode", None, True, 3)
        for name in routeplatform.BUILT:
            got = units.reading(fake, name, None, True, 3)
            self.assertEqual((got.tag, got.micros), (base.tag, base.micros), name)  # the unknown worst case, as for OpenCode
            self.assertEqual(got.tag, "unknown")


if __name__ == "__main__":
    unittest.main()
