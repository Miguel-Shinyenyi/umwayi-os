"""G-0352: who owns a goal. The repo says it: a side claims `umwayi/claim/G-NNNN` before it starts the goal. Fakes only."""
import os
import tempfile
import unittest
from unittest import mock

from umwayi import goalclaim as gc
from umwayi.errors import UmwayiError

NOW = 1_800_000_000.0
SECRET = "tok" + "en-value-not-printed"


def stamp(seconds_ago):
    return gc._utc(NOW - seconds_ago)


class FakeRemote:
    """One remote and one local repo, as `git` answers the argument lists of umwayi/goalclaim.py."""

    def __init__(self):
        self.refs = {}  # ref -> sha
        self.messages = {}  # sha -> message
        self.task_times = {}  # ref -> committer time
        self.local = {}  # local ref -> sha
        self.calls = []
        self.fail_network = False
        self.fail_push = False  # a refusal that is not "exists"
        self.crypt = False
        self.n = 0

    def __call__(self, argv, home=False):
        self.calls.append((argv, home))
        words = argv[argv.index("-C") + 2:]
        if self.fail_network and home:
            return 128, b""
        cmd = words[0] if words[0] != "--no-replace-objects" else words[1]
        if cmd == "rev-parse":
            return 0, (b"a" * 40 if "commit" in words[-1] else b"b" * 40) + b"\n"
        if cmd == "-c" or cmd == "commit-tree":
            i = words.index("commit-tree")
            self.n += 1
            sha = f"{self.n:040x}"
            self.messages[sha] = words[words.index("-m") + 1]
            return 0, sha.encode() + b"\n"
        if cmd == "config":
            return (0 if self.crypt else 1), b""
        if cmd == "push":
            if self.fail_push:
                return 1, b""
            spec = words[-1]
            if spec.startswith(":"):
                ref = spec[1:]
                lease = [w for w in words if w.startswith("--force-with-lease=")]
                if lease and lease[0].split(":")[1] != self.refs.get(ref):
                    return 1, b""
                self.refs.pop(ref, None)
                return 0, b""
            sha, ref = spec.split(":", 1)
            if ref in self.refs:
                return 1, b""
            self.refs[ref] = sha
            return 0, b""
        if cmd == "ls-remote":
            pattern = words[-1]
            if pattern.endswith("-t-*"):
                head = pattern[:-1]
                return 0, "".join(f"{'c' * 40}\t{r}\n" for r in self.task_times if r.startswith(head)).encode()
            sha = self.refs.get(pattern)
            return 0, (f"{sha}\t{pattern}\n".encode() if sha else b"")
        if cmd == "fetch":
            for spec in words:
                if spec.startswith("+"):
                    src, dst = spec[1:].split(":", 1)
                    if src in self.refs:
                        self.local[dst] = self.refs[src]
                    elif src in self.task_times:
                        self.local[dst] = "task"
            return 0, b""
        if cmd == "log":
            sha = self.local.get(words[-1])
            return (0, self.messages.get(sha, "").encode() + b"\n") if sha else (1, b"")
        if cmd == "for-each-ref":
            return 0, "".join(f"{int(t)}\n" for r, t in self.task_times.items()).encode()
        raise AssertionError(f"unexpected git call: {words}")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.remote = FakeRemote()
        gc._WON_HERE.clear()
        gc._RELEASED.clear()

    def claim(self, side="M", goal="G-0001", encrypt=False, now=NOW, environ=None):
        env = {gc.CLAIM_ENV: "1", gc.SIDE_ENV: side}
        if side == "mac":
            env.pop(gc.SIDE_ENV)
        if encrypt:
            env[gc.ENCRYPT_ENV] = "1"
        env.update(environ or {})
        return gc.claim(self.root, goal, run_id="run1", environ=env, now=now, git=self.remote, gh=None)

    def hold(self, side, ago, goal="G-0001"):
        sha = f"{len(self.remote.refs) + 99:040x}"
        self.remote.refs[gc._ref(goal)] = sha
        self.remote.messages[sha] = gc.claim_message(goal, side, stamp(ago), "other")


class ClaimTests(Base):
    def test_the_word_unset_changes_nothing(self):
        result = gc.claim(self.root, "G-0001", environ={}, git=self.remote)
        self.assertEqual((result.state, result.proceed, result.line), (gc.OFF, True, ""))
        self.assertEqual(self.remote.calls, [])

    def test_a_free_goal_is_won_and_the_message_names_goal_side_time_and_run_only(self):
        result = self.claim()
        self.assertEqual((result.state, result.proceed), (gc.WON, True))
        sha = self.remote.refs[gc._ref("G-0001")]
        self.assertEqual(self.remote.messages[sha], f"umwayi claim G-0001 side=M at={stamp(0)} run=run1")
        self.assertIsNotNone(gc.parse_message(self.remote.messages[sha]))
        pushes = [a for a, h in self.remote.calls if "push" in a]
        self.assertTrue(all(h for a, h in self.remote.calls if "push" in a or "ls-remote" in a or "fetch" in a))
        self.assertTrue(pushes and not any(w.startswith("+") or w == "--force" for w in pushes[0]))

    def test_a_goal_held_by_the_other_side_is_not_started_and_the_line_names_the_holder(self):
        self.hold("mac", 600)
        result = self.claim("M")
        self.assertEqual((result.state, result.proceed), (gc.HELD, False))
        self.assertIn("Goal G-0001 is claimed by mac since", result.line)
        self.assertIn("so this side does not start it", result.line)

    def test_the_same_side_re_running_goes_on(self):
        self.hold("M", 7200)
        result = self.claim("M")
        self.assertEqual((result.state, result.proceed), (gc.OWN, True))

    def test_the_second_ask_of_one_process_does_not_call_the_remote_again(self):
        self.claim()
        before = len(self.remote.calls)
        self.assertEqual(self.claim().state, gc.OWN)
        self.assertEqual(len(self.remote.calls), before)

    def test_a_stale_claim_is_taken_over_and_a_fresh_one_is_not(self):
        self.hold("mac", gc.STALE_CLAIM_S + 60)
        result = self.claim("M")
        self.assertEqual((result.state, result.proceed), (gc.WON, True))
        self.assertIn("took it over", result.line)
        self.assertIn("side=M", self.remote.messages[self.remote.refs[gc._ref("G-0001")]])
        self.setUp()
        self.hold("mac", gc.STALE_CLAIM_S - 60)
        self.assertEqual(self.claim("M").state, gc.HELD)

    def test_a_newer_task_commit_keeps_an_old_claim_alive(self):
        self.hold("mac", gc.STALE_CLAIM_S + 600)
        self.remote.task_times["refs/heads/umwayi/g-0001-t-01"] = NOW - 300
        self.assertEqual(self.claim("M").state, gc.HELD)

    def test_a_claim_that_cannot_be_read_is_held_not_taken(self):
        sha = "f" * 40
        self.remote.refs[gc._ref("G-0001")] = sha
        self.remote.messages[sha] = "an encrypted or foreign message"
        result = self.claim("M")
        self.assertEqual((result.state, result.proceed), (gc.HELD, False))

    def test_a_network_fault_fails_closed_with_one_line(self):
        self.remote.fail_network = True
        result = self.claim()
        self.assertEqual((result.state, result.proceed), (gc.FAILED, False))
        self.assertIn("is not started", result.line)

    def test_a_refusal_that_is_not_exists_fails_closed(self):
        self.remote.fail_push = True
        self.assertEqual(self.claim().state, gc.FAILED)

    def test_a_git_that_cannot_start_fails_closed(self):
        def broken(argv, home=False):
            raise OSError("no git")
        result = gc.claim(self.root, "G-0001", environ={gc.CLAIM_ENV: "1"}, git=broken, gh=None)
        self.assertEqual((result.state, result.proceed), (gc.FAILED, False))

    def test_a_bad_goal_id_is_refused(self):
        self.assertEqual(self.claim(goal="G-1; rm").state, gc.FAILED)

    def test_no_line_holds_a_value_of_the_environment(self):
        env = {"GH_TOKEN": SECRET, "GITHUB_TOKEN": SECRET}
        for setup in (lambda: None, lambda: self.hold("mac", 5), lambda: setattr(self.remote, "fail_network", True)):
            self.setUp()
            setup()
            self.assertNotIn(SECRET, self.claim(environ=env).line)
        text = "\n".join(" ".join(a) for a, _h in self.remote.calls)
        self.assertNotIn(SECRET, text)


class ReleaseTests(Base):
    def test_the_own_claim_is_deleted_and_the_other_sides_is_not(self):
        self.claim("M")
        gc._RELEASED.clear()
        self.assertTrue(gc.release(self.root, "G-0001", environ={gc.CLAIM_ENV: "1", gc.SIDE_ENV: "M"}, git=self.remote, gh=None))
        self.assertNotIn(gc._ref("G-0001"), self.remote.refs)
        self.setUp()
        self.hold("mac", 5)
        self.assertFalse(gc.release(self.root, "G-0001", environ={gc.CLAIM_ENV: "1", gc.SIDE_ENV: "M"}, git=self.remote, gh=None))
        self.assertIn(gc._ref("G-0001"), self.remote.refs)

    def test_a_failed_delete_and_the_word_unset_are_quiet(self):
        self.assertFalse(gc.release(self.root, "G-0001", environ={}, git=self.remote))
        self.assertEqual(self.remote.calls, [])
        self.remote.fail_network = True
        self.assertFalse(gc.release(self.root, "G-0001", environ={gc.CLAIM_ENV: "1"}, git=self.remote, gh=None))

    def test_release_is_asked_of_the_remote_once_per_process(self):
        self.claim("M")
        env = {gc.CLAIM_ENV: "1", gc.SIDE_ENV: "M"}
        gc._RELEASED.clear()
        gc.release(self.root, "G-0001", environ=env, git=self.remote, gh=None)
        n = len(self.remote.calls)
        gc.release(self.root, "G-0001", environ=env, git=self.remote, gh=None)
        self.assertEqual(len(self.remote.calls), n)


class EncryptionTests(Base):
    def test_encryption_asked_and_not_ready_is_refused_and_nothing_is_pushed(self):
        result = self.claim(encrypt=True)
        self.assertEqual((result.state, result.proceed), (gc.FAILED, False))
        self.assertIn(gc.NOT_READY, result.line)
        self.assertEqual(self.remote.refs, {})

    def test_encryption_asked_and_ready_is_still_refused_because_the_note_is_not_built(self):
        self.remote.crypt = True
        result = self.claim(encrypt=True)
        self.assertEqual((result.state, result.proceed), (gc.FAILED, False))
        self.assertIn(gc.NOT_BUILT, result.line)
        self.assertEqual(self.remote.refs, {})

    def test_no_key_is_read_or_unlocked(self):
        self.remote.crypt = True
        self.claim(encrypt=True)
        text = " ".join(" ".join(a) for a, _h in self.remote.calls)
        self.assertNotIn("unlock", text)
        self.assertNotIn("git-crypt ", text)

    def test_the_option_is_off_by_default(self):
        self.assertFalse(gc.encrypting({}))
        self.assertTrue(gc.encrypting({gc.ENCRYPT_ENV: "1"}))


class WiringTests(Base):
    def test_the_container_and_the_driver_set_the_word(self):
        from deploy import container
        project = mock.Mock(home="/h", user="u", owner=None)
        self.assertEqual(container.child_environ(project, {})["UMWAYI_CLAIM"], "1")

    def test_goalrun_step_claim_ends_a_held_goal_with_exit_2_and_no_state_move(self):
        from umwayi import goalrun
        said = []
        run = mock.Mock(root=self.root, goal="G-0001")
        run.say = said.append
        with mock.patch.object(goalrun.goalclaim, "claim", return_value=gc.Result(gc.HELD, "Goal G-0001 is claimed by mac since x, so this side does not start it.")):
            with self.assertRaises(goalrun._Done) as ctx:
                goalrun._Run.step_claim(run, "queued")
        out = ctx.exception.outcome
        self.assertEqual((out.exit, out.state, out.reason, out.word), (2, "queued", "", "claim_held"))
        self.assertEqual(len(said), 1)

    def test_goalrun_step_claim_lets_a_won_goal_go_on(self):
        from umwayi import goalrun
        run = mock.Mock(root=self.root, goal="G-0001")
        with mock.patch.object(goalrun.goalclaim, "claim", return_value=gc.Result(gc.OFF, "")):
            goalrun._Run.step_claim(run, "queued")

    def test_the_goal_stop_and_the_end_of_a_goal_release_the_claim(self):
        import inspect
        from umwayi import goal, goalloop
        self.assertIn("goalclaim.release", inspect.getsource(goal.stop))
        self.assertIn("goalclaim.release", inspect.getsource(goalloop._end))
        self.assertIn("goalclaim.release", inspect.getsource(goalloop._end_all))


if __name__ == "__main__":
    unittest.main()
