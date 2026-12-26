"""G-0447 (owner, 2026-12-22: "include cursor grok and hermes, every helper that is on by default should be in use in all role
rotations"). The builder, tester and guide seats take the eligible helper that held that kind of seat longest ago. The project is a
planted root with made up agent names; nothing of umwayi's own agents.yaml is read."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import clienable, needsyou, rolerotation, roleseats

READERS = ("claude-code", "muse", "opencode", "copilot", "codex", "droid", "vibe", "cursor", "grok")  # nine helpers that start as readers
TESTERS = tuple(h for h in READERS if h != "muse")  # G-0487: a read only Muse agent runs no test
WRITERS = ("claude-code", "muse", "opencode", "copilot", "codex", "droid", "vibe", "cursor", "grok", "hermes")  # hermes builds only


def _row(name, plat, writes, work):
    extra = {"opencode": ["    provider: ollama", "    model: ollama/g"]}.get(plat, [])
    cmd = {"claude-code": "claude", "cursor": "agent"}.get(plat, plat)
    return ["  - name: " + name, "    platform: " + plat, "    command: " + cmd, f"    workdir: {work}"] + extra + (["    writes: true"] if writes else [])


LISTED = {"builder": ["w-claude-code", "w-codex"], "tester": ["r-claude-code", "r-codex"], "guide": ["r-claude-code", "r-codex"]}  # a project list of two or more names is extended (G-0451a)


class Planted(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "r"
        self.root.mkdir()
        work = Path(tmp.name) / "w"
        work.mkdir()
        lines = ["agents:"]
        for p in READERS:
            lines += _row("r-" + p, p, False, work)
        for p in WRITERS:
            lines += _row("w-" + p, p, p not in ("claude-code", "opencode"), work)
        (self.root / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.plat = needsyou._platforms(self.root)
        env = mock.patch.dict("os.environ", {roleseats.ALL_ENV: "1"})  # the container sets this word for every slice (G-0451a)
        env.start()
        self.addCleanup(env.stop)

    def draw(self, kind, listed, avoid=()):
        """One draw as the seats make it: the pool, the least recently used helper first, no helper twice in a row, then it is marked."""
        names = [n for n in roleseats.pool(self.root, kind, listed) if n not in avoid]
        ordered, _again = rolerotation.order(roleseats.lru(self.root, kind, names, self.plat.get),
                                             rolerotation.last_helpers(self.root).get(kind), self.plat.get)
        who = ordered[0]
        rolerotation.save(self.root, kind, who, self.plat[who])
        roleseats.mark(self.root, kind, self.plat[who])
        return who


class PoolTests(Planted):
    def test_who_is_in_which_pool(self):
        self.assertEqual({self.plat[n] for n in roleseats.eligible(self.root, "builder")}, set(WRITERS))
        for kind in ("tester", "guide"):
            helpers = {self.plat[n] for n in roleseats.eligible(self.root, kind)}
            self.assertEqual(helpers, set(TESTERS if kind == "tester" else READERS))
            self.assertNotIn("hermes", helpers, "hermes has no read only word, so it builds only")
        self.assertTrue(all(n.startswith("w-") for n in roleseats.eligible(self.root, "builder") if "muse" in n or "cursor" in n))
        self.assertFalse(any(n == "w-muse" for n in roleseats.eligible(self.root, "tester")), "a Muse agent that writes is no reader")

    def test_the_owners_list_keeps_its_order_and_the_rest_follow(self):
        got = roleseats.pool(self.root, "tester", ["r-codex", "r-claude-code"])
        self.assertEqual(got[:2], ("r-codex", "r-claude-code"))
        self.assertEqual({self.plat[n] for n in got}, set(TESTERS))
        self.assertEqual(roleseats.pool(self.root, "tester", []), (), "no list: the project has not opted in")

    def test_a_list_of_one_name_and_a_run_without_the_word_keep_the_owners_list(self):
        self.assertEqual(roleseats.pool(self.root, "guide", ["r-codex"]), ("r-codex",))
        with mock.patch.dict("os.environ", {roleseats.ALL_ENV: "0"}):
            self.assertEqual(roleseats.pool(self.root, "tester", ["r-codex", "r-claude-code"]), ("r-codex", "r-claude-code"))

    def test_a_switched_off_cli_is_not_drawn(self):
        with mock.patch.dict("os.environ", {clienable.env_name("cursor"): "0"}):
            self.assertNotIn("cursor", {self.plat[n] for n in roleseats.eligible(self.root, "tester", None)})


class RotationTests(Planted):
    def test_every_eligible_helper_is_seated_in_each_kind_before_any_repeats(self):
        for kind, helpers in (("builder", WRITERS), ("tester", TESTERS), ("guide", READERS)):
            seen = [self.plat[self.draw(kind, LISTED[kind])] for _ in range(len(helpers))]
            self.assertEqual(sorted(seen), sorted(helpers), kind)
            nxt = self.plat[self.draw(kind, LISTED[kind])]
            self.assertEqual(nxt, seen[0], "after a full round the one seated longest ago sits again")

    def test_a_helper_never_seated_goes_before_one_that_was(self):
        roleseats.mark(self.root, "tester", "codex")
        first = self.draw("tester", ["r-codex", "r-claude-code"])
        self.assertNotEqual(self.plat[first], "codex")

    def test_a_kind_does_not_count_the_other_kinds(self):
        roleseats.mark(self.root, "guide", "muse")
        self.assertEqual(roleseats.lru(self.root, "tester", ["r-muse", "r-codex"], self.plat.get), ["r-muse", "r-codex"])

    def test_a_helper_at_its_usage_limit_today_is_skipped(self):
        from deploy import judgelimit
        judgelimit.mark(self.root, "r-cursor")
        judgelimit.mark(self.root, "w-grok")
        self.assertNotIn("r-cursor", roleseats.pool(self.root, "tester", ["r-cursor", "r-codex"]))
        self.assertNotIn("w-grok", roleseats.eligible(self.root, "builder"))
        seen = {self.plat[self.draw("tester", ["r-codex", "r-claude-code"])] for _ in range(8)}
        self.assertEqual(seen, set(TESTERS) - {"cursor"})
        self.assertEqual(judgelimit.out_today(self.root), {"r-cursor", "w-grok"})

    def test_the_next_builder_after_a_failure_is_the_one_used_longest_ago(self):
        roleseats.mark(self.root, "builder", "codex")
        listed = [n for n in ("w-codex", "w-copilot", "w-cursor")]
        with mock.patch.object(needsyou.gs, "read_goal", return_value={"guide": "r-claude-code"}), \
             mock.patch.object(needsyou.gs, "read_task", return_value={}), \
             mock.patch.object(needsyou.gs, "task_roles", return_value={"builder": "w-claude-code", "tester": "r-muse"}):
            got = needsyou.next_builder(self.root, "G-1", "T-01", listed)
        self.assertNotEqual(self.plat[got], "codex")
        self.assertNotEqual(self.plat[got], "claude-code", "the platform that just failed is not tried again")

    def test_the_record_holds_helper_words_and_ticks_only(self):
        self.draw("builder", ["w-codex"])
        data = json.loads((self.root / rolerotation.FILE).read_text())
        self.assertEqual(set(data["used"]["builder"]), {"tick", "seen", "aseen", "days", "agents"})  # G-0504: and the seat counts of the day; G-0686d (R3-09): and the agent names per UTC day (helper words)


if __name__ == "__main__":
    unittest.main()
