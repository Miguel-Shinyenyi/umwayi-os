"""G-0449: (1) Muse takes `models:` after muse-spark-1.3 and moves only on a usage limit (its credits used up); (2) a usage limit in ANY
role run writes the at-limit record that every draw reads; (3) a judge run says `Session: NAME new|resumed|none (judge run)`; and one
silent judge gives one failure row. Fakes only."""
import contextlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelog, judgeprime
from umwayi import agents, failurectx, helpersession, kill, modelturn, roleseats
from tests.test_g0447_all_role_rotation import Planted

DAY1, DAY2 = "2026-12-22", "2026-12-23"


class _Fake:
    script, seen = [], []

    def __init__(self, root, agent, prompt, clock, **kw):
        self.agent, self.model_gone_name, self.model_used_up = agent, None, False

    def go(self):
        type(self).seen.append(self.agent.model)
        code, klass = type(self).script.pop(0)
        agents._LAST_ROUTE.clear()
        agents._LAST_ROUTE.update(limit=klass == "usage_limit", klass=klass)
        self.model_used_up = klass == "usage_limit" and self.agent.platform in ("muse", "opencode", "claude-code")
        return agents.Result(code, [f"ran {self.agent.model}"])


class Base(unittest.TestCase):
    def build(self, agent):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / kill.STATE_DIR).mkdir()
        _Fake.seen, _Fake.script = [], []
        self.agent = agent
        for p in (mock.patch.object(agents, "_Run", _Fake), mock.patch.object(agents, "load", lambda r, g=None: [self.agent]),
                  mock.patch.object(agents, "with_workdir", lambda r, a, w: a), mock.patch.object(agents, "check_prompt", lambda p, pl: p),
                  mock.patch.object(agents, "check_options", lambda a, c, m, e: agents.RunOptions()),
                  mock.patch.object(helpersession, "use", lambda *a, **k: contextlib.nullcontext(None))):
            p.start()
            self.addCleanup(p.stop)

    def go(self, day, *script):
        _Fake.script = list(script)
        return agents.run_agent(self.root, "d", "do it", lambda: day)


class MuseTurnTests(Base):
    def muse(self, **kw):
        return agents.Agent(name="d", platform="muse", command="muse", transport="cli", workdir="/w", max_turns=7, **kw)

    def test_the_validator_takes_models_for_muse_after_the_standing_model(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        (base / "w").mkdir()
        (base / "r").mkdir()
        head = f"agents:\n  - name: a\n    platform: muse\n    command: muse\n    workdir: {base / 'w'}\n"
        found, problems = agents.check_text(head + "    models: [muse-two, muse-three]\n", base / "r")
        self.assertEqual((problems, found[0].models), ([], ("muse-two", "muse-three")))
        for bad in ("[muse-spark-1.3]", "[a b]", "[]", "[-x]", "[m, m]"):
            self.assertTrue(agents.check_text(head + f"    models: {bad}\n", base / "r")[1], bad)

    def test_a_usage_limit_moves_muse_to_the_next_model_and_another_failure_does_not(self):
        self.build(self.muse(models=("muse-two",)))
        self.go(DAY1, (1, "other"))
        self.assertEqual(_Fake.seen, ["muse-spark-1.3"])
        _Fake.seen = []
        r = self.go(DAY1, (1, "usage_limit"), (0, "other"))
        self.assertEqual((r.code, _Fake.seen), (0, ["muse-spark-1.3", "muse-two"]))
        self.assertEqual(roleseats.helpers_out(self.root), set())

    def test_every_muse_model_used_up_marks_the_helper_for_the_day_only(self):
        self.build(self.muse(models=("muse-two",)))
        r = self.go(DAY1, (1, "usage_limit"), (1, "usage_limit"))
        self.assertTrue(any(l.startswith("Helper d: every free model is used up until ") and l.endswith(", the next helper takes the seat.") for l in r.lines), r.lines)
        self.assertEqual(roleseats.helpers_out(self.root), {"muse"})
        self.assertEqual(roleseats.helpers_out(self.root, now=time.time() + 6 * 3600), set())  # G-0456: Muse's window is 5 hours; then it is back and the next ask is the probe

    def test_the_credit_words_of_muse_are_the_signal(self):
        from umwayi import muse
        self.assertTrue(muse.no_credits('{"payload_type": "run.error", "payload": {"message": "No usage credits left"}}'))
        self.assertFalse(muse.no_credits('{"payload_type": "run.error", "payload": {"message": "boom"}}'))


class AnyRoleLimitTests(Base):
    def test_a_usage_limit_of_any_run_writes_the_at_limit_record_and_another_failure_does_not(self):
        for platform, command in (("droid", "droid"), ("opencode", "opencode"), ("muse", "muse")):
            with self.subTest(platform=platform):
                kw = {"provider": "ollama", "model": "ollama/m"} if platform == "opencode" else {}
                self.build(agents.Agent(name="d", platform=platform, command=command, transport="cli", workdir="/w", max_turns=7, **kw))
                self.go(DAY1, (1, "network"))
                self.assertNotIn("d", roleseats.out_today_names(self.root))
                self.go(DAY1, (1, "usage_limit"))
                self.assertIn("d", roleseats.out_today_names(self.root))
                self.assertNotIn("d", roleseats.out_today_names(self.root, now=time.time() + 40 * 86400))  # G-0456: back after its return time


class DrawsTests(Planted):
    def test_the_draws_skip_that_agent_the_same_day(self):
        modelturn.note_usage_limit(self.root, "w-codex", roleseats.today())
        modelturn.note_usage_limit(self.root, "r-codex", roleseats.today())
        for kind in ("builder", "tester", "guide"):
            self.assertFalse(any(self.plat[n] == "codex" for n in roleseats.eligible(self.root, kind)), kind)


class SessionLineTests(unittest.TestCase):
    def run_judge(self, state):
        lines = []
        ticks = iter(range(1, 50))
        log = judgelog.JudgeLog(lines.append, inner=lambda r, a, p: "", clock=lambda: float(next(ticks)))
        with mock.patch.object(judgeprime, "session_state", lambda root, agent: state):
            log.run(tempfile.gettempdir(), "u-muse", "You are a judge.\nNonce: ab12cd34")
        return lines

    def test_each_state_prints_one_fixed_line_per_judge_run(self):
        for state in ("new", "resumed", "none"):
            lines = self.run_judge(state)
            self.assertIn(f"Session: u-muse {state} (judge run)", lines, state)
            self.assertEqual(sum(1 for x in lines if x.startswith("Session: ")), 2, "the first ask and the one word ask")

    def test_no_line_when_the_state_is_unknown(self):
        self.assertFalse([x for x in self.run_judge(None) if x.startswith("Session: ")])

    def test_state_is_read_from_the_session_record(self):
        with mock.patch.object(judgeprime, "_session", lambda root, helper: ("droid", None)):
            self.assertEqual(judgeprime.session_state("/r", "x"), "none")
        with mock.patch.object(judgeprime, "_session", lambda root, helper: ("droid", "k")), \
                mock.patch.object(helpersession, "read_record", lambda root, key: None):
            self.assertEqual(judgeprime.session_state("/r", "x"), "new")
        with mock.patch.object(judgeprime, "_session", lambda root, helper: ("droid", "k")), \
                mock.patch.object(helpersession, "read_record", lambda root, key: {"count": 3}):
            self.assertEqual(judgeprime.session_state("/r", "x"), "resumed")


class OneRowTests(unittest.TestCase):
    def test_one_silent_judge_gives_one_failure_row_though_it_is_asked_twice(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        ticks = iter(range(1, 50))
        log = judgelog.JudgeLog(lambda s: None, inner=lambda r, a, p: "", clock=lambda: float(next(ticks)))
        log.run(root, "u-muse", "You are a judge.\nNonce: ab12cd34")
        self.assertEqual(log.asks, 2)
        self.assertEqual(len(failurectx.read_rows(root)), 1)


if __name__ == "__main__":
    unittest.main()
