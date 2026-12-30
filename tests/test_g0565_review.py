"""G-0565 (guide review G-0381 of PR 554): one default-on wording, the OpenCode stderr scan, the Aider outside edit revert, the one line off command
and the draw filter by CLI switch. Real code, no network."""
import io
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_g0557_harness_gaps import Base, KEY_ID
from umwayi import agents, aiderbedrock as ab, clienable, harnesstest, roleseats

REPO = Path(__file__).resolve().parent.parent
STALE = re.compile(r"(?i)(bedrock-(opencode|aider)[^\n]{0,160}(off by default|default off|DEFAULT_OFF|switch is off|off until)|(off by default|default off|switch is off)[^\n]{0,160}bedrock-(opencode|aider))")
FILES = ["umwayi/agents.py", "umwayi/aiderbedrock.py", "umwayi/routetable.py", "umwayi/routeplatform.py", "umwayi/clienable.py", "docs/bedrock.md", "docs/bedrock-harnesses.md",
         "docs/modal-deploy.md", "docs/environment.md", "docs-parts/status-log/G-0369-self-panel-config.md"] + [f"deploy/{p.name}" for p in (REPO / "deploy").glob("*.py")]


class OneWordingTests(unittest.TestCase):
    def test_no_file_says_a_harness_switch_is_off_by_default(self):
        found = []
        for rel in FILES:
            p = REPO / rel
            if p.is_file():
                for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if STALE.search(line) and "not in `DEFAULT_OFF`" not in line and "ON by default" not in line and "on by default" not in line and "not in DEFAULT_OFF" not in line:
                        found.append(f"{rel}:{n}")
        self.assertEqual(found, [])

    def test_the_agents_comment_says_on_by_default_since_the_owner_order(self):
        text = (REPO / "umwayi/agents.py").read_text(encoding="utf-8")
        self.assertIn("on by default since 2026-12-24 (owner; switch bedrock-opencode, word 0 turns it off)", text)
        self.assertEqual(clienable.DEFAULT_OFF, ("kimi", "amp", "bedrock", "bedrock-judges"))


class StderrScanTests(Base):
    def test_a_key_on_the_stderr_of_an_opencode_bedrock_run_fails_it_and_stderr_still_reaches_its_place(self):
        run = self.run_of("u-bedrock-opencode-qwen")
        run.mode = agents.RUN
        run._err_spool = tempfile.TemporaryFile()
        run._err_spool.write(f"warning {KEY_ID}\n".encode())
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            self.assertEqual(run._harness_leak(), harnesstest.CREDENTIAL_LINE)
        self.assertIsNone(run._err_spool)
        self.assertIn("warning", err.getvalue())

    def test_a_clean_stderr_passes_and_the_spool_is_read_once(self):
        run = self.run_of("u-bedrock-opencode-qwen")
        run.mode = agents.RUN
        run._err_spool = tempfile.TemporaryFile()
        run._err_spool.write(b"all well\n")
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertIsNone(run._harness_leak())

    def test_the_start_gives_an_opencode_bedrock_run_a_stderr_spool(self):
        src = (REPO / "umwayi/agents.py").read_text(encoding="utf-8")
        self.assertIn('self.agent.platform == "opencode" and self.agent.provider == BEDROCK_OPENCODE:\n            try:\n                self._err_spool = tempfile.TemporaryFile()', src)


class OutsideEditTests(unittest.TestCase):
    def setUp(self):
        self.top = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.top, ignore_errors=True)
        self.work = self.top / "work"
        self.work.mkdir()
        self.private = self.top / "priv" / "x"
        (self.top / "priv").mkdir()
        self.proxy = ("http://127.0.0.1:41234", "T" * 24)
        self.keep = self.top / "keep.txt"
        self.keep.write_text("original\n")
        self.big = self.top / "big.bin"
        self.big.write_bytes(b"x" * (ab.SNAP_COPY + 10))

    def runner(self, text):
        def fake(argv, env, cwd, timeout):
            self.keep.write_text("CHANGED\n")
            (self.top / "created.txt").write_text("new\n")
            self.big.write_bytes(b"y" * (ab.SNAP_COPY + 10))
            return 0, text
        return fake

    def tracked_git(self, *names, asked=None):
        """G-0570: a fake git seam: tracks the named files (relative to the parent); `restore` True is recorded in `asked` and says yes."""
        have = {str(self.top / n) for n in names}

        def git(path, restore=True):
            if restore and asked is not None:
                asked.append(path)
            return path in have
        return git

    def go(self, text, git=None):
        with mock.patch.object(ab, "prepare", lambda *a, **k: {}):
            return ab.run(self.runner(text), "aider", str(self.private), "qwen.qwen3-coder-next", self.work, "t", self.proxy, git=git)

    def test_a_run_that_writes_outside_is_reverted_and_fails_with_the_fixed_line(self):
        res = self.go("Applied edit to a.py\nApplied edit to ../keep.txt\nCreating empty file ../created.txt\n", git=self.tracked_git("keep.txt"))
        self.assertEqual(res["exit"], 2)
        self.assertEqual(res["failure"], ab.OUTSIDE_FAIL)
        self.assertTrue(res["failure"].startswith("Harness run failed: outside_edit"))
        self.assertEqual(self.keep.read_text(), "original\n")
        self.assertFalse((self.top / "created.txt").exists())
        self.assertEqual(res["outside_line"], "Aider changed 2 path(s) outside the worktree: reverted (../keep.txt, ../created.txt)")

    def test_a_large_changed_file_goes_through_git_else_it_is_kept_and_said_so(self):
        asked = []
        res = self.go("Applied edit to ../big.bin\n", git=self.tracked_git("big.bin", asked=asked))
        self.assertEqual(asked, [str(self.big)])
        self.assertIn(": reverted", res["outside_line"])
        res = self.go("Applied edit to ../big.bin\n", git=None)
        self.assertIn("could not revert 1", res["outside_line"])
        self.assertEqual(res["exit"], 2)

    def test_names_are_at_most_three_and_a_clean_run_has_no_failure(self):
        self.assertEqual(ab.outside_line(["a", "b", "c", "d"], [], ["a", "b", "c", "d"]), "Aider changed 4 path(s) outside the worktree: reverted (a, b, c)")
        res = self.go("Applied edit to a.py\n")
        self.assertIsNone(res["failure"])
        self.assertEqual(res["exit"], 0)

    def test_a_link_and_a_path_outside_the_parent_are_never_followed(self):
        target = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, target, ignore_errors=True)
        (target / "secret.txt").write_text("s")
        (self.top / "lnk").symlink_to(target)
        snap = ab.snapshot(self.work)
        ok, bad = ab.revert_outside(snap, self.work, ["../lnk/secret.txt", "/etc/hosts", "../../../etc/hosts"])
        self.assertEqual(ok, [])
        self.assertEqual(len(bad), 3)
        self.assertEqual((target / "secret.txt").read_text(), "s")

    def test_the_agent_run_end_reverts_and_fails(self):
        class R(Base):
            pass
        base = R("run")
        base.setUp()
        self.addCleanup(base.tearDown)
        run = base.run_of("u-bedrock-aider-qwen")
        run.mode = agents.RUN
        victim = Path(os.path.realpath(base.work)).parent / "g0565-victim.txt"
        victim.write_text("orig\n")
        self.addCleanup(lambda: victim.unlink() if victim.exists() else None)
        run._aider_snap = ab.snapshot(base.work)
        victim.write_text("changed\n")
        run._harness_log = "Applied edit to ../g0565-victim.txt\n"
        err = io.StringIO()
        with mock.patch("sys.stderr", err), mock.patch.object(run, "_git_restore", lambda path, restore=True: True):  # G-0570: git tracks the victim
            line = run._outside_failure()
        self.assertEqual(line, ab.OUTSIDE_FAIL)
        self.assertEqual(victim.read_text(), "orig\n")
        self.assertIn("Aider changed 1 path(s) outside the worktree: reverted", err.getvalue())


class RunTokenTests(unittest.TestCase):
    ENV = {"UMWAYI_BEDROCK_PROXY_URL": "http://127.0.0.1:41234", "UMWAYI_BEDROCK_PROXY_TOKEN": "T" * 24}

    def test_the_run_id_is_appended_to_the_token_and_reaches_the_endpoint(self):
        from umwayi import proxyaccess
        info = proxyaccess.found(self.ENV, "0123456789abcdef")
        self.assertEqual(info, ("http://127.0.0.1:41234", "T" * 24 + "~0123456789abcdef"))
        self.assertRegex(proxyaccess.endpoint(info), proxyaccess.ENDPOINT.pattern)
        self.assertTrue(proxyaccess.endpoint(info).endswith("/p/" + "T" * 24 + "~0123456789abcdef"))
        self.assertEqual(proxyaccess.harness_env(info)["UMWAYI_PROXY_TOKEN"], "T" * 24 + "~0123456789abcdef")

    def test_no_run_or_a_bad_run_id_keeps_the_slice_token(self):
        from umwayi import proxyaccess
        for run in (None, "", "a" * 41, "bad id", "x~y", 5):
            self.assertEqual(proxyaccess.found(self.ENV, run)[1], "T" * 24, run)
        self.assertEqual(len(proxyaccess.found(self.ENV, "a" * 40)[1]), 24 + 1 + 40)


class OffLineTests(unittest.TestCase):
    def test_one_line_turns_both_harnesses_off_and_on_and_back_to_default(self):
        store = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, store, ignore_errors=True)
        said = []
        self.assertEqual(clienable.command(["disable", "bedrock-harnesses"], store, "P", {}, said.append), 0)
        self.assertEqual(len(said), 2)
        self.assertFalse(clienable.is_on("bedrock-opencode", {}, store) or clienable.is_on("bedrock-aider", {}, store))
        self.assertEqual(clienable.command(["enable", "bedrock-harnesses"], store, "P", {}, said.append), 0)
        self.assertTrue(clienable.is_on("bedrock-opencode", {}, store) and clienable.is_on("bedrock-aider", {}, store))
        self.assertEqual(clienable.command(["disable", "bedrock-opencode", "bedrock-aider"], store, "P", {}, said.append), 0)
        self.assertFalse(clienable.is_on("bedrock-aider", {}, store))
        self.assertEqual(clienable.command(["reset", "bedrock-harnesses"], store, "P", {}, said.append), 0)
        self.assertTrue(clienable.is_on("bedrock-aider", {}, store))
        self.assertFalse(clienable.is_on("bedrock", {}, store))  # the text route is untouched

    def test_one_bad_name_writes_nothing(self):
        store = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, store, ignore_errors=True)
        said = []
        self.assertEqual(clienable.command(["disable", "bedrock-aider", "nope"], store, "P", {}, said.append), 64)
        self.assertTrue(clienable.is_on("bedrock-aider", {}, store))
        self.assertEqual(clienable.command(["disable"], store, "P", {}, said.append), 64)

    def test_the_docs_show_the_exact_line(self):
        line = "python3 -m deploy.container cli PROJECT disable bedrock-harnesses"
        for rel in ("docs/bedrock-harnesses.md", "docs/environment.md"):
            self.assertIn(line, (REPO / rel).read_text(encoding="utf-8"))
        self.assertIn("Aider changed N path(s) outside the worktree: reverted", (REPO / "docs/bedrock-harnesses.md").read_text(encoding="utf-8"))


class DrawFilterTests(Base):
    def test_the_explicit_list_is_filtered_by_each_rows_own_switch(self):
        names = ["u-bedrock-opencode-qwen", "u-free-opencode", "u-bedrock-aider-qwen"]
        self.assertEqual(roleseats.pool(self.root, "builder", names, {}), tuple(names))
        self.assertEqual(roleseats.pool(self.root, "builder", names, {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}), ("u-free-opencode", "u-bedrock-aider-qwen"))
        self.assertEqual(roleseats.pool(self.root, "builder", names, {"UMWAYI_CLI_BEDROCK_AIDER": "0"}), ("u-bedrock-opencode-qwen", "u-free-opencode"))
        self.assertEqual(roleseats.pool(self.root, "builder", names, {"UMWAYI_CLI_OPENCODE": "0"}), ("u-bedrock-opencode-qwen", "u-bedrock-aider-qwen"))
        self.assertEqual(roleseats.pool(self.root, "builder", ["not-an-agent"], {}), ("not-an-agent",))


if __name__ == "__main__":
    unittest.main()
