"""deploy/container.py and the lease of deploy/snapshot.py (G-0256 T-03): the steps around the driver, with a fake runner."""
import os
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, driver, snapshot


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.store = base / "vol"
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(base / "home"), enabled=True)
        self.calls, self.commits, self.out, self.users = [], [], [], set()
        self.driver_exit = 0
        self.in_driver = None

    def fake_run(self, argv, **kw):
        self.calls.append((list(argv), kw))
        if argv[-1] == "usage":  # the fake Muse has no stored sign-in unless a test says otherwise
            self.usage_calls = getattr(self, "usage_calls", 0) + 1
            return getattr(self, "usage_exit", 1)
        if argv[-2:] in (["auth", "status"], ["login", "status"]):  # G-0304 PR 4: a helper's own status command; signed in unless a test says so
            return getattr(self, "status_exit", 0)
        if argv[0] == "useradd":
            self.users.add(argv[-1])
            os.makedirs(self.p.home, exist_ok=True)
            return 0
        if "deploy.driver" in argv:
            root = Path(self.p.home) / "root"
            root.mkdir(exist_ok=True)
            (root / "work.txt").write_text(f"slice {len(self.commits)}\n")
            if self.in_driver:
                self.in_driver()
            return self.driver_exit
        return 0

    def slice(self, environ=None, now=1000, **kw):
        return container.run_slice(self.p, 300, self.store, run=self.fake_run, exists=lambda u: u in self.users,
                                   environ=environ or {"CLAUDE_CODE_OAUTH_TOKEN": "k" * 20}, commit=lambda: self.commits.append(1),
                                   now=lambda: now, out=self.out.append, which=kw.pop("which", lambda name: "/usr/bin/" + name),
                                   version_of=kw.pop("version_of", lambda path: "2.1.346" if path.endswith("claude") else "1.0.0"),
                                   **kw)

    def argv_of(self, word):
        return [a for a, _kw in self.calls if word in a]


class HelperVersionTests(Case):
    """G-0263: the installed helper versions are read at every slice start, and a pin that is empty or does not match is
    named at the start, never silent."""

    def env_of_driver(self):
        return [kw["env"] for a, kw in self.calls if "deploy.driver" in a][0]

    def test_the_pinned_version_is_said_and_passed_to_the_driver_and_nothing_else_is_named(self):
        r = self.slice(pin="2.1.346")
        self.assertEqual((r["exit"], r["helper_note"]), (0, None), self.out)
        self.assertIn("claude 2.1.346", r["helpers"])
        self.assertTrue(any("helper versions: " in ln and "pin: 2.1.346" in ln for ln in self.out))
        self.assertFalse(any("Heads up" in ln for ln in self.out))
        env = self.env_of_driver()
        self.assertEqual((env[container.PIN_ENV], env[container.VERSIONS_ENV]), ("2.1.346", r["helpers"]))

    def test_an_empty_pin_is_named_at_the_start_and_the_slice_goes_on(self):
        r = self.slice()
        self.assertEqual((r["exit"], r["helper_note"]), (0, container.UNPINNED), self.out)
        self.assertTrue(any("helper_unpinned" in ln and "Heads up" in ln for ln in self.out))
        self.assertEqual(self.env_of_driver()[container.PIN_ENV], "none")

    def test_a_changed_or_unreadable_version_is_named_at_the_start(self):
        for version in ("2.1.347", "unknown"):
            self.out.clear()
            r = self.slice(pin="2.1.346", version_of=lambda path, v=version: v)
            self.assertEqual(r["helper_note"], container.CHANGED, version)
            self.assertTrue(any("helper_version_changed" in ln for ln in self.out), version)

    def test_a_pinned_helper_that_is_not_installed_is_a_changed_pin(self):
        self.assertEqual(container.pin_note("2.1.346", {"muse": "1.4.28"}), container.CHANGED)
        self.assertEqual(container.pin_note("", {"claude": "2.1.346"}), container.UNPINNED)
        self.assertIsNone(container.pin_note("2.1.346", {"claude": "2.1.346", "muse": "1.4.28"}))

    def test_only_helpers_on_the_path_are_read_and_a_version_flag_that_fails_is_unknown(self):
        got = container.helper_versions(lambda name: "/bin/" + name if name in ("claude", "muse") else None,
                                        lambda path: "9.9.9")
        self.assertEqual(got, {"claude": "9.9.9", "muse": "9.9.9"})
        self.assertEqual(container._version_of("/nonexistent/helper"), "unknown")


class SliceTests(Case):
    def test_a_first_slice_makes_the_user_runs_the_driver_as_it_and_saves_snapshot_1(self):
        r = self.slice()
        self.assertEqual((r["exit"], r["restored"], r["saved"], r["label"]), (0, None, 1, "cooperative"), self.out)
        self.assertEqual(self.argv_of("useradd")[0][-1], "umwayi-toy")
        self.assertEqual(self.argv_of("chown")[0], ["chown", "-R", "umwayi-toy:umwayi-toy", self.p.home])
        self.assertEqual(os.stat(self.p.home).st_mode & 0o777, 0o700)
        argv = self.argv_of("deploy.driver")[0]
        self.assertEqual(argv[:4], ["runuser", "-u", "umwayi-toy", "--"])
        self.assertEqual(argv[-4:], ["run", "toy", "--slice-seconds", "300"])
        self.assertFalse((self.store / snapshot.LEASE).exists())  # given back
        self.assertEqual(len(self.commits), 2)  # the lease, then the snapshot

    def test_the_next_container_restores_the_snapshot_and_goes_on(self):
        self.slice()
        import shutil
        shutil.rmtree(self.p.home)  # a new container: the disk is gone, the user too
        self.users.clear()
        r = self.slice(now=5000)
        self.assertEqual((r["restored"], r["saved"]), (1, 2))
        self.assertTrue((Path(self.p.home) / "root" / "work.txt").exists())

    def test_a_project_that_is_not_enabled_or_whose_lease_is_held_does_nothing(self):
        self.p.enabled = False
        self.assertEqual((self.slice()["exit"], self.calls), (3, []))
        self.p.enabled = True
        self.assertTrue(snapshot.take_lease(self.store, 1000, 500))
        r = self.slice(now=1200)
        self.assertEqual((r["exit"], r["why"]), (0, "lease_held"))
        self.assertTrue(all(a[-1] in ("usage", "status", "whoami") for a, _kw in self.calls))  # only the sign-in probe ran
        self.assertTrue((self.store / snapshot.LEASE).exists())  # the other container's lease is not taken away
        r = self.slice(now=1501)  # it ran out: taken over
        self.assertEqual((r["exit"], r["saved"]), (0, 1))

    def test_only_the_named_variables_reach_the_driver_and_none_is_printed(self):
        secret = "s3cr3t-value-" + "x" * 20
        self.usage_exit = 0  # the fake Muse is signed in, so the slice starts
        self.slice(environ={"GH_TOKEN": secret, "NTFY_TOPIC": "t" * 20, "NTFY_SERVER": "s" * 20,
                            "AWS_SECRET_ACCESS_KEY": "nope", "MODAL_TOKEN_ID": "nope",
                            "HOME": "/root", "UMWAYI_BLOCKLIST": "", "MUSE_API_KEY": secret,
                            "META_API_KEY": secret})
        env = [kw for a, kw in self.calls if "deploy.driver" in a][0]["env"]
        # no Muse or Meta key variable is passed on, ever; G-0263: versions, no secret
        self.assertEqual(sorted(env), ["FACTORY_DISABLE_KEYRING", "GH_TOKEN", "HOME", "LANG", "LOGNAME", "NTFY_SERVER", "NTFY_TOPIC", "PATH",
                                       "PYTHONPATH", "UMWAYI_ALL_HELPERS", "UMWAYI_CLAIM", "UMWAYI_HELPER_PIN", "UMWAYI_HELPER_VERSIONS", "UMWAYI_LIMITS_PAUSED", "UMWAYI_LIMITS_PAUSED_UNTIL", "UMWAYI_NEEDS_YOU_PANEL", "UMWAYI_PIN_MODELS", "UMWAYI_QUEUE_SIDE",
                                       "UMWAYI_SEED_GOAL", "UMWAYI_SEED_QUEUE", "UMWAYI_SPENT_ROWS", "UMWAYI_SPENT_SESSION", "UMWAYI_WARM_OPENCODE", "USER", "VIBE_TOKEN_STORE"])  # G-0376: two numbers, no secret
        self.assertEqual((env["HOME"], env["USER"], env["PYTHONPATH"]), (self.p.home, "umwayi-toy", container.TOOL))
        self.assertNotIn(secret, "\n".join(self.out))

    def test_the_owners_stop_flag_is_copied_into_the_home_and_taken_away_again(self):
        self.store.mkdir()
        (self.store / snapshot.STOP).write_text("")
        self.slice()
        flag = Path(self.p.home) / driver.STOP_FLAG
        self.assertTrue(flag.exists())
        (self.store / snapshot.STOP).unlink()
        self.slice(now=9000)
        self.assertFalse(flag.exists())

    def test_a_user_that_cannot_be_made_or_a_driver_that_fails_is_said(self):
        self.driver_exit = 2
        self.assertEqual(self.slice()["exit"], 2)
        self.assertIn("exit 2", self.out[-1])
        real = self.fake_run
        self.fake_run = lambda argv, **kw: 1 if argv[0] == "useradd" else real(argv, **kw)
        self.users.clear()
        import shutil
        shutil.rmtree(self.p.home)
        r = self.slice(now=9000)
        self.assertEqual((r["exit"], r["why"]), (2, "user_not_made"))
        self.assertEqual(self.argv_of("deploy.driver")[1:], [])
        self.assertFalse((self.store / snapshot.LEASE).exists())


class LiveSnapshotTests(Case):
    def test_a_long_slice_writes_snapshots_while_it_runs(self):
        import time
        from unittest import mock

        def in_driver():
            end = time.monotonic() + 5
            while snapshot.numbers(self.store) == [] and time.monotonic() < end:
                time.sleep(0.02)
            self.seen = snapshot.numbers(self.store)

        self.in_driver = in_driver
        with mock.patch.object(container, "FLAG_EVERY_S", 0.05), mock.patch.object(container, "LIVE_SNAPSHOT_S", 0.1):
            r = self.slice()
        self.assertEqual(self.seen, [1])  # written while the driver was still running
        self.assertEqual(r["saved"], 2)  # and the one at the end
        self.assertGreaterEqual(len(self.commits), 3)


class HelperTests(Case):
    def test_no_helper_or_no_sign_in_is_said_plainly_and_nothing_starts(self):
        r = self.slice(which=lambda name: None)
        self.assertEqual((r["exit"], r["why"], self.calls), (3, "helper_missing", []))
        self.assertIn("no AI helper is installed in this container", self.out[-1])
        secret = "v" * 30
        self.status_exit = 1  # G-0304 PR 4: `claude auth status` says not signed in (no API key variable is read any more)
        from unittest import mock
        with mock.patch.object(container, "PANEL_HELPERS", ("claude", "muse", "opencode")):  # G-0632: the fallback panel is Bedrock families (no CLI sign in); this test is about the CLI path, so the CLI panel is named
            r = self.slice(environ={"GH_TOKEN": secret})
        self.assertEqual((r["exit"], r["why"]), (3, "no_sign_in_variable"))
        self.assertTrue(self.calls and all(a[-1] in ("usage", "status", "whoami") for a, _kw in self.calls))  # only the probe ran
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", self.out[-1])  # the names, so the owner knows what to set
        self.assertNotIn(secret, "\n".join(self.out))
        self.assertFalse(self.store.exists())  # no lease, no snapshot

    def test_the_check_reads_whether_a_name_is_set_and_never_a_value(self):
        # MUSE_API_KEY set alone is no sign-in: the name never worked and is passed to no container
        self.assertEqual(container.helper_problem({"MUSE_API_KEY": "x"}, lambda name: name == "muse" and "/bin/muse"),
                         container.NO_SIGN_IN)
        self.assertEqual(container.helper_problem({"MUSE_API_KEY": ""}, lambda name: "/bin/x"), container.NO_SIGN_IN)
        self.assertTrue(set(container.HELPER_VARS) <= set(container.PASSED_ON))


class ShellTests(Case):
    def shell(self, now=1000, **kw):
        return container.open_shell(self.p, self.store, run=self.fake_run, exists=lambda u: u in self.users,
                                    environ={"TERM": "xterm-256color", "GH_TOKEN": "g" * 20, "AWS_SECRET_ACCESS_KEY": "nope"},
                                    commit=lambda: self.commits.append(1), now=lambda: now, out=self.out.append, **kw)

    def fake_run(self, argv, **kw):
        if argv[-2:] == ["/bin/sh", "-l"]:
            self.calls.append((list(argv), kw))
            root = Path(self.p.home) / "root"
            root.mkdir(exist_ok=True)
            (root / "approved.txt").write_text("the person approved a plan\n")  # what the person did in the shell
            return 0
        return super().fake_run(argv, **kw)

    def test_a_session_restores_runs_a_shell_as_the_projects_user_and_saves_what_the_person_did(self):
        self.p.enabled = False  # a session does not need an enabled project
        self.slice_first = None
        r = self.shell()
        self.assertEqual((r["exit"], r["restored"], r["saved"]), (0, None, 1), self.out)
        argv, kw = [c for c in self.calls if c[0][-1] == "-l"][0]
        self.assertEqual(argv, ["runuser", "-u", "umwayi-toy", "--", "/bin/sh", "-l"])
        self.assertEqual((kw["env"]["TERM"], kw["env"]["HOME"], kw["cwd"]), ("xterm-256color", self.p.home, self.p.home))
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", kw["env"])
        self.assertNotIn("stdin", kw)  # the terminal of whoever called it is passed on as it is
        import shutil
        shutil.rmtree(self.p.home)  # the next container
        self.users.clear()
        self.p.enabled = True
        r = self.slice(now=90000)
        self.assertEqual((r["restored"], r["saved"]), (1, 2))
        self.assertTrue((Path(self.p.home) / "root" / "approved.txt").exists())  # the slice goes on from the session

    def test_a_session_waits_for_a_running_slice_and_holds_off_the_next_one(self):
        self.assertTrue(snapshot.take_lease(self.store, 1000, 500))
        r = self.shell(now=1100)
        self.assertEqual((r["exit"], r["why"], self.calls), (3, "lease_held", []))
        snapshot.release(self.store)
        seen = {}
        real = self.fake_run

        def during(argv, **kw):
            if argv[-1] == "-l":
                seen["slice"] = self.slice(now=1200)["why"]  # a slice that starts while the person is in the shell
            return real(argv, **kw)

        self.fake_run = during
        self.shell(now=1100)
        self.assertEqual(seen, {"slice": "lease_held"})
        self.assertFalse((self.store / snapshot.LEASE).exists())

    def test_the_command(self):
        import json
        file = Path(self.tmp.name) / "projects.json"
        file.write_text(json.dumps({"version": 1, "projects": [{
            "id": "self", "kind": "self", "repo": "https://github.com/a/b", "branch_prefix": "umwayi/",
            "volume": "umwayi-project-self", "queue_file": "queue.md", "daily_cap_uu": 5, "schedule": "0 */6 * * *",
            "enabled": False}]}))
        ran = []
        code = container.main(["shell", "self", "--projects", str(file), "--store", str(self.store)], out=self.out.append,
                              run=lambda argv, **kw: ran.append(argv) or 1, exists=lambda u: True)
        self.assertEqual(code, 2)  # the fake could not make the home its own
        for bad in ([], ["shell"], ["open", "self"], ["shell", "nope", "--projects", str(file)], ["shell", "self", "--x", "y"],
                    ["shell", "self", "--projects"]):
            self.assertEqual(container.main(bad, out=self.out.append), 64, bad)


class LeaseTests(Case):
    def test_a_lease_is_held_until_it_runs_out_or_is_given_back(self):
        self.assertTrue(snapshot.take_lease(self.store, 100, 50))
        self.assertFalse(snapshot.take_lease(self.store, 149, 50))
        self.assertTrue(snapshot.take_lease(self.store, 150, 50))
        snapshot.release(self.store)
        self.assertTrue(snapshot.take_lease(self.store, 151, 50))
        (self.store / snapshot.LEASE).write_text("not a number")
        self.assertTrue(snapshot.take_lease(self.store, 152, 50))  # a broken lease file holds nothing
        snapshot.release(self.store)
        snapshot.release(self.store)  # twice is fine


if __name__ == "__main__":
    unittest.main()
