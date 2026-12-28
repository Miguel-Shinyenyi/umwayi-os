"""G-0613: quieter and clearer log lines of the session store, the Bedrock proxy, the seed and the OpenCode warm up. Fakes only, no network."""
from __future__ import annotations

import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from deploy import bedrockproxy as bp, container, seed, sessionstore, snapshot
from tests.test_g0347c_seed_workdir import AGENTS, put
from tests.test_g0560_bedrock_proxy import GPT_PATH, LOCAL, ProxyBase


class StoreSummaryTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.base, ignore_errors=True))
        self.home, self.store = self.base / "home", self.base / "store"
        self.sess = self.home / "root" / ".umwayi" / "sessions"
        self.sess.mkdir(parents=True)
        self.lines, self.seen, self.t = [], {}, [0.0]

    def run_pass(self, force=False):
        return sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append, force=force, now=lambda: self.t[0])

    def test_one_summary_line_per_pass_and_none_when_nothing_changed(self):
        for n in ("a", "b", "c"):
            (self.sess / f"{n}.json").write_text("{}")
        self.assertEqual(self.run_pass(), 3)
        self.assertEqual(len(self.lines), 1)
        self.assertRegex(self.lines[0], r"^Session store: 3 unit\(s\) changed, 0 unchanged and skipped, \d+ KB\.$")
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(len(self.lines), 1, "an unchanged pass prints nothing")

    def test_the_slice_end_always_saves_what_changed(self):
        (self.sess / "a.json").write_text("{}")
        self.run_pass()
        (self.sess / "a.json").write_text('{"x": 1}')
        self.assertEqual(self.run_pass(force=True), 1)
        self.assertEqual((self.store / sessionstore.STORE / "root/.umwayi/sessions/a.json").read_text(), '{"x": 1}')

    def test_a_big_unit_is_not_copied_again_within_the_wait_but_is_at_the_end(self):
        rel = snapshot.SESSION_PATHS[0]
        big = self.home / rel
        big.mkdir(parents=True)
        (big / "one.bin").write_bytes(b"x" * (sessionstore.BIG_UNIT + 10))
        self.assertEqual(self.run_pass(), 1)
        (big / "one.bin").write_bytes(b"y" * (sessionstore.BIG_UNIT + 20))
        self.t[0] = 60.0
        self.assertEqual(self.run_pass(), 0, "changed a minute ago: waits")
        self.t[0] = sessionstore.BIG_EVERY_S + 1
        self.assertEqual(self.run_pass(), 0, "G-0681f: 10 bytes of change on a big unit now waits QUIET_EVERY_S, not BIG_EVERY_S")
        self.t[0] = sessionstore.QUIET_EVERY_S + 1
        self.assertEqual(self.run_pass(), 1)
        (big / "one.bin").write_bytes(b"z" * (sessionstore.BIG_UNIT + 30))
        self.t[0] += 1
        self.assertEqual(self.run_pass(force=True), 1, "the slice end never waits")


class CallLineTests(ProxyBase):
    def wait_for_calls(self, n):
        """The handler writes its line just after the client has its answer: wait for n lines."""
        for _ in range(100):
            if len([x for x in self.logs if " call " in x]) >= n:
                break
            time.sleep(0.05)

    def test_a_line_has_a_time_a_unique_number_the_model_and_the_run_word(self):
        for i in range(3):
            self.call(f"/model/{GPT_PATH}/converse-stream", token=f"{LOCAL}~runA")
        self.wait_for_calls(3)
        calls = [x for x in self.logs if " call " in x]
        self.assertEqual(len(calls), 3)
        for n, line in enumerate(calls, 1):
            self.assertRegex(line, rf"^Bedrock proxy: \d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d call {n} run runA .*converse-stream 200$")

    def test_parallel_calls_never_share_a_number(self):
        threads = [threading.Thread(target=self.call, args=(f"/model/{GPT_PATH}/converse",)) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.wait_for_calls(8)
        numbers = [re.search(r" call (\d+) ", x).group(1) for x in self.logs if " call " in x]
        self.assertEqual(sorted(map(int, numbers)), list(range(1, 9)))


class SeedTests(unittest.TestCase):
    def test_the_rewrites_are_one_line_with_a_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            store, home = base / "store", base / "home"
            root = home / "root"
            (root / ".git" / "info").mkdir(parents=True)
            put(store, "seed/agents.yaml", AGENTS)
            lines = []
            seed.apply(store, home, None, lambda *a: None, lines.append, "toy")
            seed.place(home, root, lines.append, "toy")
        self.assertEqual(len([x for x in lines if "key workdir was rewritten" in x]), 1)

    def test_a_second_seed_of_a_day_gets_its_own_backup_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(seed._backup_name(home, "2026-12-25"), "2026-12-25")
            (home / seed.BACKUP_DIR / "2026-12-25").mkdir(parents=True)
            self.assertEqual(seed._backup_name(home, "2026-12-25"), "2026-12-25-2")
            (home / seed.BACKUP_DIR / "2026-12-25-2").mkdir()
            self.assertEqual(seed._backup_name(home, "2026-12-25"), "2026-12-25-3")
            self.assertTrue((home / seed.BACKUP_DIR / "2026-12-25").is_dir(), "older backups stay")


class WarmTests(unittest.TestCase):
    def test_ok_agents_are_one_line_and_a_failure_keeps_its_own(self):
        names = [f"oc-{i}" for i in range(14)]
        with tempfile.TemporaryDirectory() as tmp:
            project = SimpleNamespace(home=tmp, user="u", id="p")
            lines = []
            n = container.warm_opencode_agents(project, lines.append, which=lambda x: "/usr/bin/opencode", runner=lambda *a: (0, 0),
                                               agents_of=lambda root: names, direct=True, clock=lambda: 0)
            self.assertEqual((n, lines), (14, ["OpenCode warm up: 14 agents ok (0 s)"]))
            lines.clear()
            codes = iter([1] + [0] * 13)
            n = container.warm_opencode_agents(project, lines.append, which=lambda x: "/usr/bin/opencode", runner=lambda *a: (next(codes), 0),
                                               agents_of=lambda root: names, direct=True, clock=lambda: 0)
            self.assertEqual(n, 13)
            self.assertEqual(lines, ["OpenCode warm up: oc-0 failed (0 s)", "OpenCode warm up: 13 agents ok (0 s)"])


if __name__ == "__main__":
    unittest.main()
