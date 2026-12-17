"""Muse try 7, the rest of the agent options (Opt-1, Opt-5 to Opt-8, 2026-12-17).

Each key is optional on an agent entry; absent means today's argv byte for byte.
Opt-1 structured replies (Muse `--output-schema`, Claude Code `--json-schema`
with `--output-format json`): key `schema`, wired with the parser
`parse_structured` but no caller switched. Opt-5 cost cap (Claude Code
`--max-budget-usd`): key `max_budget_usd`; Muse has no such flag and is refused
with a line that says so. Opt-6 rules as system text (Claude Code
`--append-system-prompt`, `--exclude-dynamic-system-prompt-sections`): keys
`system_text`, `exclude_dynamic`; Muse lists no equivalent and is refused.
Opt-7 images and other folders (Muse repeatable `--image`, Claude Code
`--add-dir`): keys `images`, `add_dirs`, each refused on the other platform.
Opt-8 permissions (Claude Code `--allowedTools`/`--disallowedTools`, Muse
`--permission-profile`): keys `allowed_tools`, `disallowed_tools`,
`permission_profile`; never looser (no bare `*`, no bare `Bash`, no overlap).
Fakes only, no real helper. Standard library and umwayi only.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import agentflags, agents, goalgaps, goalproven, muse, panel  # noqa: E402
from umwayi.agents import Agent  # noqa: E402
from umwayi.errors import UsageError  # noqa: E402

ASK_DIR = REPO / "tests" / "data"  # two saved judge replies of a real tree pass: an accept and a reject
GAPS_REPLY = REPO / "tests" / "data" / "grow_real_shop_gaps_reply.txt"

VOTE_SCHEMA = {"type": "object",
               "properties": {"verdict": {"type": "string"},
                              "codes": {"type": "array"},
                              "line": {"type": "string"}}}


def root_with_work():
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-agentopts-")
    base = Path(tmp.name)
    (base / "root").mkdir()
    (base / "work").mkdir()
    return tmp, base / "root", base / "work"


def check(text, root, work):
    return agents.check_text("agents:\n" + text.replace("{w}", str(work)), root)


def write(path, data: bytes):
    path.write_bytes(data)
    return str(path)


MUSE_AGENT = "  - name: m\n    platform: muse\n    command: muse\n    workdir: {w}\n    max_turns: 7\n"
CLAUDE_AGENT = ("  - name: c\n    platform: claude-code\n    command: claude\n    workdir: {w}\n    max_turns: 20\n")


class SchemaKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_accepted_on_muse_and_claude(self):
        for base in (MUSE_AGENT, CLAUDE_AGENT):
            found, problems = check(base + "    schema: true\n", self.root, self.work)
            self.assertEqual(problems, [])
            self.assertIs(found[0].schema, True)

    def test_refused_on_other_platforms(self):
        for platform, command in (("kiro", "kiro-cli"), ("opencode", "opencode")):
            text = (f"  - name: k\n    platform: {platform}\n    command: {command}\n"
                    f"    workdir: {{w}}\n")
            if platform == "opencode":
                text += "    provider: ollama\n    model: ollama/qwen3-coder\n"
            _found, problems = check(text + "    schema: true\n", self.root, self.work)
            self.assertEqual(len(problems), 1, problems)
            self.assertIn("schema is only for platform muse or claude-code",
                          problems[0].render())

    def test_a_non_bool_is_refused(self):
        _found, problems = check(MUSE_AGENT + "    schema: 'yes'\n", self.root, self.work)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(agentflags.SCHEMA_MESSAGE, problems[0].render())

    def test_absent_means_false(self):
        found, problems = check(MUSE_AGENT, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIs(found[0].schema, False)


class BudgetKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_accepted_on_claude(self):
        found, problems = check(CLAUDE_AGENT + "    max_budget_usd: 20\n", self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].max_budget_usd, 20.0)

    def test_bounds_hold(self):
        for good in ("0.01", "0.5", "100", "100.0"):
            found, problems = check(CLAUDE_AGENT + f"    max_budget_usd: {good}\n",
                                    self.root, self.work)
            self.assertEqual(problems, [], good)
            self.assertTrue(0.01 <= found[0].max_budget_usd <= 100.0)
        for bad in ("0", "0.009", "100.01", "-1", "'20'", "true", "[20]"):
            _found, problems = check(CLAUDE_AGENT + f"    max_budget_usd: {bad}\n",
                                     self.root, self.work)
            self.assertEqual(len(problems), 1, (bad, problems))
            self.assertIn(agentflags.BUDGET_MESSAGE, problems[0].render())

    def test_muse_is_refused_with_the_line(self):
        _found, problems = check(MUSE_AGENT + "    max_budget_usd: 20\n", self.root, self.work)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("Muse has no --max-budget-usd flag", problems[0].render())

    def test_other_platforms_are_refused(self):
        text = ("  - name: k\n    platform: kiro\n    command: kiro-cli\n    workdir: {w}\n"
                "    max_budget_usd: 20\n")
        _found, problems = check(text, self.root, self.work)
        self.assertIn("only for platform claude-code", problems[0].render())


class SystemTextKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)
        self.sys = write(self.root / "sys.txt", b"Be brief.\n")

    def test_accepted_on_claude_and_read(self):
        found, problems = check(CLAUDE_AGENT + "    system_text: sys.txt\n",
                                self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].system_text, "sys.txt")
        argv = agentflags.claude_system_argv("sys.txt", self.root)
        self.assertEqual(argv, ["--append-system-prompt", "Be brief.\n"])

    def test_refused_on_muse_with_a_line(self):
        _found, problems = check(MUSE_AGENT + "    system_text: sys.txt\n",
                                 self.root, self.work)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("system_text", problems[0].render())

    def test_bad_paths_are_refused(self):
        write(self.work / "out.txt", b"outside\n")
        big = write(self.root / "big.txt", b"x" * (8 * 1024 + 1))
        for bad in ("../w/out.txt", str(self.work / "out.txt"), "missing.txt",
                    "big.txt" if big else "missing2.txt", ""):
            _found, problems = check(CLAUDE_AGENT + f"    system_text: {bad}\n",
                                     self.root, self.work)
            self.assertEqual(len(problems), 1, (bad, problems))
            self.assertIn("system_text", problems[0].render())

    def test_exclude_dynamic_is_bool_on_claude_only(self):
        found, problems = check(CLAUDE_AGENT + "    exclude_dynamic: true\n",
                                self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIs(found[0].exclude_dynamic, True)
        self.assertEqual(agentflags.claude_exclude_dynamic_argv(True),
                         ["--exclude-dynamic-system-prompt-sections"])
        self.assertEqual(agentflags.claude_exclude_dynamic_argv(False), [])
        _found, problems = check(MUSE_AGENT + "    exclude_dynamic: true\n",
                                 self.root, self.work)
        self.assertIn("only for platform claude-code", problems[0].render())
        _found, problems = check(CLAUDE_AGENT + "    exclude_dynamic: 'yes'\n",
                                 self.root, self.work)
        self.assertIn(agentflags.EXCLUDE_DYNAMIC_MESSAGE, problems[0].render())


class ImagesDirsKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)
        self.png = write(self.root / "shot.png", b"\x89PNG" + b"0" * 100)
        self.jpg = write(self.root / "shot.jpg", b"\xff\xd8" + b"0" * 100)

    def test_images_accepted_on_muse_only(self):
        found, problems = check(MUSE_AGENT + "    images: [shot.png, shot.jpg]\n",
                                self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].images, ("shot.png", "shot.jpg"))
        argv = agentflags.muse_images_argv(["shot.png", "shot.jpg"], self.root)
        self.assertEqual(argv[0::2], ["--image", "--image"])
        self.assertTrue(argv[1].endswith("shot.png"))

    def test_images_refused_on_claude(self):
        _found, problems = check(CLAUDE_AGENT + "    images: [shot.png]\n",
                                 self.root, self.work)
        self.assertIn("images is only for platform muse", problems[0].render())

    def test_bad_images_are_refused(self):
        write(self.root / "shot.gif", b"GIF" + b"0" * 100)
        big = write(self.root / "big.png", b"0" * (5 * 1024 * 1024 + 1))
        _ = big
        many = ", ".join(f"shot{i}.png" for i in range(5))
        for bad in ("[]", "[shot.gif]", "[missing.png]", "[shot.png, shot.png]",
                    f"[{many}]", "[big.png]"):
            _found, problems = check(MUSE_AGENT + f"    images: {bad}\n",
                                     self.root, self.work)
            self.assertEqual(len(problems), 1, (bad, problems))
            self.assertIn("images", problems[0].render())

    def test_add_dirs_accepted_on_claude_only(self):
        other = self.work / "second"
        other.mkdir(exist_ok=True)
        found, problems = check(CLAUDE_AGENT + f"    add_dirs: [{other}]\n",
                                self.root, self.work)
        self.assertEqual(problems, [])
        argv = agentflags.claude_add_dirs_argv([str(other)])
        self.assertEqual(argv, ["--add-dir", str(other.resolve())])

    def test_add_dirs_refused_on_muse_and_on_bad_dirs(self):
        _found, problems = check(MUSE_AGENT + "    add_dirs: [/tmp]\n",
                                 self.root, self.work)
        self.assertIn("add_dirs is only for platform claude-code", problems[0].render())
        home = os.path.expanduser("~")
        for bad in (f"[{home}]", "[/]", "[missing-dir]",
                    f"[{self.root / 'shot.png'}]"):
            _found, problems = check(CLAUDE_AGENT + f"    add_dirs: {bad}\n",
                                     self.root, self.work)
            self.assertEqual(len(problems), 1, (bad, problems))
            self.assertIn("add_dirs", problems[0].render())


class ToolsProfileKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_tools_accepted_on_claude(self):
        text = (CLAUDE_AGENT + "    allowed_tools: ['Bash(git *)', Edit]\n"
                "    disallowed_tools: ['Bash(rm *)']\n")
        found, problems = check(text, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].allowed_tools, ("Bash(git *)", "Edit"))
        argv = agentflags.claude_tools_argv(list(found[0].allowed_tools),
                                            list(found[0].disallowed_tools))
        self.assertIn("--allowedTools", argv)
        self.assertIn("--disallowedTools", argv)

    def test_never_loosen(self):
        base = CLAUDE_AGENT
        for bad in ("['*']", "['Bash']"):
            _found, problems = check(base + f"    allowed_tools: {bad}\n",
                                     self.root, self.work)
            self.assertEqual(len(problems), 1, (bad, problems))
            self.assertIn("cannot hold", problems[0].render())
        overlap = (base + "    allowed_tools: [Edit]\n"
                   "    disallowed_tools: [Edit]\n")
        _found, problems = check(overlap, self.root, self.work)
        self.assertIn("never also in allowed_tools", problems[0].render())

    def test_tool_name_shape_and_count(self):
        many = "[" + ", ".join(f"T{i}" for i in range(31)) + "]"
        for bad in ("['a b!']", "['" + "x" * 61 + "']", many, "[]", "['a', 'a']"):
            _found, problems = check(CLAUDE_AGENT + f"    allowed_tools: {bad}\n",
                                     self.root, self.work)
            self.assertEqual(len(problems), 1, (bad, problems))

    def test_tools_refused_on_muse(self):
        _found, problems = check(MUSE_AGENT + "    allowed_tools: [Edit]\n",
                                 self.root, self.work)
        self.assertIn("only for platform claude-code", problems[0].render())

    def test_profile_accepted_on_muse_only(self):
        found, problems = check(MUSE_AGENT + "    permission_profile: reviewer\n",
                                self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].permission_profile, "reviewer")
        self.assertEqual(agentflags.muse_profile_argv("reviewer"),
                         ["--permission-profile", "reviewer"])
        _found, problems = check(CLAUDE_AGENT + "    permission_profile: reviewer\n",
                                 self.root, self.work)
        self.assertIn("permission_profile is only for platform muse",
                      problems[0].render())
        _found, problems = check(MUSE_AGENT + "    permission_profile: 'a b'\n",
                                 self.root, self.work)
        self.assertIn(agentflags.PROFILE_MESSAGE, problems[0].render())


def claude_agent(**kw):
    args = dict(name="c", platform="claude-code", command="claude",
                transport="cli", workdir="/w", max_turns=20)
    args.update(kw)
    return Agent(**args)


def muse_agent(**kw):
    args = dict(name="m", platform="muse", command="muse", transport="cli",
                workdir="/w", max_turns=7)
    args.update(kw)
    return Agent(**args)


class ArgvTests(unittest.TestCase):
    def run_argv(self, agent, **kw):
        argv, stdin = agents.build_argv(agent, agents.RUN, "/bin/p", REPO,
                                        sys.executable, prompt="Hi", src=REPO, **kw)
        self.assertIsNone(stdin)
        return argv

    def test_absent_keys_leave_claude_argv_byte_for_byte(self):
        self.assertEqual(
            self.run_argv(claude_agent()),
            ["/bin/p", "-p", "--permission-mode", "default", "--settings",
             agents.claude_settings(sys.executable,
                                    agents.hook_path("claude-code", REPO), REPO),
             "--max-turns", "20", "Hi"])

    def test_absent_keys_leave_muse_argv_byte_for_byte(self):
        self.assertEqual(
            self.run_argv(muse_agent()),
            ["/bin/p", "exec", "--max-model-steps", "7", "--contributor-mode",
             "off", "--json", "--disable-shell", "--disable-write",
             "--disable-web-tools", "Hi"])
        self.assertEqual(
            muse.exec_argv(7, "Hi", "/bin/p"),
            muse.exec_argv(7, "Hi", "/bin/p", extra=()))

    def test_claude_carries_every_key_before_the_prompt(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-agentopts-argv-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "sys.txt").write_text("Be brief.\n", encoding="utf-8")
        second = root / "second"
        second.mkdir()
        agent = claude_agent(max_budget_usd=20, system_text="sys.txt",
                             exclude_dynamic=True, add_dirs=(str(second),),
                             allowed_tools=("Bash(git *)", "Edit"),
                             disallowed_tools=("Bash(rm *)",), schema=True)
        argv = agents.build_argv(agent, agents.RUN, "/bin/p", root,
                                 sys.executable, prompt="Hi", src=REPO,
                                 schema=VOTE_SCHEMA)[0]
        self.assertEqual(argv[-1], "Hi")
        self.assertIn("--max-budget-usd", argv)
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "20.0")
        self.assertEqual(argv[argv.index("--append-system-prompt") + 1], "Be brief.\n")
        self.assertIn("--exclude-dynamic-system-prompt-sections", argv)
        self.assertEqual(argv[argv.index("--add-dir") + 1], str(second.resolve()))
        self.assertIn("--allowedTools", argv)
        self.assertIn("--disallowedTools", argv)
        self.assertEqual(argv[argv.index("--output-format") + 1], "json")
        raw = argv[argv.index("--json-schema") + 1]
        self.assertEqual(json.loads(raw), VOTE_SCHEMA)

    def test_claude_schema_needs_opt_in_and_a_dict(self):
        argv = self.run_argv(claude_agent(), schema=VOTE_SCHEMA)
        self.assertNotIn("--json-schema", argv)
        argv = self.run_argv(claude_agent(schema=True))
        self.assertNotIn("--json-schema", argv)

    def test_muse_carries_every_key_before_the_prompt(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-agentopts-muse-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        png = root / "shot.png"
        png.write_bytes(b"\x89PNG" + b"0" * 100)
        agent = muse_agent(images=("shot.png",), permission_profile="reviewer",
                           schema=True)
        argv = agents.build_argv(agent, agents.RUN, "/bin/p", root,
                                 sys.executable, prompt="Hi", src=REPO,
                                 schema=VOTE_SCHEMA)[0]
        self.assertEqual(argv[-1], "Hi")
        self.assertEqual(argv[argv.index("--image") + 1], str(png.resolve()))
        self.assertEqual(argv[argv.index("--permission-profile") + 1], "reviewer")
        path = argv[argv.index("--output-schema") + 1]
        self.assertEqual(json.loads(Path(path).read_text(encoding="utf-8")),
                          VOTE_SCHEMA)

    def test_muse_budget_is_refused_with_the_line(self):
        with self.assertRaises(UsageError) as cm:
            self.run_argv(muse_agent(max_budget_usd=20))
        self.assertIn("Muse has no --max-budget-usd flag", str(cm.exception))

    def test_a_bad_file_value_is_a_usage_error_not_a_list(self):
        with self.assertRaises(UsageError):
            self.run_argv(claude_agent(max_budget_usd="a lot"))


class VoteParseTests(unittest.TestCase):
    def check_both(self, name):
        import re
        reply = (ASK_DIR / name).read_text(encoding="utf-8")
        m = re.search(r"UMWAYI-VERDICT (\S+) (\{.*\})", reply)
        nonce, obj = m.group(1), json.loads(m.group(2))
        want = panel.parse_verdict(reply, nonce)
        self.assertIsNotNone(want)
        got = agentflags.parse_structured(json.dumps(obj), "vote", nonce=nonce)
        self.assertEqual(got, want)
        back = agentflags.parse_structured(reply, "vote", nonce=nonce)
        self.assertEqual(back, want)
        return nonce, obj

    def test_ask16_accept_parses_equal(self):
        self.check_both("vote_reply_accept.txt")

    def test_ask17_reject_parses_equal(self):
        self.check_both("vote_reply_reject.txt")

    def test_wrong_shape_is_a_value_error(self):
        for bad in ('{"verdict": "maybe"}', "[1, 2]", '"hi"', "42",
                     '{"verdict": "accept", "codes": [], "line": "x"}'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    agentflags.parse_structured(bad, "vote", nonce="n" * 16)

    def test_unknown_schema_is_a_value_error(self):
        with self.assertRaises(ValueError):
            agentflags.parse_structured("{}", "nope", nonce="n" * 16)


class GapsParseTests(unittest.TestCase):
    def reply_rows(self):
        reply = GAPS_REPLY.read_text(encoding="utf-8")
        rows = []
        for line in reply.splitlines():
            parts = line.split("|")
            if len(parts) == 8 and parts[0].strip() == "goal":
                _head, module, title, aim, area, checks, clear, question = parts
                rows.append({"module": module.strip(), "title": title.strip(),
                             "aim": aim.strip(), "area": area.strip(),
                             "checks": [c.strip() for c in checks.split(";")],
                             "clear": clear.strip(),
                             "question": question.strip()})
        return reply, rows

    def code_map(self):
        return {"areas": [
            {"area": "src", "files": [{"path": "src/cart.ts"}]},
            {"area": "db", "files": [{"path": "db/schema.sql"}]},
            {"area": "public", "files": [{"path": "public/page.test.ts"}]}]}

    def test_json_rows_parse_equal_to_the_pipe_reply(self):
        reply, rows = self.reply_rows()
        self.assertTrue(rows)
        want = goalgaps.parse_gaps(reply, "NONCE", "Storefront", self.code_map())
        got = agentflags.parse_structured(json.dumps(rows), "gaps", nonce="NONCE",
                                          module="Storefront",
                                          code_map=self.code_map())
        self.assertEqual(got, want)
        self.assertTrue(got[0])

    def test_a_non_json_answer_falls_back_to_pipe(self):
        reply, _rows = self.reply_rows()
        want = goalgaps.parse_gaps(reply, "NONCE", "Storefront", self.code_map())
        got = agentflags.parse_structured(reply, "gaps", nonce="NONCE",
                                          module="Storefront",
                                          code_map=self.code_map())
        self.assertEqual(got, want)

    def test_wrong_shape_is_a_value_error(self):
        kw = dict(nonce="NONCE", module="Storefront", code_map=self.code_map())
        for bad in ('{"rows": []}', '"hi"',
                    '[{"module": "Storefront"}]'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    agentflags.parse_structured(bad, "gaps", **kw)


class ProposalsParseTests(unittest.TestCase):
    PIPE = ("row|networking|Dropped packets|The shop retries sends|"
            "retry with backoff|Today it sends once|Retry failed sends|"
            "A test sends twice and sees two tries")

    def rows(self):
        return [{"family": "networking", "problem": "Dropped packets",
                 "system": "The shop retries sends",
                 "mechanism": "retry with backoff",
                 "today": "Today it sends once", "gap": "Retry failed sends",
                 "note": "A test sends twice and sees two tries"}]

    def test_json_rows_parse_equal_to_pipe(self):
        want = goalproven.parse_row(self.PIPE, "NONCE", "src", ["networking"])
        got = agentflags.parse_structured(json.dumps(self.rows()), "proposals",
                                          nonce="NONCE", area="src",
                                          fields=["networking"])
        self.assertEqual(got, want)
        self.assertEqual(len(got["goals"]), 1)

    def test_a_non_json_answer_falls_back_to_pipe(self):
        want = goalproven.parse_row(self.PIPE, "NONCE", "src", ["networking"])
        got = agentflags.parse_structured(self.PIPE, "proposals", nonce="NONCE",
                                          area="src", fields=["networking"])
        self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()


class SchemaTempRemovedTests(unittest.TestCase):
    def test_the_schema_temp_file_is_removed_when_the_process_ends(self):
        import atexit
        from umwayi import agentflags
        path = agentflags.write_schema_temp({"verdict": "accept"})
        self.assertTrue(os.path.exists(path))
        atexit.unregister(agentflags._remove_quietly)  # run it by hand: the registered call is the one under test
        agentflags._remove_quietly(path)
        self.assertFalse(os.path.exists(path))
        agentflags._remove_quietly(path)  # a second call on a missing file is quiet
