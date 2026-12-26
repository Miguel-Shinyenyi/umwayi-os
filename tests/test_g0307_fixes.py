"""G-0307, G-0308 and G-0301 points 6 to 8: the guide's points on pull requests 490, 491 and 478.

Each test can fail: it was written against the behaviour the point asks for."""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import accountwire  # noqa: E402
from tests.test_muse_try_08_routes import NOW, call, make_ctx  # noqa: E402
from umwayi import accountauth, accountroutes, accounts, agents, goalvote, routeprobe, routetable, units  # noqa: E402

TODAY = time.strftime("%Y-%m-%d", time.gmtime())

# G-0307 point 2 and G-0308 point 5: the units.yaml entries the owner must add. units.yaml is an owner file, so this
# text is a proposal that a test proves loads, not an edit. A free tier route may use what it is sent, so each route
# is `free_credits`, which keeps a user's text away from it (accountwire.reads_user_text).
PROPOSED_UNITS = "".join(
    "  %s:\n    cost_kind: free_credits\n    limit:\n      credits_uu: 0\n" % name
    for name in routetable.names()
)
# The names that still have no `providers` entry in units.yaml. When the owner adds an entry, take the name out of
# this list; a new route that is in neither place fails the test below.
STILL_WITHOUT_UNITS_ENTRY = tuple(routetable.names())


def fake(folder: Path, command: str, body: str) -> None:
    p = folder / command
    p.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)


class AuditRotationFromDiskTests(unittest.TestCase):
    """G-0307 point 1: the files are the truth, a lost count never makes a rotation overwrite history."""

    def make(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-audit-")
        self.addCleanup(tmp.cleanup)
        store = accounts.FileStore.open(Path(tmp.name))
        admins = ["admin@example.test"]
        admin = accounts.create_user(store, "admin@example.test", "Admin", admins, NOW)
        user = accounts.create_user(store, "a@example.test", "User A", admins, NOW)
        return Path(tmp.name) / "accounts", store, admin, user

    def fill_and_rotate(self, store, admin, user):
        entry = {"who": admin["id"], "what": "get_user", "user": user["id"], "when": NOW}
        for _ in range(accounts.AUDIT_ROTATE_BYTES // 90 + 40):
            store.append_audit(entry)

    def plant_history(self, folder):
        for n in (1, 2):
            (folder / ("audit-%06d.jsonl" % n)).write_text("history %d\n" % n, encoding="utf-8")

    def test_a_missing_count_does_not_overwrite_rotated_history(self):
        folder, store, admin, user = self.make()
        self.plant_history(folder)
        self.assertFalse((folder / "audit-count.json").exists())
        self.fill_and_rotate(store, admin, user)
        self.assertEqual((folder / "audit-000001.jsonl").read_text(), "history 1\n")
        self.assertEqual((folder / "audit-000002.jsonl").read_text(), "history 2\n")
        self.assertTrue((folder / "audit-000003.jsonl").is_file())
        self.assertEqual(json.loads((folder / "audit-count.json").read_text())["rotations"], 3)

    def test_a_corrupt_or_low_count_does_not_overwrite_either(self):
        for text in ("not json", json.dumps({"rotations": 1})):
            with self.subTest(count=text):
                folder, store, admin, user = self.make()
                self.plant_history(folder)
                (folder / "audit-count.json").write_text(text, encoding="utf-8")
                self.fill_and_rotate(store, admin, user)
                self.assertEqual((folder / "audit-000002.jsonl").read_text(), "history 2\n")
                self.assertTrue((folder / "audit-000003.jsonl").is_file())

    def test_a_rotation_never_lands_on_an_existing_file(self):
        folder, store, admin, user = self.make()
        self.plant_history(folder)
        with mock.patch.object(type(store), "_audit_rotations", return_value=0):  # a count that is wrong anyway
            self.fill_and_rotate(store, admin, user)
        self.assertEqual((folder / "audit-000001.jsonl").read_text(), "history 1\n")
        self.assertEqual((folder / "audit-000002.jsonl").read_text(), "history 2\n")
        self.assertTrue((folder / "audit-000003.jsonl").is_file())


class DataRuleFailsClosedTests(unittest.TestCase):
    """G-0307 point 2: a platform that units.yaml does not describe gets no user text."""

    def ask(self, platform, provider=None):
        found = SimpleNamespace(platform=platform, provider=provider)
        # 2026-12-26: the owner reversed the rule for a public root (the repo's units.yaml is public), so the hard rule is asked of a NON public copy
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        text = (REPO / "units.yaml").read_text(encoding="utf-8").replace("public: true\n", "")
        (Path(tmp.name) / "units.yaml").write_text(text, encoding="utf-8")
        with mock.patch("umwayi.agents.find", return_value=found), mock.patch("umwayi.agents.load", return_value=[]):
            return accountwire.reads_user_text(Path(tmp.name), "any")

    def test_a_platform_absent_from_units_is_out(self):
        self.assertFalse(self.ask("newroute"))
        self.assertFalse(self.ask("codex"))

    def test_the_platforms_decided_before_units_listed_providers_stay_in(self):
        for name in accountwire.DATA_RULE_DECIDED:
            if name == "opencode":
                continue  # decided by its route, below
            self.assertTrue(self.ask(name), name)

    def test_a_free_credits_provider_is_still_out(self):
        self.assertFalse(self.ask("muse"))

    def test_every_platform_and_route_has_an_entry_or_is_listed_as_missing(self):
        loaded = units.load(REPO, TODAY)
        without = sorted(n for n in agents.platform_names()
                         if n not in loaded.providers and n not in accountwire.DATA_RULE_DECIDED)
        self.assertEqual(without, sorted(STILL_WITHOUT_UNITS_ENTRY),
                         "a platform or route has no units.yaml entry and is not on the allow list, or an entry was added: "
                         "update STILL_WITHOUT_UNITS_ENTRY")

    def test_the_proposed_entries_load_and_keep_user_text_away(self):
        text = (REPO / "units.yaml").read_text(encoding="utf-8")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "units.yaml").write_text(text + PROPOSED_UNITS, encoding="utf-8")
        loaded = units.load(Path(tmp.name), TODAY)
        self.assertEqual(units.check_text(text + PROPOSED_UNITS, TODAY)[1], [])  # G-0338 point 7: a direct call, no hasattr fallback
        for name in routetable.names():
            self.assertEqual(loaded.providers[name].cost_kind, "free_credits", name)


class StaticGuardTests(unittest.TestCase):
    """G-0307 point 3: /app.js is refused by the dispatcher and by the static branch itself."""

    def test_the_static_branch_refuses_a_bare_script_name(self):
        ctx, *_ = make_ctx(self, static={"app.js": b"x", "style.css": b"x", "index.html": b"x"})
        for path in ("/app.js", "/style.css", "/static", "/x/app.js"):
            self.assertEqual(accountroutes._static(ctx, path)[0], 404, path)
        self.assertEqual(call(ctx, "GET", "/app.js")[0], 404)
        self.assertEqual(accountroutes._static(ctx, "/static/app.js")[0], 200)
        self.assertEqual(accountroutes._static(ctx, "/index.html")[0], 200)


class SigninRateFailsOpenTests(unittest.TestCase):
    """G-0307 point 5, changed by G-0338 point 1: a corrupt record now fails CLOSED for a short lock (see
    tests/test_g0362_security_a.py). What stays here: the line holds no secret, the record is replaced, and every
    source counts again after the lock."""

    def test_a_corrupt_record_is_replaced_and_the_line_holds_no_secret(self):
        ctx, store, *_ = make_ctx(self)
        store.counter_path("signin-rate").write_text("not json 203.0.113.9", encoding="utf-8")
        logged = []
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, "203.0.113.9", NOW, logged.append)
        self.assertEqual(logged, [accountauth.SIGNIN_RESET_LINE])
        self.assertNotIn("203.0.113", logged[0])
        self.assertNotIn("not json", logged[0])
        self.assertEqual(json.loads(store.counter_path("signin-rate").read_text()), {})
        later = NOW + accountauth.SIGNIN_LOCK_S
        self.assertIsNone(accountauth.check_signin_rate(store, "203.0.113.9", later))
        self.assertIsNone(accountauth.check_signin_rate(store, "203.0.113.9", later))  # a good record returns nothing

    def test_the_routes_layer_records_the_line_through_ctx_log(self):
        ctx, store, *_ = make_ctx(self)
        logged = []
        ctx.log = logged.append
        store.counter_path("signin-rate").write_text("not json 203.0.113.9", encoding="utf-8")
        with mock.patch.object(accountauth, "verify_id_token", side_effect=accountauth.AuthRefused("bad")):
            status = call(ctx, "POST", "/api/signin", body={"id_token": "t"},
                          headers={"x-umwayi-source": "203.0.113.9"})[0]
        self.assertEqual(status, 429)  # fail closed: the corrupt record locks sign in for a short time
        self.assertEqual(logged, [accountauth.SIGNIN_RESET_LINE])
        self.assertNotIn("203.0.113", logged[0])

    def test_a_context_without_a_log_still_fails_closed(self):
        ctx, store, *_ = make_ctx(self)
        self.assertFalse(hasattr(ctx, "log"))
        store.counter_path("signin-rate").write_text("not json", encoding="utf-8")
        with mock.patch.object(accountauth, "verify_id_token", side_effect=accountauth.AuthRefused("bad")):
            status = call(ctx, "POST", "/api/signin", body={"id_token": "t"},
                          headers={"x-umwayi-source": "203.0.113.9"})[0]
        self.assertEqual(status, 429)

    def test_a_bad_shape_is_reset_too_and_every_source_counts_again_after_the_lock(self):
        ctx, store, *_ = make_ctx(self)
        store.counter_path("signin-rate").write_text(json.dumps({"abc": "nope"}), encoding="utf-8")
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, "198.51.100.1", NOW)
        later = NOW + accountauth.SIGNIN_LOCK_S
        for _ in range(accountauth.SIGNIN_MAX):
            accountauth.check_signin_rate(store, "198.51.100.1", later)
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, "198.51.100.1", later)
        accountauth.check_signin_rate(store, "198.51.100.2", later)  # a second source is not locked out
        accountauth.check_signin_rate(store, "198.51.100.1", later + accountauth.SIGNIN_WINDOW_S + 1)

    def test_callers_with_no_known_source_cannot_lock_out_a_known_source(self):
        ctx, store, *_ = make_ctx(self)
        for _ in range(accountauth.SIGNIN_UNKNOWN_MAX):
            accountauth.check_signin_rate(store, None, NOW)
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, None, NOW)
        accountauth.check_signin_rate(store, "198.51.100.7", NOW)
        self.assertGreater(accountauth.SIGNIN_UNKNOWN_MAX, accountauth.SIGNIN_MAX)


class ProbeFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        env = {"PATH": str(self.bin) + os.pathsep + "/usr/bin:/bin", "HOME": self.tmp.name, "TMPDIR": self.tmp.name}
        self.patch = mock.patch.dict(os.environ, env, clear=True)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def accept(self, name):
        path = self.root / routetable.ACCEPT_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("accept %s\n" % name, encoding="utf-8")

    def records(self):
        return json.loads((self.root / routetable.PROBES_FILE).read_text())

    def put(self, data):
        (self.root / routetable.PROBES_FILE).write_text(json.dumps(data), encoding="utf-8")


class ProbeOutputCapTests(ProbeFixture):
    """G-0308 point 2: output is read with a limit and the child is killed at the cap."""

    def test_a_program_that_never_stops_writing_is_killed_at_the_cap(self):
        pidfile = Path(self.tmp.name) / "pid.txt"
        fake(self.bin, "codex", 'echo $$ > "%s"\nwhile true; do echo aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; done' % pidfile)
        started = time.monotonic()
        out = routeprobe.probe(self.root, "codex", now=TODAY)
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(out.code, 0)
        rec = self.records()["probes"]["codex"]
        self.assertEqual(rec["output_chars"], routeprobe.MAX_OUT)
        self.assertFalse(rec["timed_out"])
        pid = int(pidfile.read_text())
        time.sleep(0.3)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_run_capped_returns_a_short_answer_whole(self):
        done = routeprobe.run_capped(["/bin/sh", "-c", "echo ready"], timeout=10)
        self.assertEqual((done.returncode, done.stdout), (0, b"ready\n"))

    def test_run_capped_raises_at_the_time_limit_with_what_was_read(self):
        with self.assertRaises(__import__("subprocess").TimeoutExpired) as cm:
            routeprobe.run_capped(["/bin/sh", "-c", "echo part; sleep 30"], timeout=1)
        self.assertEqual(cm.exception.output, b"part\n")


class EnabledNeedsAWholeFreshProbeTests(ProbeFixture):
    """G-0308 point 4: a probe without the owner's line stays off, and a stale or hand edited probes.json does not
    turn a route on."""

    def probed(self):
        fake(self.bin, "codex", "echo ready")
        routeprobe.probe(self.root, "codex", now=TODAY)

    def test_a_probe_without_an_accept_line_stays_disabled(self):
        self.probed()
        self.assertTrue(routetable.probe_ok(self.root, "codex"))
        self.assertFalse(routetable.enabled(self.root, "codex"))
        self.accept("codex")
        self.assertTrue(routetable.enabled(self.root, "codex"))

    def test_a_hand_edited_record_does_not_enable(self):
        self.probed()
        self.accept("codex")
        data = self.records()
        data["probes"]["codex"]["exit_code"] = 0
        data["probes"]["codex"]["output_shape"] = "one line"
        data["probes"]["codex"]["output_chars"] = 7  # an edit that the sum does not cover
        self.put(data)
        self.assertFalse(routetable.enabled(self.root, "codex"))

    def test_a_record_written_by_hand_with_no_sum_does_not_enable(self):
        self.accept("codex")
        self.put({"probes": {"codex": {"ran": True, "timed_out": False, "when": TODAY}}})
        self.assertFalse(routetable.probe_ok(self.root, "codex"))
        self.assertFalse(routetable.enabled(self.root, "codex"))

    def test_a_stale_record_does_not_enable(self):
        self.probed()
        self.accept("codex")
        data = self.records()
        rec = data["probes"]["codex"]
        old = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 60 * 86400))
        rec["when"] = old
        rec["sum"] = routetable.record_sum(rec)  # whole, but 60 days old
        self.put(data)
        self.assertFalse(routetable.enabled(self.root, "codex"))

    def test_a_record_of_an_older_table_entry_does_not_enable(self):
        self.probed()
        self.accept("codex")
        route = routetable.ROUTES["codex"]
        changed = type(route)(**{**route.__dict__, "noninteractive": route.noninteractive + ("--changed",)})
        with mock.patch.dict(routetable.ROUTES, {"codex": changed}):
            self.assertFalse(routetable.probe_ok(self.root, "codex"))
        self.assertTrue(routetable.enabled(self.root, "codex"))

    def test_a_record_of_one_route_does_not_enable_another(self):
        self.probed()
        self.accept("gemini")
        data = self.records()
        data["probes"]["gemini"] = data["probes"]["codex"]
        self.put(data)
        self.assertFalse(routetable.enabled(self.root, "gemini"))


class RefusalNamesTheSamePlatformsTests(unittest.TestCase):
    """G-0308 point 7."""

    def refusal(self, platform):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "agents.yaml").write_text(
            "agents:\n  - name: g\n    platform: %s\n    command: x\n    workdir: .\n" % platform, encoding="utf-8")
        return "\n".join(agents.validate_file(root, None).lines)

    def test_an_unknown_word_gets_the_agent_platforms_and_every_route(self):
        text = self.refusal("nosuch")
        self.assertIn("platform must be one of: " + ", ".join(agents.PLATFORMS), text)
        for name in routetable.names():
            self.assertIn(name, text)

    def test_a_route_name_is_answered_with_where_it_can_be_used(self):
        text = self.refusal("ollama")  # G-0387: the route CLIs of agent platforms are platforms now; a local model server stays a route
        self.assertIn("ollama is a free route, not an agent platform yet", text)

    def test_every_name_platform_names_returns_appears_in_the_refusal(self):
        text = self.refusal("nosuch")
        for name in agents.platform_names():
            self.assertIn(name, text)


class RootOnlyLeafAreasTests(unittest.TestCase):
    """G-0301 point 6: a root only leaf never gets an owner area or a protected area from the added areas, one test
    per kind and per route (a file token, a folder named in the checks)."""

    ROOT_ONLY = (["."], ["README.md"], ["README.md", "check.sh"])

    def map(self):
        return {"areas": [
            {"area": "src", "files": [{"path": "src/a.txt"}]},
            {"area": "ownarea", "files": [{"path": "ownarea/s.txt", "rules": "no"}]},
            {"area": ".github", "files": [{"path": ".github/w.yml"}]},
            {"area": "rules.yaml", "files": [{"path": "rules.yaml/e.txt"}]},
        ]}

    def test_an_owner_area_is_not_added_by_a_file_token(self):
        node = {"aim": "use ownarea/s.txt and src/a.txt", "checks": [], "new": []}
        for wants in self.ROOT_ONLY:
            extras = goalvote._extra_areas(node, self.map(), wants)
            self.assertNotIn("ownarea", extras, wants)
            self.assertIn("src", extras, wants)  # the ordinary area is still added

    def test_a_protected_area_is_not_added_by_a_file_token(self):
        node = {"aim": "use .github/w.yml and rules.yaml/e.txt and src/a.txt", "checks": [], "new": []}
        for wants in self.ROOT_ONLY:
            extras = goalvote._extra_areas(node, self.map(), wants)
            self.assertNotIn(".github", extras, wants)
            self.assertNotIn("rules.yaml", extras, wants)

    def test_an_owner_area_is_not_added_by_a_folder_named_in_the_checks(self):
        code_map = {"areas": [
            {"area": "src", "files": [{"path": "src/a.txt"}]},
            {"area": "ownarea", "files": [{"path": "ownarea/s.txt", "rules": "no"}]}]}
        node = {"aim": "add newroot.txt", "checks": ["run src/missing.txt", "run ownarea/missing.txt"],
                "new": ["newroot.txt"]}
        for wants in self.ROOT_ONLY:
            extras = goalvote._extra_areas(node, code_map, wants)
            self.assertNotIn("ownarea", extras, wants)

    def test_a_protected_area_is_not_added_by_a_folder_named_in_the_checks(self):
        node = {"aim": "add newroot.txt", "checks": ["run .github/missing.yml", "run rules.yaml/missing.txt"],
                "new": ["newroot.txt"]}
        for wants in self.ROOT_ONLY:
            extras = goalvote._extra_areas(node, self.map(), wants)
            self.assertNotIn(".github", extras, wants)
            self.assertNotIn("rules.yaml", extras, wants)

    def test_the_added_areas_stay_capped(self):
        areas = [{"area": "a%d" % n, "files": [{"path": "a%d/f.txt" % n}]} for n in range(12)]
        node = {"aim": " ".join("a%d/f.txt" % n for n in range(12)), "checks": [], "new": []}
        extras = goalvote._extra_areas(node, {"areas": areas}, ["README.md"])
        self.assertEqual(len(extras), goalvote.MAX_EXTRA_AREAS)


if __name__ == "__main__":
    unittest.main()
