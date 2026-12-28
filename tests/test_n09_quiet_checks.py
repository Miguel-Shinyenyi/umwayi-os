"""N09 (Q-1875, Q-1884, Q-1883, Q-1899): four faults of the logs of e2e51 and e2e52. Fixtures only: no network, no helper CLI, no login file read.

Q-1875: a run set to ask a person for approval is its own cause, not a usage limit, so the judge is not benched for the slice.
Q-1884: the session store does not copy the unit of a helper that is benched or out of usage while the store holds it (the pass cap stays).
Q-1883: the Copilot sign in check reads login files (existence and size only) and spends no request; only no files runs the real check.
Q-1899: the notice of a pull request names its state: open, waiting for the veto window, merged."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import container, judgelog, judgeslice, notify, rootstate as rs, sessionstore, shadow, snapshot
from tests.test_g0415_judge_why import Fake, prompt
from umwayi import agentresults, failcause, routeplatform, verdictwhy

APPROVAL = ("Agent u-codex exited with code 1 (exit 2).\n"
            "Error: this run is configured to ask a human for approval, but no human can answer. Set approval_policy to never.\n"
            "The usage limit of that setting is zero.\nNothing was started (exit 2).")


class Noted(Fake):
    """A judge run that ends as `shadow._agent_run` notes it: the refusal and the limit flag are read from the text of the run."""
    def __init__(self, text, code, answers=("",) * 4):
        super().__init__(list(answers), code=code)
        self.text = text

    def __call__(self, root, agent, p, *a, **kw):
        self.prompts.append(p)
        refusal = verdictwhy.refusal(self.text) if self.code == 2 else None
        shadow._note("ran", self.code, shadow.limit_in(self.text), klass=refusal["klass"] if refusal else verdictwhy.run_class(self.text), refusal=refusal)
        shadow._LAST["tail"] = [x for x in self.text.splitlines() if x]
        return self.answers.pop(0)


class ApprovalPolicyTests(unittest.TestCase):
    def test_the_one_classifier_names_the_setting(self):
        self.assertEqual(failcause.classify("codex", 2, APPROVAL)[0], failcause.APPROVAL_POLICY)
        self.assertIn(failcause.APPROVAL_POLICY, failcause.CAUSES)
        self.assertIn("not out of usage", failcause.line("codex", failcause.APPROVAL_POLICY))

    def test_a_real_usage_limit_is_still_a_usage_limit(self):
        self.assertEqual(failcause.classify("codex", 2, "You have reached your usage limit. Resets in 3h.")[0], failcause.OUT_OF_USAGE)
        self.assertEqual(verdictwhy.refusal("Nothing was started (exit 2). Usage limit reached, resets in 3h")["words"], "limit")
        self.assertTrue(shadow.limit_in("quota exceeded"))
        self.assertTrue(routeplatform.limit_hit("codex", "usage limit reached"))

    def test_the_refusal_words_and_the_exit_class(self):
        self.assertEqual(verdictwhy.refusal(APPROVAL), {"klass": "refused", "words": "approval_policy", "until": None})
        self.assertEqual(verdictwhy.exit_class(APPROVAL), "refused")
        self.assertFalse(shadow.limit_in(APPROVAL))
        self.assertFalse(routeplatform.limit_hit("codex", APPROVAL))

    def test_the_judge_is_not_benched_and_the_cause_is_its_own(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        judgeslice.begin(root, "s1")
        lines = []
        ticks = iter(range(100, 900))
        judgelog.JudgeLog(lines.append, inner=Noted(APPROVAL, 2), clock=lambda: float(next(ticks))).run(root, "u-codex", prompt())
        results = (Path(root) / agentresults.FILE).read_text()
        self.assertIn("approval_policy", results)
        self.assertNotIn("usage_limit", results)
        self.assertEqual(judgeslice.out_slice(root), set(), "not out for the slice")
        self.assertTrue(any("approval_policy" in x and "not benched" in x for x in lines), lines)
        self.assertFalse(any("limit words: yes" in x for x in lines), lines)


class IdleUnitTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.base, ignore_errors=True))
        self.home, self.store = self.base / "home", self.base / "store"
        self.agy = self.home / ".gemini" / "antigravity-cli" / "conversations"
        self.agy.mkdir(parents=True)
        (self.agy / "c1.pb").write_bytes(b"x" * 4096)
        self.claude = self.home / ".claude" / "projects"
        self.claude.mkdir(parents=True)
        (self.claude / "s.jsonl").write_text("{}")
        self.t = [0.0]

    def save(self, seen, **kw):
        lines = []
        n = sessionstore.save_changed(self.store, self.home, seen, lines.append, now=lambda: self.t[0], clock=lambda: 1766634498, **kw)
        return n, lines

    def stored(self, name):
        return (self.store / sessionstore.STORE / "home" / name).exists()

    def test_the_pass_cap_is_unchanged(self):
        self.assertEqual(sessionstore.PASS_CAP, 40 * 1024 * 1024)

    def test_a_benched_helper_unit_is_not_saved_again_while_the_store_holds_it(self):
        self.assertEqual(self.save({})[0], 2)  # the first slice saves both units
        (self.agy / "c1.pb").write_bytes(b"y" * 4096)  # the metadata moved (a new slice, a new mtime), the seen record is empty again
        (self.claude / "s.jsonl").write_text('{"a": 1}')
        idle = sessionstore.idle_prefixes(["agy"])
        self.assertEqual(idle, ("home/.gemini",))
        n, lines = self.save({}, idle=idle)
        self.assertEqual(n, 1, "only the unit of the helper that ran is saved")
        self.assertEqual(self.save({}, idle=idle, force=True)[0], 1, "the slice end skips it too")
        self.assertEqual((self.store / sessionstore.STORE / "home" / ".gemini" / "antigravity-cli" / "conversations" / "c1.pb").read_bytes(), b"x" * 4096)

    def test_a_helper_that_is_not_benched_is_saved_as_before(self):
        self.save({})
        (self.agy / "c1.pb").write_bytes(b"y" * 4096)
        self.assertEqual(self.save({}, idle=sessionstore.idle_prefixes(["claude"]))[0], 1)  # agy changed and agy is not idle: saved
        kept = self.store / sessionstore.STORE / "home" / ".gemini" / "antigravity-cli" / "conversations" / "c1.pb"
        self.assertEqual(kept.read_bytes(), b"y" * 4096)

    def test_a_unit_the_store_does_not_hold_is_saved_once_even_when_benched(self):
        self.assertEqual(self.save({}, idle=sessionstore.idle_prefixes(["agy"]))[0], 2)
        self.assertTrue(self.stored(".gemini/antigravity-cli/conversations"))

    def test_the_container_reads_the_marks_of_the_slice_start(self):
        project = SimpleNamespace(id="toy", home=str(self.home))
        with mock.patch("deploy.signinwatch.agents_by_cli", return_value={"agy": ["u-agy"], "codex": ["u-codex"]}), \
                mock.patch("deploy.signinwatch.signed_out", return_value=["codex"]), \
                mock.patch("deploy.signinwatch.out_of_usage", return_value=["agy"]):
            got = container.idle_store_paths(project)
        self.assertEqual(sorted(got), ["home/.codex", "home/.gemini"])
        with mock.patch("deploy.signinwatch.agents_by_cli", return_value={}):
            self.assertEqual(container.idle_store_paths(project), ())


class CopilotFilesTests(unittest.TestCase):
    def project(self, files):
        home = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(home, ignore_errors=True))
        os.makedirs(os.path.join(home, ".copilot"))
        for name, size in files:
            Path(home, ".copilot", name).write_bytes(b"z" * size)  # only the size counts; the bytes are never read
        return SimpleNamespace(id="toy", user="u", home=home)

    def run_check(self, project, environ=None):
        calls = []

        def runner(argv, **kw):
            calls.append(argv)
            import subprocess
            return subprocess.CompletedProcess(argv, 3, stdout=b"Error: not authenticated\n", stderr=b"")
        env = {"UMWAYI_PROBE": "1", **(environ or {})}
        result = container.copilot_run(project, env, lambda c: "/usr/bin/copilot", runner)
        return result, calls, container.copilot_check(project, env, lambda c: "/usr/bin/copilot", (), runner=runner, result=result)

    def test_login_files_stand_so_no_request_is_spent(self):
        result, calls, line = self.run_check(self.project([("config.json", 10), ("token", 4)]))
        self.assertEqual(calls, [])
        self.assertEqual(container.copilot_word(result), "files")
        self.assertEqual(line, container.COPILOT_FILES_LINE % 2)
        self.assertIn("no request was spent", line)

    def test_no_login_file_runs_the_one_real_check(self):
        result, calls, line = self.run_check(self.project([("empty", 0)]))  # an empty file is no login
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][-4:], ["/usr/bin/copilot", "-p", "hi", "--no-auto-update"])
        self.assertEqual(container.copilot_word(result), "fail")
        self.assertTrue(line.startswith("Copilot check in this slice: exit 3"), line)

    def test_the_sign_in_probe_spends_no_request_either(self):
        probe = container.signin_probe(self.project([("t", 3)]), {"UMWAYI_PROBE": "1", container.COPILOT_ENV: "files"}, lambda c: "/c",
                                       runner=mock.Mock(side_effect=AssertionError("a request was spent")))
        self.assertIs(probe("copilot"), True)


class PullStateTests(unittest.TestCase):
    T1 = ("G-0001", "T-01")

    def texts(self, old, new):
        return [(m.kind, m.key, m.text) for m in notify.events("toy", "2026-01-01", old, new, 100)]

    def state(self, **kw):
        base = dict(kill=False, spent_uu=0, owner_rows=(), tasks={}, plans=(), pulls={})
        base.update(kw)
        return rs.RootState(**base)

    def test_an_open_pull_request_is_not_done(self):
        got = self.texts(self.state(tasks={self.T1: "running"}), self.state(tasks={self.T1: "in review"}, pulls={self.T1: 12}))
        self.assertEqual([(k, key) for k, key, _ in got], [("note", "pull:12")])
        self.assertIn("is open", got[0][2])
        self.assertIn("not merged yet", got[0][2])
        self.assertNotIn("Done", notify.KINDS[got[0][0]][1])

    def test_a_pull_request_in_the_veto_window_says_so(self):
        new = self.state(tasks={self.T1: "in review"}, pulls={self.T1: 12}, waiting_pulls=(12,))
        got = self.texts(self.state(tasks={self.T1: "running"}), new)
        self.assertEqual([(k, key) for k, key, _ in got], [("note", "pullwait:12")])
        self.assertIn("veto window", got[0][2])

    def test_a_merged_pull_request_is_done(self):
        old = self.state(tasks={self.T1: "in review"}, pulls={self.T1: 12})
        got = self.texts(old, self.state(tasks={self.T1: "merged"}))
        self.assertIn(("done", "pullmerged:12"), [(k, key) for k, key, _ in got])
        self.assertIn("is merged", [t for _, key, t in got if key == "pullmerged:12"][0])

    def test_every_text_is_safe(self):
        for text in (m.text for m in notify.events("toy", "2026-01-01", self.state(tasks={self.T1: "running"}),
                                                    self.state(tasks={self.T1: "in review"}, pulls={self.T1: 12}, waiting_pulls=(12,)), 100)):
            self.assertTrue(notify.safe(text), text)

    def test_the_root_state_reads_the_veto_window_file_of_the_home(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(home, ignore_errors=True))
        (home / "root").mkdir()
        (home / rs.MERGE_WAITS).write_text(json.dumps({"12": {"head": "abc", "at": 1.0}, "99": {"head": "d", "at": 2.0}}))
        self.assertEqual(rs._waiting(home / "root", {12, 13}), (12,))
        self.assertEqual(rs._waiting(home / "nowhere" / "root", {12}), ())


if __name__ == "__main__":
    unittest.main()
