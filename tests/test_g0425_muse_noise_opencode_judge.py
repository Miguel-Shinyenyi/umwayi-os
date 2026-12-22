"""G-0425 (Q-1181, Q-1188): a warm turn of Muse prints a count and not its event lines; a judge run that ended with a bad exit
names its class in one fixed word, and exit 2 of a passable class is asked once more."""
import io
import json
import unittest
from contextlib import redirect_stdout

from deploy import judgelog, shadow
from umwayi import agents, panel, verdictwhy

N = "ab12cd34"
SECRET = "SECRET-REPLY-TEXT-9876"
EVENT = json.dumps({"schema_version": 1, "payload_type": "run.terminal.completed", "payload": {"terminal": "completed", "text": SECRET}})


class Pipe:
    def __init__(self, data):
        self.buf = io.BytesIO(data)

    def read(self, n):
        return self.buf.read(n)

    def close(self):
        pass


class Proc:
    def __init__(self, data):
        self.stdout = Pipe(data)


def drain(quiet):
    run = object.__new__(agents._Run)
    run.proc = Proc((EVENT + "\n" + EVENT + "\n").encode())
    run.muse_output = bytearray()
    run.mode = agents.RUN
    run.agent = type("A", (), {"platform": "muse", "name": "u-muse"})()
    run._muse_quiet = quiet
    out = io.StringIO()

    class Out(io.StringIO):
        buffer = None
    fake = Out()
    import sys
    old, sys.stdout = sys.stdout, fake
    try:
        run._muse_drain()
    finally:
        sys.stdout = old
    return fake.getvalue(), bytes(run.muse_output)


class MuseNoise(unittest.TestCase):
    def test_a_normal_run_still_echoes_every_event(self):
        text, kept = drain(False)
        self.assertEqual(text.count("run.terminal.completed"), 2)
        self.assertEqual(kept.count(b"run.terminal.completed"), 2)

    def test_a_quiet_run_prints_one_count_and_still_keeps_the_scan_bytes(self):
        text, kept = drain(True)
        self.assertEqual(text, agents.QUIET_LINE % 2 + "\n")
        self.assertNotIn("{", text)
        self.assertNotIn(SECRET, text)
        self.assertEqual(kept.count(b"run.terminal.completed"), 2)

    def test_the_context_counts_and_resets(self):
        self.assertEqual(agents._QUIET[0], 0)
        with agents.quiet_events():
            with agents.quiet_events():
                self.assertEqual(agents._QUIET[0], 2)
            self.assertEqual(agents._QUIET[0], 1)
        self.assertEqual(agents._QUIET[0], 0)
        try:
            with agents.quiet_events():
                raise ValueError("x")
        except ValueError:
            pass
        self.assertEqual(agents._QUIET[0], 0)


class ExitClass(unittest.TestCase):
    def test_each_class(self):
        cases = {"Error: not logged in": "no_login", "401 Unauthorized": "no_login", "ProviderModelNotFoundError": "no_model",
                 "usage: umwayi agent": "bad_args", "Nothing was started.": "refused", "request timed out": "timed_out",
                 "ECONNRESET": "network", "boom": "other", "": "other", None: "other"}
        for text, word in cases.items():
            self.assertEqual(verdictwhy.exit_class(text), word, text)
        for word in cases.values():
            self.assertIn(word, verdictwhy.EXIT_CLASSES)

    def test_the_result_is_a_fixed_word_never_the_text(self):
        self.assertIn(verdictwhy.exit_class(f"{SECRET} login"), verdictwhy.EXIT_CLASSES)

    def test_the_run_notes_the_class_only_for_a_bad_exit(self):
        shadow._note("ran", 2, False, klass="no_login")
        self.assertEqual(shadow.last_outcome()["klass"], "no_login")
        shadow._note("ran", 0, False)
        self.assertNotIn("klass", shadow.last_outcome())


class Fake:
    def __init__(self, answers, code=2, klass="other", limit=False):
        self.answers, self.code, self.klass, self.limit, self.prompts = list(answers), code, klass, limit, []

    def __call__(self, root, agent, p, *a, **kw):
        self.prompts.append(p)
        shadow._note("ran", self.code, self.limit, klass=self.klass)
        return self.answers.pop(0)


class Exit2(unittest.TestCase):
    def setUp(self):
        self.lines, self.ticks = [], iter(range(100, 400))

    def log(self, fake):
        return judgelog.JudgeLog(self.lines.append, inner=fake, clock=lambda: float(next(self.ticks)))

    def run_judge(self, fake):
        return self.log(fake).run("/r", "u-opencode", f"You are a judge.\nNonce: {N}")

    def test_the_line_names_the_exit_class(self):
        self.run_judge(Fake(["", ""]))
        self.assertIn("error class none, exit class other)", self.lines[0])
        self.assertNotIn(SECRET, " ".join(self.lines))

    def test_exit_2_of_a_passable_class_is_asked_once_more(self):
        fake = Fake(["", f"{panel.TAG} {N} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "fine"})])
        text = self.run_judge(fake)
        self.assertEqual(len(fake.prompts), 2)
        self.assertIn("asking once more", " ".join(self.lines))
        self.assertIn(panel.TAG, text)

    def test_exit_2_that_cannot_pass_is_not_asked_again(self):
        for klass in verdictwhy.NO_RETRY:
            fake = Fake([""], klass=klass)
            self.run_judge(fake)
            self.assertEqual(len(fake.prompts), 1, klass)

    def test_other_bad_exits_and_limits_are_not_asked_again(self):
        # G-0449: a usage limit is out for the vote and is never asked again. A failed run of no special class (exit 1 or 3) is asked
        # ONCE for one word since G-0446 (`JudgeLog._repair`, pinned by tests/test_g0415_judge_why.py), and not a third time.
        fake = Fake([""], limit=True)
        self.run_judge(fake)
        self.assertEqual(len(fake.prompts), 1)
        for code in (1, 3):
            fake = Fake(["", ""], code=code)
            self.run_judge(fake)
            self.assertEqual(len(fake.prompts), 2, code)

    def test_an_exit_0_line_is_unchanged(self):
        shadow.forget_outcome()
        fake = Fake(["prose", "prose"], code=0, klass=None)
        self.run_judge(fake)
        self.assertNotIn("exit class", self.lines[0])


if __name__ == "__main__":
    unittest.main()
