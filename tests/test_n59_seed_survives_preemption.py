"""n59 (e2e60): the seed marker on the Volume is written only when the placed files are in a snapshot that reached the Volume.

In e2e60 the container was preempted 23 s after `seed staged, 12 files`. The restart restored the older snapshot (no staged files), `.applied` was
already on the Volume and `.again` was gone, so nothing was staged again and the seed was lost. Real folders and the real snapshot save and restore:
no mock of the file steps. A boot is: restore the home when it is empty, `seed.apply`, then `seed.place` (the driver's prepare)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from deploy import seed, snapshot


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.store, self.home = base / "store", base / "home"
        self.lines = []
        self.restored = None
        self.write(self.store / "seed" / "rules.yaml", "new rules\n")
        self.write(self.store / "seed" / "agents.yaml", "new agents\n")
        self.write(self.store / "seed" / "queue.md", "seed queue\n")
        self.write(self.home / "root" / "rules.yaml", "old rules\n")
        self.write(self.home / "root" / "agents.yaml", "old agents\n")
        self.write(self.home / "root" / "queue.md", "my own queue\n")  # a file of the root: never overwritten
        (self.home / "root" / ".git" / "info").mkdir(parents=True)

    @staticmethod
    def write(path, text):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def again(self):
        self.write(self.store / "seed" / ".again", "")

    def volume(self, name):
        return (self.store / "seed" / name).exists()

    def text(self, name):
        return (self.home / "root" / name).read_text(encoding="utf-8")

    def snap(self):
        self.assertIsNotNone(snapshot.save(self.home, self.store))

    def wipe(self):
        shutil.rmtree(self.home)

    def boot(self, place=True):
        """One container start: the home is restored from the Volume when it is empty, then the seed steps."""
        self.restored = snapshot.restore(self.store, self.home) if not (self.home / "root").is_dir() else None
        self.home.mkdir(parents=True, exist_ok=True)
        self.lines.clear()
        got = seed.apply(self.store, self.home, None, lambda *a: None, self.lines.append, "toy", restored=bool(self.restored))
        if place:
            seed.place(self.home, self.home / "root", self.lines.append, "toy")
        return got


class Preempted(Case):
    def test_a_restart_from_the_older_snapshot_stages_again_and_the_root_gets_the_replaced_files(self):
        self.snap()  # the snapshot that the restart will restore: before the seed
        self.again()
        self.assertEqual(self.boot(place=False)["staged"], 3)  # staged, then the container is preempted
        self.assertFalse(self.volume(".applied"), "the marker must wait for a snapshot that holds the placed files")
        self.assertTrue(self.volume(".again"))
        self.wipe()
        got = self.boot()
        self.assertEqual(got["staged"], 3, self.lines)
        self.assertEqual((self.text("rules.yaml"), self.text("agents.yaml")), ("new rules\n", "new agents\n"))
        self.assertEqual(self.text("queue.md"), "my own queue\n")

    def test_a_kill_between_apply_and_the_snapshot_stages_again_and_changes_nothing_it_must_not(self):
        self.snap()
        self.again()
        self.boot()  # staged and placed in the container, but the end snapshot never reached the Volume
        self.assertFalse(self.volume(".applied"))
        self.write(self.home / "root" / "notes.md", "made after")  # lost with the container
        self.wipe()
        got = self.boot()
        self.assertEqual(got["staged"], 3)
        self.assertEqual(self.text("queue.md"), "my own queue\n")  # a file that is there stays
        self.assertEqual(self.text("rules.yaml"), "new rules\n")
        self.assertFalse((self.home / "root" / "notes.md").exists())


class Normal(Case):
    def test_a_normal_slice_stages_once_and_the_next_boot_stages_nothing(self):
        self.snap()
        self.again()
        self.boot()
        self.snap()  # the end snapshot of the slice
        self.wipe()
        self.assertIsNone(self.boot())  # the restored home holds the placed files: the marker is written now
        self.assertTrue(self.volume(".applied"))
        self.assertFalse(self.volume(".again"))
        self.assertTrue(any("marker written" in x and "applied" in x for x in self.lines), self.lines)
        self.assertFalse((self.home / ".seed").exists())
        self.snap()
        self.wipe()
        self.assertIsNone(self.boot())
        self.assertEqual(self.text("rules.yaml"), "new rules\n")

    def test_a_first_seed_without_the_again_marker_is_unchanged(self):
        self.snap()
        got = self.boot()
        self.assertEqual(got["staged"], 3)
        self.assertEqual((self.text("agents.yaml"), self.text("queue.md")), ("old agents\n", "my own queue\n"))  # never overwritten (rules.yaml is the tracked one: replaced)
        self.snap()
        self.wipe()
        self.assertIsNone(self.boot())
        self.assertTrue(self.volume(".applied"))
        self.assertIsNone(self.boot())

    def test_an_again_marker_added_after_the_stage_is_not_dropped_by_the_commit(self):
        self.snap()
        self.again()
        self.boot()
        self.snap()
        self.wipe()
        (self.store / "seed" / ".again").unlink()
        self.again()  # the owner asked again while the slice ran: a new marker
        self.boot(place=False)
        self.assertTrue(self.volume(".again"))

    def test_a_warm_second_slice_keeps_an_edited_rules_file_and_writes_the_marker(self):
        """(a) The container is reused: the home is not wiped, so nothing is restored. The end snapshot of the first slice holds the placed note."""
        self.again()
        self.boot()
        self.snap()  # the end snapshot of slice one reached the Volume
        self.write(self.home / "root" / "rules.yaml", "edited by an amendment\n")
        self.assertIsNone(self.boot())  # warm: restored is False
        self.assertFalse(self.restored)
        self.assertEqual(self.text("rules.yaml"), "edited by an amendment\n")
        self.assertTrue(self.volume(".applied"))
        self.assertFalse(self.volume(".again"))
        self.assertFalse((self.home / ".seed-pending").exists())
        self.assertTrue(any("marker written" in x for x in self.lines), self.lines)

    def test_a_warm_second_slice_whose_snapshot_failed_stages_nothing_and_keeps_the_edits(self):
        """(c) The end snapshot of the first slice did not reach the Volume (`snapshot_not_saved`): no proof. The warm home keeps its placed files and
        its edits, writes no marker, stages nothing, and tries the commit again at the next start."""
        self.again()
        self.boot()
        self.write(self.home / "root" / "rules.yaml", "edited by an amendment\n")
        self.assertIsNone(self.boot())
        self.assertEqual(self.text("rules.yaml"), "edited by an amendment\n")
        self.assertFalse(self.volume(".applied"))
        self.assertTrue(self.volume(".again"))
        self.assertTrue((self.home / ".seed-pending").exists())
        self.snap()  # a later snapshot does reach the Volume
        self.assertIsNone(self.boot())
        self.assertTrue(self.volume(".applied"))
        self.assertEqual(self.text("rules.yaml"), "edited by an amendment\n")

    def test_a_warm_start_with_an_older_snapshot_that_lacks_the_note_does_not_commit(self):
        self.snap()  # before the seed: no note in it
        self.again()
        self.boot()
        self.assertIsNone(self.boot())
        self.assertFalse(self.volume(".applied"))


class RosterWord(unittest.TestCase):
    """The diagnostic that hid it: a reader judge that the rules have no rule for was `not_eligible`; it is `rule_refused`."""

    def test_an_agent_the_rules_have_no_rule_for_is_rule_refused(self):
        import os
        from types import SimpleNamespace as NS
        from unittest import mock
        from deploy import shadow
        from umwayi import agents, clienable, roleseats

        def row(name, platform, provider=None, model="m", ro=False):
            return NS(name=name, platform=platform, provider=provider, model=model, models=(), aliases=(), kinds=None, writes=False,
                      timeout_minutes=60, read_only=ro, transport="cli")

        rows = [row("u-claude", "claude-code"), row("u-br", "opencode", "amazon-bedrock", "amazon-bedrock/openai.gpt-oss-120b-1:0", True)]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "rules.yaml").write_text("rules:\n  - id: agent-yes\n    title: t\n    text: t\n    verdict: yes\n    matchers:\n      type: agent_run\n      agent: [u-claude]\n")
        (root / "credits.yaml").write_text("version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    left_uu: 12000\n    read: 2026-12-23\n")
        env = {**os.environ, clienable.env_name("bedrock-judges"): "1"}
        with mock.patch.object(agents, "load", lambda r: list(rows)), mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(clienable, "agent_is_on", lambda p, e=None, provider=None: True), \
                mock.patch.object(shadow, "rule_closed", lambda r, names: set()):  # the wrapper of shadow is not the source of the list
            self.assertEqual(roleseats.rules_closed(str(root), ["u-claude", "u-br"]), {"u-br"})
            self.assertEqual(shadow.roster_left_out(str(root), ["u-claude"]), {"u-br": "rule_refused"})


if __name__ == "__main__":
    unittest.main()
