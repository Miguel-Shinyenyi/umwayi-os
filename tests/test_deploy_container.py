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
                                   environ=environ or {"ANTHROPIC_API_KEY": "k" * 20}, commit=lambda: self.commits.append(1),
                                   now=lambda: now, out=self.out.append, which=kw.pop("which", lambda name: "/usr/bin/" + name),
                                   **kw)

    def argv_of(self, word):
        return [a for a, _kw in self.calls if word in a]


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
        self.assertEqual((r["exit"], r["why"], self.calls), (0, "lease_held", []))
        self.assertTrue((self.store / snapshot.LEASE).exists())  # the other container's lease is not taken away
        r = self.slice(now=1501)  # it ran out: taken over
        self.assertEqual((r["exit"], r["saved"]), (0, 1))

    def test_only_the_named_variables_reach_the_driver_and_none_is_printed(self):
        secret = "s3cr3t-value-" + "x" * 20
        self.slice(environ={"GH_TOKEN": secret, "NTFY_TOPIC": "t" * 20, "AWS_SECRET_ACCESS_KEY": "nope", "MODAL_TOKEN_ID": "nope",
                            "HOME": "/root", "UMWAYI_BLOCKLIST": "", "MUSE_API_KEY": secret})
        env = [kw for a, kw in self.calls if "deploy.driver" in a][0]["env"]
        self.assertEqual(sorted(env), ["GH_TOKEN", "HOME", "LANG", "LOGNAME", "MUSE_API_KEY", "NTFY_TOPIC", "PATH", "PYTHONPATH",
                                       "USER"])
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


class HelperTests(Case):
    def test_no_helper_or_no_sign_in_is_said_plainly_and_nothing_starts(self):
        r = self.slice(which=lambda name: None)
        self.assertEqual((r["exit"], r["why"], self.calls), (3, "helper_missing", []))
        self.assertIn("no AI helper is installed in this container", self.out[-1])
        secret = "v" * 30
        r = self.slice(environ={"GH_TOKEN": secret})
        self.assertEqual((r["exit"], r["why"], self.calls), (3, "no_sign_in_variable", []))
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", self.out[-1])  # the names, so the owner knows what to set
        self.assertNotIn(secret, "\n".join(self.out))
        self.assertFalse(self.store.exists())  # no lease, no snapshot

    def test_the_check_reads_whether_a_name_is_set_and_never_a_value(self):
        self.assertIsNone(container.helper_problem({"MUSE_API_KEY": "x"}, lambda name: name == "muse" and "/bin/muse"))
        self.assertEqual(container.helper_problem({"MUSE_API_KEY": ""}, lambda name: "/bin/x"), container.NO_SIGN_IN)
        self.assertTrue(set(container.HELPER_VARS) <= set(container.PASSED_ON))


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
