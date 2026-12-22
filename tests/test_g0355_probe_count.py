"""G-0355: the slice probes signed in route CLIs that have no fresh probe record and counts the helpers in use. Fakes only:
no program is started and no network is used."""
import json
import os
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path

from deploy import container
from umwayi import helpercaps, probecount, routetable

NOW = time.time()
TODAY = time.strftime("%Y-%m-%d", time.gmtime(NOW))
OLD = time.strftime("%Y-%m-%d", time.gmtime(NOW - 20 * 86400))
SECRET = "s3cr3t-" + "x" * 24
ALL_ON = {c: True for c in container.SLICE_PROBE_ROUTES}
EVERYTHING = lambda name: "/usr/bin/" + name  # noqa: E731


def record(route, model="m1", when=TODAY, timed_out=False, signin="yes", limit=False):
    rec = {"ran": True, "exit_code": 0, "timed_out": timed_out, "output_shape": "one_line", "output_chars": 2,
           "needs_terminal": False, "signin_enough": signin, "limit_signal_seen": limit, "seconds": 1.0, "when": when,
           "sweep": {"attempts": [], "working_model": model, "free": "unknown"}}
    return routetable.stamp(rec, routetable.get(route))


def write_records(root, records):
    path = Path(root) / ".umwayi" / "probes.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"probes": records}), encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, "home")
        self.root = os.path.join(self.home, "root")
        os.makedirs(self.root)
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=self.home, enabled=True, owner=None)
        self.out = []
        self.swept = []

    def sweep(self, works=()):
        def fake(root, route, now=None, run=None):
            self.swept.append(route)
            if route in works:
                data = json.loads((Path(root) / ".umwayi" / "probes.json").read_text()) if (
                    Path(root) / ".umwayi" / "probes.json").exists() else {"probes": {}}
                data["probes"][route] = record(route)
                write_records(root, data["probes"])
        return fake

    def probe(self, on_volume=None, slice_s=900, works=(), clock=None):
        return container.probe_slice(self.p, ALL_ON if on_volume is None else on_volume, EVERYTHING, self.out.append,
                                     slice_s, now=clock or (lambda: NOW), sweep=self.sweep(works),
                                     runner=lambda argv, **kw: None, chown=lambda *a: None)


class DueTests(Base):
    def test_a_fresh_record_skips_the_probe_and_prints_nothing(self):
        write_records(self.root, {"codex": record("codex")})
        self.probe(on_volume={"codex": True})
        self.assertEqual(self.swept, [])
        self.assertEqual(self.out, [])

    def test_a_record_older_than_seven_days_is_probed_again(self):
        write_records(self.root, {"codex": record("codex", when=OLD)})
        self.assertFalse(probecount.fresh(self.root, "codex", NOW))
        self.probe(on_volume={"codex": True}, works=("codex",))
        self.assertEqual(self.swept, ["codex"])

    def test_at_most_three_are_probed_in_the_order_of_the_table(self):
        self.probe()
        self.assertEqual(self.swept, ["codex", "copilot", "droid"])  # G-0424: kimi is paused
        self.assertEqual(sum("probe_routes: this probe is NOT counted" in ln for ln in self.out), 1)

    def test_only_signed_in_installed_clis_are_probed(self):
        self.probe(on_volume={"agy": True, "droid": False})
        self.assertEqual(self.swept, ["antigravity"])

    def test_a_slice_with_too_little_time_probes_nothing(self):
        self.probe(slice_s=probecount.MIN_LEFT_S - 1)
        self.assertEqual(self.swept, [])
        self.assertIn("probe skipped", self.out[0])

    def test_probes_stop_when_a_third_of_the_slice_is_used(self):
        self.probe(slice_s=900, clock=lambda: NOW + (400 if self.swept else 0))  # the first probe takes 400 seconds
        self.assertEqual(self.swept, ["codex"])
        self.assertTrue(any("a third of the slice is used" in ln for ln in self.out))

    def test_a_hand_edited_record_is_not_fresh(self):
        rec = record("codex")
        rec["sweep"]["working_model"] = "forged"
        write_records(self.root, {"codex": rec})
        self.assertFalse(probecount.fresh(self.root, "codex", NOW))


class LinesTests(Base):
    def test_a_probe_that_worked_names_the_model(self):
        self.probe(on_volume={"agy": True}, works=("antigravity",))
        self.assertIn("project toy: probe agy: works (model m1)", self.out)

    def test_a_probe_that_did_not_work_gives_a_fixed_word(self):
        self.probe(on_volume={"agy": True})
        self.assertIn("project toy: probe agy: did not work (missing)", self.out)

    def test_a_fault_in_one_probe_does_not_stop_the_next(self):
        def fake(root, route, now=None, run=None):
            self.swept.append(route)
            if route == "codex":
                raise RuntimeError("boom " + SECRET)
        container.probe_slice(self.p, ALL_ON, EVERYTHING, self.out.append, 900, now=lambda: NOW, sweep=fake,
                              runner=lambda argv, **kw: None, chown=lambda *a: None)
        self.assertEqual(self.swept[:2], ["codex", "copilot"])
        self.assertIn("project toy: probe codex: did not work (fault)", self.out)
        self.assertNotIn(SECRET, "\n".join(self.out))

    def test_the_probe_runs_as_the_project_user_in_its_own_folder(self):
        seen = {}

        def runner(argv, **kw):
            seen.update(argv=argv, **kw)
            return subprocess.CompletedProcess(argv, 0, stdout=b"ok")

        def fake(root, route, now=None, run=None):
            run(["agy", "-p", "x"], cwd="/root-only", env={"PATH": "/bin", "HOME": "/root"})
        container.probe_slice(self.p, {"agy": True}, EVERYTHING, self.out.append, 900, now=lambda: NOW, sweep=fake,
                              runner=runner, chown=lambda *a: None)
        self.assertEqual(seen["argv"][:4], ["runuser", "-u", "umwayi-toy", "--"])
        self.assertEqual(seen["env"]["HOME"], self.home)
        self.assertTrue(seen["cwd"].startswith(self.home))
        self.assertFalse(os.path.exists(seen["cwd"]))  # removed again

    def test_the_records_are_given_to_the_project_user(self):
        owned = []
        write_records(self.root, {})
        container.probe_slice(self.p, {"agy": True}, EVERYTHING, self.out.append, 900, now=lambda: NOW,
                              sweep=self.sweep(), runner=lambda argv, **kw: None, chown=lambda *a: owned.append(a),
                              owner=(1000, 1000))
        self.assertTrue(any(a[0].endswith("probes.json") and a[1:] == (1000, 1000) for a in owned))


class CountTests(Base):
    def count(self, on_volume, which=EVERYTHING, environ=None):
        container.helpers_in_use(self.p, on_volume, which, environ or {}, self.out.append)
        return self.out

    def test_agy_without_a_status_command_counts_as_working_after_a_probe(self):
        write_records(self.root, {"antigravity": record("antigravity")})
        out = self.count({"agy": True, "claude": True})
        line = next(ln for ln in out if "helpers in use" in ln)
        self.assertIn("agy", line.split("working (")[1].split(")")[0])
        self.assertIn("claude", line.split("working (")[1].split(")")[0])

    def test_a_signed_in_route_without_a_probe_is_signed_in_and_not_probed(self):
        out = self.count({"codex": True})
        line = next(ln for ln in out if "helpers in use" in ln)
        self.assertIn("1 signed in and not probed (codex)", line)
        self.assertIn("0 working (none)", line)

    def test_a_cli_that_is_not_signed_in_is_listed_as_such(self):
        out = self.count({}, which=lambda n: "/x/" + n if n == "droid" else None)
        line = next(ln for ln in out if "helpers in use" in ln)
        self.assertIn("1 not signed in (droid)", line)

    def test_a_working_route_the_shuffle_cannot_use_yet_gets_one_hint(self):
        write_records(self.root, {"antigravity": record("antigravity")})
        out = self.count({"agy": True})
        hints = [ln for ln in out if "to use agy in the shuffle" in ln]
        self.assertEqual(len(hints), 1)
        self.assertIn("accept it: the owner types `accept antigravity`", hints[0])  # G-0383: a route has no agent row

    def test_the_claude_token_counts_claude_only_for_the_admin_project(self):
        out = self.count({}, environ={"CLAUDE_CODE_OAUTH_TOKEN": SECRET})
        self.assertIn("not signed in (claude", next(ln for ln in out if "helpers in use" in ln))

    def test_no_secret_is_in_any_line(self):
        write_records(self.root, {"antigravity": record("antigravity")})
        out = self.count({"agy": True}, environ={"CLAUDE_CODE_OAUTH_TOKEN": SECRET})
        self.assertNotIn(SECRET, "\n".join(out))


class StepTests(Base):
    def test_the_word_unset_means_no_probe_outside_modal(self):
        self.assertFalse(container.probing_on({}))
        self.assertTrue(container.probing_on({"MODAL_IS_REMOTE": "1"}))
        self.assertFalse(container.probing_on({"MODAL_IS_REMOTE": "1", "UMWAYI_PROBE": "0"}))
        self.assertTrue(container.probing_on({"UMWAYI_PROBE": "1"}))

    def test_a_probe_step_that_raises_leaves_the_slice_going_and_still_counts(self):
        def boom(*a, **kw):
            raise OSError("no")
        used = container.probe_step(self.p, {"codex": True}, EVERYTHING, {}, self.out.append, 900, probe=boom)
        self.assertEqual(used, 0)
        self.assertTrue(any("probe step failed" in ln for ln in self.out))
        self.assertTrue(any("helpers in use" in ln for ln in self.out))

    def test_run_slice_probes_only_with_the_word_and_gives_the_driver_what_is_left(self):
        src = (Path(container.__file__)).read_text(encoding="utf-8")
        self.assertIn("if logins and probing_on(environ):", src)
        self.assertIn('"--slice-seconds", str(driver_s)', src)
        self.assertIn("driver_s = max(60, slice_s - int(used))", src)


class CapsTests(Base):
    def test_agent_caps_names_a_probed_helper_that_is_not_in_the_shuffle_yet(self):
        write_records(self.root, {"antigravity": record("antigravity")})
        lines = helpercaps.report(self.root)
        got = next(ln for ln in lines if ln.startswith("Probed and answering"))
        self.assertIn("antigravity", got)
        self.assertIn("Not yet in the shuffle", got)

    def test_with_no_probe_the_report_has_no_new_line(self):
        self.assertFalse(any(ln.startswith("Probed and answering") for ln in helpercaps.report(self.root)))


class WhyTests(Base):
    def test_fixed_words_only(self):
        write_records(self.root, {"codex": record("codex", timed_out=True), "copilot": record("copilot", signin="no"),
                                  "kimi": record("kimi", limit=True), "amp": record("amp")})
        self.assertEqual([probecount.why_not(self.root, r) for r in ("codex", "copilot", "kimi", "amp", "droid")],
                         ["timed_out", "not_signed_in", "limit", "no_answer", "missing"])


if __name__ == "__main__":
    unittest.main()
