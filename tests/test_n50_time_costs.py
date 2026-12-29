"""N50 (Q-1938, Q-1940, Q-1941, Q-1950; e2e56 to e2e58: time wasted on every slice). Each cost is shown with a COUNT (bytes tarred, bytes hashed, files
parsed, agent file loads, warm turns), never with wall time. Fakes only: scratch folders, no helper, no network."""
import hashlib
import os
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, sessionstore, snapshot
from tests.test_deploy_container import Case
from tests.test_g0338_orient import Base, agent
from umwayi import goalfiles, goalrun as gr, logbook, orient, pool, rules

PROJECTS = ".claude/projects"


def make_home(base: Path, big=300_000) -> Path:
    home = base / "home"
    (home / "root").mkdir(parents=True)
    (home / "root" / "b.txt").write_text("b" * 100)
    folder = home / PROJECTS / "p1"
    folder.mkdir(parents=True)
    (folder / "s.jsonl").write_bytes(os.urandom(big))
    return home


def tar_bytes(store, n) -> int:
    with tarfile.open(snapshot._paths(store, n)[0]) as t:  # noqa: SLF001
        return sum(m.size for m in t.getmembers() if m.isfile() and m.name.startswith("./" + PROJECTS))


class SessionsOutOfTheTar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home, self.store = make_home(self.base), self.base / "vol"
        self.seen = {}

    def keep(self):
        sessionstore.save_changed(self.store, self.home, self.seen, out=lambda l: None, force=True)

    def test_the_old_tar_holds_the_session_folder_the_new_one_leaves_to_the_store(self):
        self.keep()
        covered = sessionstore.covered_paths(self.home, self.store, self.seen)
        self.assertEqual(covered, (PROJECTS,))
        snapshot.save(self.home, self.store)
        self.assertGreaterEqual(tar_bytes(self.store, 1), 300_000, "old behaviour: the session folder is tarred again")
        lines = []
        snapshot.save(self.home, self.store, log=lines.append, skip_sessions=covered)
        self.assertEqual(tar_bytes(self.store, 2), 0)
        self.assertIn("1 session folder(s) are kept by the session store, not in this tar.", lines[0])
        with tarfile.open(snapshot._paths(self.store, 2)[0]) as t:  # noqa: SLF001
            self.assertIn("./root/b.txt", t.getnames())

    def test_a_restore_of_the_slim_snapshot_plus_the_store_gives_the_session_back(self):
        self.keep()
        want = (self.home / PROJECTS / "p1" / "s.jsonl").read_bytes()
        snapshot.save(self.home, self.store, skip_sessions=sessionstore.covered_paths(self.home, self.store, self.seen))
        back = self.base / "back"
        self.assertEqual(snapshot.restore(self.store, back), 1)
        self.assertFalse((back / PROJECTS).exists())
        sessionstore.restore(self.store, back, None, None, lambda l: None)
        self.assertEqual((back / PROJECTS / "p1" / "s.jsonl").read_bytes(), want)
        self.assertEqual((back / "root" / "b.txt").read_text(), "b" * 100)

    def test_a_folder_the_store_does_not_hold_stays_in_the_tar(self):
        self.assertEqual(sessionstore.covered_paths(self.home, self.store, self.seen), ())  # nothing saved yet

    def test_a_unit_that_waits_for_a_pass_stays_in_the_tar(self):
        self.keep()
        self.seen["q:waiting"] = {"home/" + PROJECTS}
        self.assertEqual(sessionstore.covered_paths(self.home, self.store, self.seen), ())

    def test_a_file_over_the_store_file_cap_keeps_the_folder_in_the_tar(self):
        self.keep()
        with open(self.home / PROJECTS / "p1" / "big.bin", "wb") as f:
            f.truncate(sessionstore.FILE_CAP + 1)
        self.assertEqual(sessionstore.covered_paths(self.home, self.store, self.seen), ())


class SliceSkipsCoveredSessions(Case):
    def test_the_final_save_of_a_slice_leaves_out_what_the_store_holds(self):
        seen_paths = []
        real = snapshot.save

        def spy(home, store, **kw):
            seen_paths.append(tuple(kw.get("skip_sessions", ())))
            return real(home, store, **kw)
        with mock.patch.object(snapshot, "save", spy), \
                mock.patch.object(sessionstore, "covered_paths", lambda home, store, seen=None: (PROJECTS,)):
            r = self.slice()
        self.assertEqual(r["exit"], 0)
        self.assertEqual(seen_paths[-1], (PROJECTS,))


def add(root, i):
    logbook.append(root, logbook.Entry("2026-12-30", "umwayi check", "No rule gave Ask me first; action type: tool_shell; command word: git", f"call {i}", "nothing"))


class LogTailSeeks(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n50-log-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        for i in range(40):
            add(self.root, i)

    def test_a_grown_logbook_is_neither_read_whole_nor_hashed_again(self):
        tail = gr.LogTail(self.root)
        tail.read()
        hashed, reads = [], []
        real_sha, real_read = hashlib.sha256, logbook._read_logbook  # noqa: SLF001

        def counting(data=b"", *a, **k):
            hashed.append(len(data))
            return real_sha(data, *a, **k)
        for i in range(40, 44):
            add(self.root, i)  # the writer hashes its own chain; only the reader is counted
            with mock.patch.object(gr.hashlib, "sha256", counting), mock.patch.object(logbook, "_read_logbook", lambda r: reads.append(1) or real_read(r)):
                self.assertEqual(len(tail.read()), i + 1)
        self.assertEqual(sum(hashed), 0, "old code: the old prefix and all the bytes were hashed on each grown read")
        self.assertEqual(reads, [], "old code: the whole file was read on each grown read")
        self.assertEqual((tail.full, tail.tail), (1, 4))
        self.assertEqual(tail.read(), logbook.read_checked(self.root))

    def test_a_prefix_that_changed_under_a_grown_file_is_read_in_full_and_fails_its_check(self):
        tail = gr.LogTail(self.root)
        tail.read()
        p = self.root / logbook.LOGBOOK_NAME
        data = p.read_bytes()
        p.write_bytes(data[:-30] + b"X" * 30)  # the last bytes before the old end change
        os.utime(p, ns=(1, 1))
        with open(p, "ab") as f:
            f.write(b"\n## 2026-12-30 more\n")
        with self.assertRaises(Exception):
            tail.read()


class ImportsParsedOnce(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n50-imp-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        goalfiles._IMPORT_MEMO.clear()  # noqa: SLF001
        (self.root / "umwayi").mkdir()
        self.files = []
        for i in range(5):
            f = f"umwayi/m{i}.py"
            (self.root / f).write_text(f"from umwayi import goalstate, goalrun\nimport umwayi.x{i}\n")
            self.files.append(f)

    def test_each_plan_file_is_parsed_once_while_it_is_unchanged(self):
        calls = []
        real = goalfiles._IMPORT  # noqa: SLF001

        class Counting:
            def finditer(self, body):
                calls.append(1)
                return real.finditer(body)
        with mock.patch.object(goalfiles, "_IMPORT", Counting()):
            first = [goalfiles._imports(self.root, self.files) for _ in range(6)]  # noqa: SLF001
        self.assertEqual(len(calls), 5, "old code: 30 parses for 6 passes over 5 files")
        self.assertTrue(all(x == first[0] for x in first))
        self.assertIn("umwayi/goalrun.py", first[0])

    def test_a_changed_file_is_parsed_again(self):
        before = goalfiles._imports(self.root, self.files[:1])  # noqa: SLF001
        (self.root / self.files[0]).write_text("from umwayi import budget\n" * 2)
        after = goalfiles._imports(self.root, self.files[:1])  # noqa: SLF001
        self.assertNotEqual(before, after)
        self.assertIn("umwayi/budget.py", after)


class LearnersReadTheRosterOnce(unittest.TestCase):
    def test_one_agents_file_read_and_one_rules_read_for_the_whole_roster(self):
        from umwayi import agents, roleseats
        root = tempfile.mkdtemp(prefix="n50-learn-")
        self.addCleanup(shutil.rmtree, root, True)
        names = [f"u-c{i}" for i in range(8)]
        agent_list = [agents.Agent(name=n, platform="claude-code", command="x", transport="cli", workdir="/tmp") for n in names]
        Path(root, "rules.yaml").write_text("rules:\n  - id: r1\n    title: t\n    text: t\n    verdict: yes\n    matchers:\n      type: agent_run\n      agent: u-c1\n")
        rows = {n: {"template": "t", "primed": True} for n in names}
        loads = []
        roleseats._RULES_SEEN.clear()  # noqa: SLF001
        with mock.patch.object(agents, "load", lambda r, *a, **k: loads.append(1) or agent_list):
            got = pool.learner_names(root, rows)
        self.assertEqual(len(loads), 1, "old code: one agents file load for each primed agent (8)")
        self.assertEqual(got, set(names) - {"u-c1"})
        with mock.patch.object(agents, "load", lambda r, *a, **k: agent_list):
            self.assertEqual(got, {n for n in names if not pool.rule_yes(root, n)})  # the same answers as the one at a time reader


class WarmHolds(Base):
    def setUp(self):
        super().setUp()
        self.ran, self.lines = [], []
        for p in (mock.patch.object(orient, "reads_user_text", lambda root, name: True), mock.patch.dict(os.environ, {"HOME": str(self.root)})):
            p.start()
            self.addCleanup(p.stop)

    def failing(self, lines):
        def run(name, text):
            self.ran.append((name, text))
            return mock.Mock(code=2, lines=lines)
        return run

    def warm(self, helpers, run, now=1000):
        return orient.warm(self.root, helpers, run, go=True, build_map=lambda r: {}, environ=self.env, out=self.lines.append, now=now)

    def test_a_usage_limit_is_not_tried_again_for_any_agent_of_the_helper_for_hours(self):
        run = self.failing(["usage limit reached"])
        a, b = agent(name="c1", platform="codex"), agent(name="c2", platform="codex")
        self.assertEqual(self.warm([a], run), ["failed"])
        self.assertEqual(self.warm([b], run, now=1000 + 3600), ["skipped"])
        self.assertEqual(len(self.ran), 1, "old code: one failing warm turn for each agent, every slice")
        self.assertTrue(any("Orientation: c2 skipped, its last warm up failed with usage_limit" in ln for ln in self.lines), self.lines)
        self.assertEqual(self.warm([b], run, now=1000 + orient.WARM_LIMIT_HOLD_S + 1), ["failed"])  # after the hold it is tried again
        self.assertEqual(len(self.ran), 2)

    def test_a_needs_rule_is_not_tried_again_until_the_rules_file_changes(self):
        asked = [rules.ASK, "Rule: (none)", "Reason: no rule matches", "Agent u-x was not started."]
        (self.root / "rules.yaml").write_text("rules: []\n")
        run = self.failing(asked)
        a = agent(name="u-x", platform="codex")
        self.assertEqual(self.warm([a], run), ["failed"])
        self.assertEqual(self.warm([a], run, now=999_999), ["skipped"])
        self.assertEqual(len(self.ran), 1)
        (self.root / "rules.yaml").write_text("rules: []\n# a rule was added\n")
        self.assertEqual(self.warm([a], run, now=999_999), ["failed"])
        self.assertEqual(len(self.ran), 2)

    def test_a_turn_that_ran_clears_the_hold(self):
        a = agent(name="c1", platform="codex")
        self.warm([a], self.failing(["usage limit reached"]))
        orient.warm_hold_note(self.root, a, None, 1001)
        self.assertEqual(orient.warm_hold(self.root, a, 1002), "")

    def test_the_skip_keeps_the_agent_stale_so_its_next_start_orients_it(self):
        from umwayi import helpersession as hs
        run = self.failing(["usage limit reached"])
        self.warm([agent(name="c1", platform="codex")], run)
        self.warm([agent(name="c2", platform="codex")], run, now=1500)
        self.assertTrue(hs.is_stale(self.root, "c2", "codex"))


if __name__ == "__main__":
    unittest.main()
