"""G-0724c (E49-07, e2e49): u-vibe was silent as a judge, called every check unclear as a tester (`the folder is not a Git repository`).
(1) a vibe session resumed in another folder is made again here (the cause of the tester fault), (2) a read only seat is not drawn for a helper
whose judge probe did not pass in this slice, (3) the skip line is said once per slice, (4) the probe tells its outcome to the record.
Fakes only: no network, no helper CLI, no subprocess."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from deploy import judgeprobe
from umwayi import helpersession, roleseats

LOADED = [SimpleNamespace(name="u-vibe", platform="vibe", provider=None), SimpleNamespace(name="u-codex", platform="codex", provider=None)]


def stamp(root, value):
    p = Path(root) / roleseats.SLICE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{"slice": "%s"}\n' % value)


class VibeFolder(unittest.TestCase):
    def test_vibe_is_a_folder_platform(self):
        self.assertIn("vibe", helpersession.FOLDER_PLATFORMS)

    def test_a_vibe_session_made_in_the_agent_folder_is_not_resumed_in_a_worktree(self):
        with tempfile.TemporaryDirectory() as d:
            with helpersession.use(d, "u-vibe", "vibe", wait_s=0) as first:
                self.assertTrue(first.note_start(cli_id="0f2b7c1e-1111-4222-8333-444455556666", folder="/w/agentwork"))
            with helpersession.use(d, "u-vibe", "vibe", wait_s=0) as second:
                self.assertTrue(second.made_elsewhere("/w/wt/g-1", "/w/agentwork"))
                self.assertFalse(second.made_elsewhere("/w/agentwork", "/w/agentwork"))


class SeatNeedsProbe(unittest.TestCase):
    def test_a_failed_probe_leaves_the_helper_out_of_the_read_only_seats_only(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d, "s1")
            self.assertEqual(roleseats.probe_gone(d, "tester", LOADED), {})  # nothing recorded: nothing is skipped
            self.assertTrue(roleseats.probe_note(d, "vibe", "silent", "no_tag_line"))
            self.assertTrue(roleseats.probe_note(d, "codex", "ok", ""))
            for kind in ("tester", "guide", "judge"):
                self.assertEqual(roleseats.probe_gone(d, kind, LOADED), {"u-vibe": "no_tag_line"})
            self.assertEqual(roleseats.probe_gone(d, "builder", LOADED), {})
            self.assertIn("u-vibe", roleseats.draw_gone(d, "tester", loaded=LOADED))
            self.assertNotIn("u-vibe", roleseats.draw_gone(d, "builder", loaded=LOADED))
            self.assertNotIn("u-codex", roleseats.draw_gone(d, "tester", loaded=LOADED))

    def test_a_pass_in_the_same_slice_and_a_new_slice_clear_it(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d, "s1")
            roleseats.probe_note(d, "vibe", "failed", "fault")
            self.assertEqual(roleseats.probe_gone(d, "judge", LOADED), {"u-vibe": "fault"})
            stamp(d, "s2")
            self.assertEqual(roleseats.probe_gone(d, "judge", LOADED), {})
            roleseats.probe_note(d, "vibe", "silent", "no_tag_line")
            roleseats.probe_note(d, "vibe", "ok", "")
            self.assertEqual(roleseats.probe_gone(d, "judge", LOADED), {})

    def test_the_skip_line_is_said_once_per_slice(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d, "s1")
            roleseats.probe_note(d, "vibe", "silent", "no_tag_line")
            want = "Seat u-vibe is skipped as tester: probe not passed (no_tag_line)"
            self.assertEqual(roleseats.probe_skip_lines(d, "tester", ["u-vibe", "u-codex"], LOADED), [want])
            self.assertEqual(roleseats.probe_skip_lines(d, "tester", ["u-vibe"], LOADED), [])
            stamp(d, "s2")
            roleseats.probe_note(d, "vibe", "silent", "no_tag_line")
            self.assertEqual(roleseats.probe_skip_lines(d, "tester", ["u-vibe"], LOADED), [want])


class ProbeRecords(unittest.TestCase):
    def test_step_tells_the_record_each_outcome(self):
        got = []
        replies = {"vibe": (True, "", "no verdict here"), "codex": (True, "", "")}
        judgeprobe.step(lambda line: None, ["vibe", "codex"], lambda c: "/bin/" + c, lambda c, f, p: [f, p],
                        lambda c, argv: replies[c], lambda: 0, 100, "prompt", record=lambda c, k, w: got.append((c, k, w)))
        kinds = {c: k for c, k, w in got}
        self.assertEqual(kinds, {"vibe": "silent", "codex": "silent"})
        self.assertTrue(all(w for c, k, w in got))


if __name__ == "__main__":
    unittest.main()
