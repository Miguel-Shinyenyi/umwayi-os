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


LINK = "https://github.com/someone/tool/pull/7"


class ScriptTests(unittest.TestCase):
    def test_the_switch_adds_a_script_made_from_the_builders_story_and_off_adds_nothing(self):
        off = body(video=False)
        self.assertNotIn(goalpr.VIDEO_HEAD, off)
        self.assertIn("Video: none, videos are off in units.yaml.", off)
        self.assertNotIn(goalpr.VIDEO_HEAD, goalpr.pr_text("G-0012", "T-01", TASKFILE, GOALFILE, (), 5, story=STORY)[1])  # off by default
        on = body()
        title, captions = storyclip.scenes_of(on)
        self.assertEqual(title, "Make a stopped task say why it stopped.")
        self.assertEqual(len(captions), 4)
        self.assertTrue(captions[0].startswith("Before this change a stopped task gave no reason"))  # the hook: what was missing
        self.assertEqual(captions[1], "Think of a train that halts between two stations and the driver says nothing. "
                                      "The riders do not know whether to wait or to walk.")
        self.assertTrue(captions[-1].startswith("It does not start the task again"))               # last: what it does not do
        self.assertTrue(all(len(c) <= goalpr.VIDEO_CAPTION for c in captions))
        self.assertIn("Made with AI", on)
        self.assertIn("posting it is the owner's act", on)
        self.assertIn("Video: on.", on)
        self.assertLess(on.index("## Story"), on.index(goalpr.VIDEO_HEAD))
        self.assertLess(on.index(goalpr.VIDEO_HEAD), on.index("## How it was built"))

    def test_no_usable_story_no_script_and_a_banned_word_on_screen_no_script(self):
        short = body(story="Too short.")
        self.assertNotIn(goalpr.VIDEO_HEAD, short)                             # the fixed story is never made into a video
        self.assertIn("Video: none, the builder wrote no usable story", short)  # a skipped video says why
        banned = STORY.replace("Think of a train that halts", "Think of an enforced train that halts")
        self.assertNotIn(goalpr.VIDEO_HEAD, body(story=banned))                # the owner's rule for every video
        self.assertIn("Video: none, a word on screen is not allowed", body(story=banned))
        self.assertNotIn(goalpr.VIDEO_HEAD, body(packet_goal="Make the sandboxed start say why."))
        self.assertIn("Think of an enforced train", body(story=banned))        # the story itself stays in the text

    def test_the_real_pr_story_check_still_passes(self):
        from tools import pr_story
        self.assertEqual(pr_story.check("pull_request", body())[0], [])


class CardTests(unittest.TestCase):
    def cards(self, text=None):
        return storyclip.cards_of(storyclip.scenes_of(text or body())[1], 7, LINK)

    def test_a_card_is_a_few_large_words_and_the_clip_ends_on_the_pull_request_and_its_link(self):
        cards = self.cards()
        for lines in cards:
            self.assertLessEqual(len(lines), storyclip.CARD_LINES)
            self.assertTrue(all(len(line) <= storyclip.TEXT_COLS for line in lines), lines)
        for lines in cards[:-2]:
            self.assertLessEqual(len(" ".join(lines).split()), storyclip.CARD_WORDS)  # under six words a second
        self.assertEqual(cards[0][0], "Before this change")                           # frame 1 is the pain, not a title card
        self.assertEqual(cards[-2], ["Read the change:", "pull request #7"])
        self.assertEqual("".join(cards[-1]), "github.com/someone/tool/pull/7")
        self.assertLessEqual(len(cards), storyclip.MAX_CARDS)
        odd = storyclip.cards_of(["One two three."], 7, "https://evil.example/x")      # only a GitHub pull request link is shown
        self.assertEqual(odd[-1], ["It is on GitHub.", "The link is with", "this video."])

    def test_the_clip_is_between_the_lengths_and_changes_often_enough(self):
        for count in (4, 12, 17, 21, 32):
            steps, each, seconds = storyclip.plan(count)
            self.assertGreaterEqual(60 / each, 33, count)        # more than the 30 changes a minute the parameters ask for
            self.assertLessEqual(storyclip.CARD_WORDS / each, 6)  # six words a second at most
            self.assertLess(seconds, storyclip.MAX_S)
        self.assertGreaterEqual(storyclip.plan(14)[2], storyclip.MIN_S)   # a short story gets the slower card
        self.assertEqual(storyclip.plan(14)[0], storyclip.SLOW_STEPS)
        self.assertEqual(storyclip.plan(21)[0], storyclip.STEPS)

    def test_words_that_may_not_be_filmed_are_named(self):
        ok = ["The driver says nothing.", "pull request #7"]
        self.assertIsNone(storyclip.problem(ok, user="someone-else"))
        for text, word in (("It is now enforced.", "banned_word"), ("A Sandboxed run", "banned_word"),
                           ("see /Users/a/b", "home_path"), ("in ~/work", "home_path"), ("write to a@b.org", "email"),
                           ("write to a (at) b.org", "email"), ("by jdoe today", "user_name"), ("made at Acme Corp", "blocklist")):
            self.assertEqual(storyclip.problem(ok + [text], user="jdoe", blocked=("acme corp",)), word, text)
        self.assertIsNone(storyclip.problem(["the jdoes came"], user="jdoe"))  # a whole word only

    def test_no_control_character_reaches_the_terminal(self):
        dirty = body().replace("Think of a train", "Think of \x1b[31ma\x07 train")
        text = " ".join(" ".join(lines) for lines in self.cards(dirty))
        self.assertTrue(text.isprintable())


class AuditTests(unittest.TestCase):
    GOOD = dict(dur=34.0, w=1080, h=1920, fps=30.0, bit_rate=3486000, diffs=[12, 3, 3] * 22, mean_vol=-20.5)

    def rows(self, **change):
        return storyclip.audit_rows(**dict(self.GOOD, **change))

    def test_a_file_inside_every_limit_passes_and_each_limit_is_a_check_of_its_own(self):
        self.assertEqual(storyclip.failed(self.rows()), [])
        self.assertEqual(len(self.rows()), 8)
        for change, name in ((dict(dur=61.0), "VP-1 length s"), (dict(fps=25.0), "VP-2 frame rate"),
                             (dict(diffs=[12] + [3] * 65), "VP-3 changes per min"), (dict(diffs=[12, 0.5, 3] * 22), "VP-3 still share"),
                             (dict(diffs=[1, 1, 1, 1, 1, 1] + [12, 3, 3] * 20), "VP-4 motion in first 3 s"),
                             (dict(mean_vol=None), "VP-8 mean volume dB"), (dict(mean_vol=-31.7), "VP-8 mean volume dB"),
                             (dict(w=1280, h=720), "VP-7 size"), (dict(bit_rate=285000), "VP-2 video kbps")):
            bad = storyclip.failed(self.rows(**change))
            self.assertEqual(len(bad), 1, change)
            self.assertTrue(bad[0].startswith(name), bad)

    def test_the_limits_are_the_owners_for_a_short_video(self):
        self.assertEqual(storyclip.SHORT, {"max_s": 60, "fps": 30, "changes": 30, "still": 0.15, "first3": 1,
                                           "vol": (-24.0, -14.0), "size": (1080, 1920), "kbps": 2500})

    def test_a_file_that_cannot_be_measured_is_none(self):
        self.assertIsNone(storyclip.audit("x.mp4", tools={}))
        broken = lambda argv, **kw: types.SimpleNamespace(stdout=b"", stderr="")  # noqa: E731
        self.assertIsNone(storyclip.audit("x.mp4", run=broken, tools={"ffmpeg": "/x/ffmpeg", "ffprobe": "/x/ffprobe"}))


class ClipTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-storyclip-")
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "clips"
        self.said, self.calls = [], []

    def tools(self, name):
        return f"/usr/local/bin/{name}"

    def render(self, argv, cwd=None, **kw):
        self.calls.append(argv)
        if argv[0].endswith("ffmpeg"):
            (Path(cwd) / "clip.mp4").write_bytes(b"x" * 10)
        return types.SimpleNamespace(returncode=0)

    def make(self, text=None, **kw):
        args = dict(link=LINK, run=self.render, which=self.tools, say=self.said.append, user="nobody",
                    check=lambda path: storyclip.audit_rows(**AuditTests.GOOD))
        args.update(kw)
        return storyclip.make(7, text or body(), self.out, **args)

    def test_the_files_only_print_the_builders_words_and_every_card_says_made_with_ai(self):
        tricky = body(story=STORY.replace("Think of a train", "Think of $(rm -rf x); a train"))
        self.assertIsNone(self.make(tricky, which=lambda name: None))   # no tools: the files are written, nothing is handed over
        work = self.out / "pr-7"
        show = (work / "show.sh").read_text(encoding="utf-8")
        tape = (work / "story.tape").read_text(encoding="utf-8")
        for text in (show, tape):
            self.assertNotIn("rm -rf", text)       # the words are in text files that the script prints
            self.assertNotIn(str(self.out), text)  # and no path of this computer is in what is filmed or typed
        self.assertIn("rm -rf", "".join(p.read_text(encoding="utf-8") for p in work.glob("card-*.txt")))
        self.assertIn('cat "card-$1.txt"', show)
        self.assertIn("cat foot.txt", show)
        self.assertIn("Made with AI", (work / "foot.txt").read_text(encoding="utf-8"))
        self.assertIn("PR #7", (work / "head.txt").read_text(encoding="utf-8"))
        for line in ("Set Width 1080", "Set Height 1920", "Set Framerate 30", 'Type "bash show.sh"', "Hide"):
            self.assertIn(line, tape)
        self.assertIn("video: estimate 0 units (local render, free)", self.said[0])   # the estimate comes before the render
        self.assertIn("video: none, vhs, ffmpeg, ffprobe not installed", self.said[-1])

    def test_a_clip_that_passes_the_audit_is_handed_over(self):
        made = self.make()
        self.assertEqual(made, str(self.out / "pr-7.mp4"))
        self.assertTrue(Path(made).is_file())
        self.assertEqual([c[0] for c in self.calls], ["/usr/local/bin/vhs", "/usr/local/bin/ffmpeg"])
        encode = self.calls[1]
        for pair in (("-r", "30"), ("-b:v", "3500k"), ("-g", "1")):
            self.assertEqual(encode[encode.index(pair[0]) + 1], pair[1])
        self.assertIn("all 8 audit checks pass", self.said[-1])
        self.assertIn("posting is the owner's act", self.said[-1])

    def test_a_clip_that_fails_the_audit_is_not_handed_over_and_the_check_is_named(self):
        slow = lambda path: storyclip.audit_rows(**dict(AuditTests.GOOD, fps=10.0, mean_vol=-31.7))  # noqa: E731
        self.assertIsNone(self.make(check=slow))
        self.assertFalse((self.out / "pr-7.mp4").exists())
        self.assertTrue((self.out / "pr-7" / "refused.mp4").is_file())
        self.assertIn("fails the audit and is not handed over: VP-2 frame rate (10.0, want >= 30); VP-8 mean volume dB", self.said[-1])
        self.assertIsNone(self.make(check=lambda path: None))
        self.assertIn("it could not be measured", self.said[-1])

    def test_a_refused_word_or_a_render_with_no_file_makes_nothing(self):
        self.assertIsNone(self.make(user="driver"))                       # the story names this computer's user
        self.assertIn("video: none, a word on screen is not allowed (user_name)", self.said[-1])
        self.assertEqual((self.calls, self.out.exists()), ([], False))    # nothing was written or rendered
        self.assertIsNone(self.make(blocked=("train",)))
        self.assertIn("(blocklist)", self.said[-1])
        self.assertIsNone(self.make(run=lambda argv, **kw: types.SimpleNamespace(returncode=1)))
        self.assertIn("did not make a file", self.said[-1])

    def test_a_text_with_no_script_makes_nothing_and_the_command_says_so(self):
        self.assertIsNone(self.make(body(video=False)))
        self.assertIn("video: none, pull request #7 has no video script", self.said[-1])
        self.assertFalse(self.out.exists())
        self.assertEqual(storyclip.main(["5", "--out", str(self.out)], out=self.said.append, pull=(body(video=False), LINK)), 2)
        self.assertEqual(storyclip.main(["x"], out=self.said.append), 64)
        self.assertEqual(storyclip.main(["5", "--where", "x"], out=self.said.append), 64)
        self.assertEqual(storyclip.main(["--audit", "x.mp4"], out=self.said.append,
                                        check=lambda path: storyclip.audit_rows(**AuditTests.GOOD)), 0)
        self.assertEqual(storyclip.main(["--audit", "x.mp4"], out=self.said.append,
                                        check=lambda path: storyclip.audit_rows(**dict(AuditTests.GOOD, fps=10.0))), 2)
        self.assertTrue(self.said[-1].startswith("PASS") or any(line.startswith("FAIL  VP-2 frame rate") for line in self.said))


UNITS = "version: 1\nvideo:\n  mode: {mode}\n  per_video: {per_video}\n  per_day: 100\n"


class SwitchTests(unittest.TestCase):
    """The switch is the owner's video line in units.yaml: mode on or off, a cap per video and a cap per day."""
    GOOD = {"id": "toy", "kind": "hackathon", "repo": "https://github.com/someone/toy", "branch_prefix": "umwayi/",
            "volume": "umwayi-project-toy", "queue_file": "queue.md", "daily_cap_uu": 100, "schedule": "0 */6 * * *",
            "enabled": False, "licence": "MIT"}

    def parse(self):
        import json
        own = dict(self.GOOD, id="self", kind="self", repo="https://github.com/someone/tool", volume="umwayi-project-self")
        own.pop("licence")
        return pj.find(pj.parse(json.dumps({"version": 1, "projects": [own, self.GOOD]})), "toy")

    def root(self, text=None):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-storyclip-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "root"
        root.mkdir()
        if text is not None:
            (root / "units.yaml").write_text(text, encoding="utf-8")
        return root

    def test_videos_are_off_until_the_video_line_of_units_yaml_says_on_within_its_caps(self):
        word = lambda text: goalpr.video_word(self.root(text), "2026-12-12")  # noqa: E731
        self.assertEqual(word(None), "video_off")                                  # no units file
        self.assertEqual(word("version: 1\n"), "video_off")                        # no video line
        self.assertEqual(word(UNITS.format(mode="off", per_video=50)), "video_off")
        self.assertEqual(word(UNITS.format(mode="on", per_video=0)), "video_off")   # a cap of 0 is off
        self.assertEqual(word(UNITS.format(mode="on", per_video=50)), "within_cap")
        self.assertEqual(word("version: 1\nvideo: yes\n"), "video_off")           # a file with a problem: no video on a guess
        self.assertEqual(goalpr.VIDEO_COST_UU, 0)                                  # a local render; a paid one would need its figure here

    def driver(self, on):
        root = self.root(UNITS.format(mode="on" if on else "off", per_video=50))
        self.said = []
        return driver.Driver(self.parse(), root.parent, out=self.said.append, today=lambda: "2026-12-12", sleep=lambda s: None)

    def test_after_a_slice_one_clip_is_made_for_a_pull_request_in_review_and_never_twice(self):
        state = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "merged"}, (),
                                    {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 9})
        made = []

        def make(number, text, out, link=None, say=print, blocked=()):
            made.append((number, link))
            say("video: on.")
            return str(Path(out) / f"pr-{number}.mp4")

        pull = lambda root, number: (body(), LINK)  # noqa: E731
        with mock.patch.object(rootstate, "read", return_value=state):
            off = self.driver(False)
            self.assertEqual((off.make_clip(pull_of=pull, make=make), made), (0, []))
            d = self.driver(True)
            self.assertEqual((d.make_clip(pull_of=pull, make=make), made), (1, [(7, LINK)]))
            self.assertIn("Project toy: video: on.", self.said)
            self.assertEqual((d.make_clip(pull_of=pull, make=make), made), (0, [(7, LINK)]))  # not twice; 9 is merged
            other = self.driver(True)
            self.assertEqual(other.make_clip(pull_of=lambda r, n: (body(video=False), LINK), make=make), 0)  # no script
            self.assertEqual(other.make_clip(pull_of=lambda r, n: 1 / 0, make=make), 0)                      # and not asked again
            refused = self.driver(True)
            self.assertEqual(refused.make_clip(pull_of=pull, make=lambda *a, **kw: None), 0)  # not handed over: counted as none
            self.assertEqual(refused.make_clip(pull_of=lambda r, n: 1 / 0, make=make), 0)     # a pull request never waits for it

    def retry_state(self):
        return rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "in review"}, (),
                                   {("G-0001", "T-01"): 7})

    def handing_make(self, made):
        def make(number, text, out, link=None, say=print, blocked=()):
            made.append((number, link))
            say("video: on.")
            return str(Path(out) / f"pr-{number}.mp4")
        return make

    def test_after_one_failed_read_the_next_make_clip_reads_the_same_pull_request_again(self):
        reads, made = [], []
        def pull(root, number):
            reads.append(number)
            if len(reads) == 1:
                return None  # the first read failed
            return (body(), LINK)
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            self.assertEqual(d.make_clip(pull_of=pull, make=self.handing_make(made)), 0)
            self.assertEqual((reads, made), ([7], []))
            self.assertEqual(d.make_clip(pull_of=pull, make=self.handing_make(made)), 1)
            self.assertEqual((reads, made), ([7, 7], [(7, LINK)]))

    def test_a_pull_request_whose_read_failed_twice_is_not_read_a_third_time(self):
        reads = []
        def pull(root, number):
            reads.append(number)
            return None
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            self.assertEqual(d.make_clip(pull_of=pull, make=self.handing_make([])), 0)
            self.assertEqual(d.make_clip(pull_of=pull, make=self.handing_make([])), 0)
            self.assertEqual(reads, [7, 7])
            self.assertEqual(d.make_clip(pull_of=pull, make=self.handing_make([])), 0)
            self.assertEqual(reads, [7, 7])  # never a third time

    def test_no_script_made_or_refused_is_not_read_again(self):
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            self.assertEqual(d.make_clip(pull_of=lambda r, n: (body(video=False), LINK),
                                         make=self.handing_make([])), 0)  # no video script
            def boom(root, number):
                raise AssertionError("a pull request with no script is final")
            self.assertEqual(d.make_clip(pull_of=boom, make=self.handing_make([])), 0)
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            self.assertEqual(d.make_clip(pull_of=lambda r, n: (body(), LINK),
                                         make=self.handing_make([])), 1)  # made
            def boom(root, number):
                raise AssertionError("a made clip is final")
            self.assertEqual(d.make_clip(pull_of=boom, make=self.handing_make([])), 0)
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            self.assertEqual(d.make_clip(pull_of=lambda r, n: (body(), LINK),
                                         make=lambda *a, **kw: None), 0)  # refused
            def boom(root, number):
                raise AssertionError("a refused clip is final")
            self.assertEqual(d.make_clip(pull_of=boom, make=self.handing_make([])), 0)

    def test_a_failed_read_returns_zero_without_raising(self):
        def pull(root, number):
            raise RuntimeError("GitHub could not be asked")
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            self.assertEqual(d.make_clip(pull_of=pull, make=self.handing_make([])), 0)
            reads = []
            def then_ok(root, number):
                reads.append(number)
                return (body(), LINK)
            self.assertEqual(d.make_clip(pull_of=then_ok, make=self.handing_make([])), 1)  # tried once more
            self.assertEqual(reads, [7])

    def test_final_pull_requests_are_not_read_again_counted(self):
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            reads1, made1 = [], []
            def pull1(root, number):
                reads1.append(number)
                return (body(video=False), LINK)
            self.assertEqual(d.make_clip(pull_of=pull1, make=self.handing_make(made1)), 0)
            self.assertEqual(reads1, [7])
            reads2, made2 = [], []
            def pull2(root, number):
                reads2.append(number)
                return (body(), LINK)
            self.assertEqual(d.make_clip(pull_of=pull2, make=self.handing_make(made2)), 0)
            self.assertEqual(reads2, [])
            self.assertEqual(made2, [])
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            reads1, made1 = [], []
            def pull3(root, number):
                reads1.append(number)
                return (body(), LINK)
            self.assertEqual(d.make_clip(pull_of=pull3, make=self.handing_make(made1)), 1)
            self.assertEqual(reads1, [7])
            self.assertEqual(made1, [(7, LINK)])
            reads2, made2 = [], []
            def pull4(root, number):
                reads2.append(number)
                return (body(), LINK)
            self.assertEqual(d.make_clip(pull_of=pull4, make=self.handing_make(made2)), 0)
            self.assertEqual(reads2, [])
            self.assertEqual(made2, [])
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            d = self.driver(True)
            reads1 = []
            def pull5(root, number):
                reads1.append(number)
                return (body(), LINK)
            self.assertEqual(d.make_clip(pull_of=pull5, make=lambda *a, **kw: None), 0)
            self.assertEqual(reads1, [7])
            reads2, made2 = [], []
            def pull6(root, number):
                reads2.append(number)
                return (body(), LINK)
            self.assertEqual(d.make_clip(pull_of=pull6, make=self.handing_make(made2)), 0)
            self.assertEqual(reads2, [])
            self.assertEqual(made2, [])

    def test_failed_read_retries_on_later_slice_with_new_driver(self):
        root = self.root(UNITS.format(mode="on", per_video=50))
        def fresh():
            self.said = []
            return driver.Driver(self.parse(), root.parent, out=self.said.append, today=lambda: "2026-12-12",
                                 sleep=lambda s: None)
        reads, made = [], []
        def fail_once(home, number):
            reads.append(number)
            return None
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            self.assertEqual(fresh().make_clip(pull_of=fail_once, make=self.handing_make(made)), 0)
            self.assertEqual((reads, made), ([7], []))
            def ok_next(home, number):
                reads.append(number)
                return (body(), LINK)
            self.assertEqual(fresh().make_clip(pull_of=ok_next, make=self.handing_make(made)), 1)
            self.assertEqual((reads, made), ([7, 7], [(7, LINK)]))
        root2 = self.root(UNITS.format(mode="on", per_video=50))
        def fresh2():
            self.said = []
            return driver.Driver(self.parse(), root2.parent, out=self.said.append, today=lambda: "2026-12-12",
                                 sleep=lambda s: None)
        reads2 = []
        def always_fail(home, number):
            reads2.append(number)
            return None
        with mock.patch.object(rootstate, "read", return_value=self.retry_state()):
            self.assertEqual(fresh2().make_clip(pull_of=always_fail, make=self.handing_make([])), 0)
            self.assertEqual(fresh2().make_clip(pull_of=always_fail, make=self.handing_make([])), 0)
            self.assertEqual(reads2, [7, 7])
            self.assertEqual(fresh2().make_clip(pull_of=always_fail, make=self.handing_make([])), 0)
            self.assertEqual(reads2, [7, 7])


if __name__ == "__main__":
    unittest.main()
