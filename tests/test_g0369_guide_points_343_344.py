"""G-0369 (guide rows G-0343 and G-0344): the small security and doc points after PRs 522 and 523.

Each test names its point. Real files and a real git repository in a temporary folder; no network.
"""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from deploy import snapshot
from umwayi import accountauth, accounts, goalgit, goalpacket as gp, scribe

ROOT = Path(__file__).resolve().parents[1]
KB = 1024


def _store(test):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    return accounts.FileStore.open(tmp.name), tmp.name


class SigninLockTests(unittest.TestCase):  # G-0343 point 1
    def corrupt(self, store):
        path = store.counter_path("signin-rate")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"this is not json")

    def test_the_lock_line_names_the_owner_command(self):
        self.assertIn(accountauth.SIGNIN_CLEAR_COMMAND, accountauth.SIGNIN_RESET_LINE)
        self.assertIn("accountauth.main(sys.argv[1:]", accountauth.SIGNIN_RESET_LINE)  # G-0374: it also passes the time for the audit line
        self.assertIn("clear-lock --store DIR", accountauth.SIGNIN_RESET_LINE)

    def test_the_lock_expires_after_300_seconds_and_not_before(self):
        store, _ = _store(self)
        self.corrupt(store)
        logged = []
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, "src", 1000, log=logged.append)
        self.assertEqual(logged, [accountauth.SIGNIN_RESET_LINE])
        self.assertEqual(accountauth.SIGNIN_LOCK_S, 300)
        for now in (1001, 1299):
            with self.assertRaises(accounts.AccountsError, msg=now):
                accountauth.check_signin_rate(store, "src", now)
        self.assertIsNone(accountauth.check_signin_rate(store, "src", 1300))  # 300 seconds after the write: open again

    def test_the_owner_command_clears_the_lock_at_once(self):
        store, root = _store(self)
        self.corrupt(store)
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, "src", 1000)
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, "src", 1001)
        out = io.StringIO()
        self.assertEqual(accountauth.main(["clear-lock", "--store", root], out=out), 0)
        self.assertIn("cleared", out.getvalue())
        self.assertIsNone(accountauth.check_signin_rate(store, "src", 1002))
        again = io.StringIO()
        self.assertEqual(accountauth.main(["clear-lock", "--store", root], out=again), 0)
        self.assertIn("no sign in lock", again.getvalue())

    def test_a_bad_command_line_is_a_usage_fault(self):
        for argv in ([], ["clear-lock"], ["clear-lock", "--store"], ["other", "--store", "x"], ["clear-lock", "--stores", "x"]):
            out = io.StringIO()
            self.assertEqual(accountauth.main(argv, out=out), 2, argv)
            self.assertIn("usage", out.getvalue())


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class HookTests(unittest.TestCase):  # G-0343 point 2: real git, a hook that writes a marker file
    def repo(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name) / "repo"
        repo.mkdir()
        base = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp.name, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": "/dev/null", "LC_ALL": "C"}
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=base, capture_output=True)
        marker = Path(tmp.name) / "hook-ran"
        hook = repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\ntouch '%s'\n" % marker)
        hook.chmod(0o755)
        return repo, marker, base, tmp.name

    def commit(self, argv_head, repo, env):
        who = ["-c", "user.name=a", "-c", "user.email=a@example.test"]
        return subprocess.run([*argv_head, *who, "commit", "-q", "--allow-empty", "-m", "x"], env=env, capture_output=True)

    def test_a_hook_does_not_run_when_the_token_is_present(self):
        repo, marker, base, home = self.repo()
        token_env = goalgit.spawn_env(True, {"PATH": base["PATH"], "HOME": home, "GH_TOKEN": "fake" + "-token"})
        self.assertIn("GH_TOKEN", token_env)
        self.assertEqual(token_env["GIT_CONFIG_VALUE_0"], "/dev/null")
        # the argument prefix and the environment together
        self.commit([*goalgit._PREFIX, str(repo)], repo, token_env)
        self.assertFalse(marker.exists(), "the hook ran with the token present (prefix and environment)")
        # the environment alone is enough, whatever the argument list says
        self.commit(["git", "-C", str(repo)], repo, token_env)
        self.assertFalse(marker.exists(), "the hook ran with only the environment protecting it")

    def test_the_control_runs_the_hook(self):
        repo, marker, base, _ = self.repo()
        self.commit(["git", "-C", str(repo)], repo, base)
        self.assertTrue(marker.exists(), "the control must run the hook, or the test above proves nothing")


class ScrubShapeTests(unittest.TestCase):  # G-0343 point 3
    # every literal is built by concatenation: no key shaped string stands in this source
    BODY = "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"

    def test_token_shapes_with_known_prefixes_are_replaced(self):
        shapes = {
            "ghp": "gh" + "p_" + self.BODY,
            "github_pat": "github" + "_pat_" + "11AB" + "CDEFG0" + "abcdefghijklmnopqrstu_vwxyz0123456789",
            "sk": "s" + "k-" + "proj-" + self.BODY[:30],
            "jwt": "ey" + "J" + "hbGciOiJIUzI1NiJ9" + "." + "ey" + "J" + "zdWIiOiIxMjM0NTY3ODkwIn0" + "." + "abc" + "DEFghiJKLmnoPQRstuVWX",
        }
        for name, token in shapes.items():
            out = scribe.scrub_message("the helper said " + token + " and stopped")
            self.assertNotIn(token, out, name)
            self.assertNotIn(token[:12], out, name)
            self.assertIn("<redacted>", out, name)
            self.assertIn("the helper said", out)

    def test_a_bearer_word_with_a_newline_or_a_tab_takes_the_token_after_it(self):
        for gap in ("\n", "\r\n", "\t", " "):
            out = scribe.scrub_message("sent Bear" + "er" + gap + "abc123def456 then more")
            self.assertNotIn("abc123def456", out, repr(gap))
            self.assertNotIn("Bearer", out, repr(gap))
            self.assertIn("then more", out)

    def test_shapes_that_are_not_covered_are_pinned_so_the_doc_stays_true(self):
        # a short token with a known prefix is under the 20 character run and has no Bearer word before it: it is NOT covered
        short = "s" + "k-" + "abcd1234"
        self.assertIn(short, scribe.scrub_message("key " + short))
        doc = (ROOT / "docs-parts" / "known-limits" / "G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        self.assertIn("Not covered:", doc)


class SessionStoreTests(unittest.TestCase):  # G-0344 point 1
    def home_with_sessions(self, tmp):
        home = Path(tmp) / "home"
        sessions = home / ".claude" / "projects" / "p"
        sessions.mkdir(parents=True)
        (sessions / "s1.jsonl").write_text('{"text": "a pasted ' + "to" + 'ken: fake-' + "abc123" + '"}\n')
        (home / ".claude" / ".credentials.json").write_text('{"fake": "credential"}\n')
        (home / ".claude.json").write_text('{"fake": "login"}\n')
        return home

    def test_restore_returns_the_session_file_and_not_the_credentials_beside_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = self.home_with_sessions(tmp)
            store = Path(tmp) / "store"
            self.assertIsNotNone(snapshot.save(home, store))
            fresh = Path(tmp) / "fresh"
            self.assertIsNotNone(snapshot.restore(store, fresh))
            self.assertTrue((fresh / ".claude" / "projects" / "p" / "s1.jsonl").is_file())
            self.assertFalse((fresh / ".claude" / ".credentials.json").exists())
            self.assertFalse((fresh / ".claude.json").exists())

    def test_a_session_file_over_the_cap_is_left_out_and_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = self.home_with_sessions(tmp)
            big = home / ".claude" / "projects" / "p" / "big.jsonl"
            with open(big, "wb") as f:
                f.truncate(snapshot.SESSION_MAX_FILE + 1)  # a sparse file: no disk is used
            self.assertEqual(snapshot.sessions_over_cap(home), 1)
            store = Path(tmp) / "store"
            snapshot.save(home, store)
            fresh = Path(tmp) / "fresh"
            snapshot.restore(store, fresh)
            self.assertFalse((fresh / ".claude" / "projects" / "p" / "big.jsonl").exists())
            self.assertTrue((fresh / ".claude" / "projects" / "p" / "s1.jsonl").exists())
            self.assertEqual(snapshot.SESSION_CAP_LINE % 1, "Session files over 50 MiB were left out of the snapshot: 1.")
            self.assertIn("SESSION_CAP_LINE", (ROOT / "deploy" / "container.py").read_text(encoding="utf-8"))

    def test_no_session_folder_counts_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(snapshot.sessions_over_cap(Path(tmp)), 0)


class TrimNamedFileTests(unittest.TestCase):  # G-0344 point 2
    def plan(self, goal, context, files, checks=("python3 -m unittest tests.test_a passes",)):
        return json.dumps({"tasks": [{"goal": goal, "context": list(context), "checks": list(checks),
                                      "size": 30, "files": list(files)}]}).encode("utf-8")

    def test_a_file_named_in_the_goal_text_is_never_dropped(self):
        sizes = {"a.py": 150 * KB, "b.py": 100 * KB}
        trimmed = []
        packets = gp.parse_plan(self.plan("Change a.py so it says more.", ["a.py", "b.py"], ["a.py", "b.py"]),
                                file_size={"tests/test_a.py": 1, "tests/test_b.py": 1, **sizes}.get, trimmed=trimmed)
        self.assertEqual(packets[0].context, ("a.py",))  # b.py went, a.py is named and stays
        self.assertEqual(trimmed[0]["dropped"], 1)

    def test_a_file_named_in_a_check_is_never_dropped(self):
        sizes = {"a.py": 150 * KB, "b.py": 100 * KB}
        trimmed = []
        packets = gp.parse_plan(self.plan("Do the change.", ["a.py", "b.py"], ["a.py", "b.py"],
                                          checks=("python3 -m unittest tests.test_b passes and b.py is the one that changes",)),
                                file_size={"tests/test_a.py": 1, "tests/test_b.py": 1, **sizes}.get, trimmed=trimmed)
        self.assertEqual(packets[0].context, ("b.py",))  # a.py went (largest unnamed), b.py is named in a check and stays

    def test_when_only_named_files_could_go_the_plan_is_refused_as_before(self):
        sizes = {"a.py": 150 * KB, "b.py": 100 * KB}
        with self.assertRaises(gp.PlanError):
            gp.parse_plan(self.plan("Change a.py and b.py.", ["a.py", "b.py"], ["a.py", "b.py"]), file_size={"tests/test_a.py": 1, "tests/test_b.py": 1, **sizes}.get, trimmed=[])


class DocTests(unittest.TestCase):
    def test_the_goals_doc_has_one_status_bullet_with_both_texts(self):  # G-0344 point 3
        text = (ROOT / "docs" / "goals.md").read_text(encoding="utf-8")
        bullets = [line for line in text.splitlines() if line.startswith("- **`status`** prints, in order")]
        self.assertEqual(len(bullets), 1)
        for word in ("Fix tries", "context size", "Queue low", "Ready:"):
            self.assertIn(word, bullets[0])

    def test_q_m6_and_the_stitch_lane_say_owner_decision_open(self):  # G-0343 point 4
        deploy = (ROOT / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        ui = (ROOT / "docs" / "ui-workflow.md").read_text(encoding="utf-8")
        q_m6 = [line for line in deploy.splitlines() if "Q-m6" in line and "owner decision open" in line]
        self.assertTrue(q_m6, "Q-m6 must be marked owner decision open")
        stitch = [line for line in ui.splitlines() if "Stitch" in line and "owner decision open" in line]
        self.assertTrue(stitch, "the Stitch first lane must be marked owner decision open")
        for text in (deploy, ui):
            for line in text.splitlines():
                if "Q-m6" in line or "Stitch is the first lane" in line:
                    self.assertNotIn("owner approved", line.lower())
                    self.assertNotIn("approved by the owner", line.lower())

    def test_the_doc_says_which_plans_never_go_to_the_panel(self):  # G-0344 point 5
        text = (ROOT / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("Plans that never go to the panel", text)
        from deploy import panelstep
        from umwayi import panel
        for word in sorted({w for w, _ in panel.NEVER}) + list(panel.NEVER_ACTIONS) + list(panelstep.PLAN_OWNER_REASONS):
            self.assertIn("`%s`" % word, text, word)


if __name__ == "__main__":
    unittest.main()
