"""The story of a pull request as a video (the owner, 2026-12-12): a switch the owner turns on and off, a script in the
pull request text made from the builder's own story, and a free local clip. No test starts vhs or asks GitHub."""
import dataclasses
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, rootstate, storyclip
from deploy import projects as pj
from umwayi import goalpr

STORY = ("Before this change a stopped task gave no reason, so the owner had to open three files to learn why work had ended. "
         "That cost a morning each time it happened, and it happened most weeks.\n\n"
         "Think of a train that halts between two stations and the driver says nothing. The riders do not know whether to wait "
         "or to walk. Now the driver reads out the reason over the speaker as soon as the train stops, in one plain sentence.\n\n"
         "The picture stops being true in one place: a driver can see the track ahead, and umwayi only reports the reason it wrote "
         "down at the time, which may be less than the whole cause.\n\n"
         "It does not start the task again, and it does not change which tasks stop. It only says why, where the owner looks first.")
TASKFILE = {"packet": {"goal": "Make a stopped task say why it stopped.", "checks": ["one", "two"], "budget_uu": 300},
            "tip": "a" * 40, "spent_uu": 170}
GOALFILE = {"builder": "u-builder", "tester": "u-tester", "guide": "u-guide2"}


def body(story=STORY, video=True, packet_goal=None):
    t = TASKFILE if packet_goal is None else {**TASKFILE, "packet": {**TASKFILE["packet"], "goal": packet_goal}}
    return goalpr.pr_text("G-0012", "T-01", t, GOALFILE, ((1, "pass"), (2, "pass")), 5, story=story, video=video)[1]


class ScriptTests(unittest.TestCase):
    def test_the_switch_adds_a_script_made_from_the_builders_story_and_off_adds_nothing(self):
        self.assertNotIn(goalpr.VIDEO_HEAD, body(video=False))
        self.assertNotIn(goalpr.VIDEO_HEAD, goalpr.pr_text("G-0012", "T-01", TASKFILE, GOALFILE, (), 5, story=STORY)[1])  # off by default
        on = body()
        title, captions = storyclip.scenes_of(on)
        self.assertEqual(title, "Make a stopped task say why it stopped.")
        self.assertEqual(len(captions), 4)
        self.assertEqual(captions[1], "Think of a train that halts between two stations and the driver says nothing.")
        self.assertTrue(all(len(c) <= goalpr.VIDEO_CAPTION for c in captions))
        self.assertIn("Made with AI", on)
        self.assertIn("posting it is the owner's act", on)
        self.assertLess(on.index("## Story"), on.index(goalpr.VIDEO_HEAD))
        self.assertLess(on.index(goalpr.VIDEO_HEAD), on.index("## How it was built"))

    def test_no_usable_story_no_script_and_a_banned_word_on_screen_no_script(self):
        self.assertNotIn(goalpr.VIDEO_HEAD, body(story="Too short."))          # the fixed story is never made into a video
        banned = STORY.replace("Think of a train that halts", "Think of an enforced train that halts")
        self.assertNotIn(goalpr.VIDEO_HEAD, body(story=banned))                # the owner's rule for every video
        self.assertNotIn(goalpr.VIDEO_HEAD, body(packet_goal="Make the sandboxed start say why."))
        self.assertIn("Think of an enforced train", body(story=banned))        # the story itself stays in the text

    def test_the_real_pr_story_check_still_passes(self):
        from tools import pr_story
        self.assertEqual(pr_story.check("pull_request", body())[0], [])


class ClipTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-storyclip-")
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "clips"
        self.said = []

    def test_the_files_only_print_the_builders_words_and_every_scene_says_made_with_ai(self):
        tricky = body(story=STORY.replace("Think of a train", "Think of $(rm -rf x); a train"))
        path = storyclip.make(7, tricky, self.out, which=lambda name: None, say=self.said.append)
        self.assertTrue(path.endswith("story.tape"))
        work = self.out / "pr-7"
        show = (work / "show.sh").read_text(encoding="utf-8")
        self.assertNotIn("rm -rf", show)                       # the words are in text files the script prints
        self.assertNotIn("rm -rf", (work / "story.tape").read_text(encoding="utf-8"))
        scenes = sorted(work.glob("scene-*.txt"))
        self.assertEqual(len(scenes), 4)
        for s in scenes:
            text = s.read_text(encoding="utf-8")
            self.assertIn("Made with AI", text)
            self.assertIn("pull request #7", text)
            self.assertTrue(all(len(line) <= storyclip.WIDTH + 12 for line in text.splitlines()))
        self.assertIn("vhs is not installed", self.said[-1])

    def test_with_vhs_the_tape_is_run_and_a_clip_that_is_not_there_is_said(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            (self.out / "pr-8.mp4").write_bytes(b"x" * 10)
            return types.SimpleNamespace(returncode=0)

        made = storyclip.make(8, body(), self.out, run=run, which=lambda name: "/usr/local/bin/vhs", say=self.said.append)
        self.assertEqual((made, calls[0][0]), (str(self.out / "pr-8.mp4"), "/usr/local/bin/vhs"))
        self.assertIn("posting is the owner's act", self.said[-1])
        failed = storyclip.make(9, body(), self.out, run=lambda argv, **kw: types.SimpleNamespace(returncode=1),
                                which=lambda name: "/usr/local/bin/vhs", say=self.said.append)
        self.assertTrue(failed.endswith("story.tape"))
        self.assertIn("vhs did not make a clip", self.said[-1])

    def test_a_text_with_no_script_makes_nothing_and_the_command_says_so(self):
        self.assertIsNone(storyclip.make(5, body(video=False), self.out, say=self.said.append))
        self.assertFalse(self.out.exists())
        self.assertEqual(storyclip.main(["5", "--out", str(self.out)], out=self.said.append, body=body(video=False)), 2)
        self.assertEqual(storyclip.main(["x"], out=self.said.append), 64)
        self.assertEqual(storyclip.main(["5", "--where", "x"], out=self.said.append), 64)


class SwitchTests(unittest.TestCase):
    GOOD = {"id": "toy", "kind": "hackathon", "repo": "https://github.com/someone/toy", "branch_prefix": "umwayi/",
            "volume": "umwayi-project-toy", "queue_file": "queue.md", "daily_cap_uu": 100, "schedule": "0 */6 * * *",
            "enabled": False, "licence": "MIT"}

    def parse(self, **more):
        import json
        own = dict(self.GOOD, id="self", kind="self", repo="https://github.com/someone/tool", volume="umwayi-project-self")
        own.pop("licence")
        return pj.find(pj.parse(json.dumps({"version": 1, "projects": [own, dict(self.GOOD, **more)]})), "toy")

    def test_the_switch_is_off_until_the_owner_turns_it_on(self):
        self.assertFalse(self.parse().story_video)
        self.assertTrue(self.parse(story_video=True).story_video)
        for bad in ("yes", 1, None):
            with self.assertRaises(pj.ProjectsError, msg=bad):
                self.parse(story_video=bad)
        self.assertTrue(all(p.story_video is False for p in pj.load()))

    def driver(self, on):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-storyclip-")
        self.addCleanup(tmp.cleanup)
        self.said = []
        return driver.Driver(self.parse(story_video=on), Path(tmp.name), out=self.said.append, today=lambda: "2026-12-12",
                             environ={"UMWAYI_STORY_VIDEO": "1"}, sleep=lambda s: None)  # a stray variable does not turn it on

    def test_the_loop_is_told_only_when_the_switch_is_on(self):
        for on, want in ((True, "1"), (False, None)):
            d = self.driver(on)
            seen = []
            d._start = lambda env: seen.append(env.get("UMWAYI_STORY_VIDEO")) or [types.SimpleNamespace(poll=lambda: 0, returncode=0), [], types.SimpleNamespace(join=lambda t: None)]
            d.once(10 ** 9, 10 ** 9)
            self.assertEqual(seen, [want])

    def test_after_a_slice_one_clip_is_made_for_a_pull_request_in_review_and_never_twice(self):
        state = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "merged"}, (),
                                    {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 9})
        made = []

        def make(number, text, out, say):
            made.append(number)
            (Path(out) / f"pr-{number}").mkdir(parents=True)

        with mock.patch.object(rootstate, "read", return_value=state):
            off = self.driver(False)
            self.assertEqual((off.make_clip(body_of=lambda r, n: body(), make=make), made), (0, []))
            d = self.driver(True)
            self.assertEqual((d.make_clip(body_of=lambda r, n: body(), make=make), made), (1, [7]))
            self.assertEqual((d.make_clip(body_of=lambda r, n: body(), make=make), made), (0, [7]))  # not twice; 9 is merged
            other = self.driver(True)
            self.assertEqual(other.make_clip(body_of=lambda r, n: body(video=False), make=make), 0)   # no script: passed over
            self.assertEqual(other.make_clip(body_of=lambda r, n: 1 / 0, make=make), 0)               # and not asked about again


if __name__ == "__main__":
    unittest.main()
