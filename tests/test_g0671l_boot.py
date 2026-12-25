"""G-0671 (e2e31 F8, Fmin2, X12, Q-1320, B5, B6, Q-1321, Q-1327): the switch line, the boot advice, the seed rewrite, the probe time, the Bedrock hint and the sign in watch time."""
import tempfile
import unittest
from pathlib import Path

from deploy import boot, container, seed, signinwatch
from umwayi import switches


class SwitchLineTests(unittest.TestCase):
    def test_needs_you_off_is_in_the_first_line_and_on_stays_as_before(self):
        base = {"session_probe": False, "model_rows": False, "seed_goal": True, "seed_queue": True}
        self.assertEqual(switches.first_line(dict(base, needs_you_panel=True)), "Switches: session_probe off, model_rows off, seed_goal on, seed_queue on")
        self.assertTrue(switches.first_line(dict(base, needs_you_panel=False)).endswith(", needs_you_panel off"))


class BootAdviceTests(unittest.TestCase):
    def test_a_task_advice_names_its_goal(self):
        for how in ("ask", "handled", "failed"):
            text = boot.skip_play_line(("goal G-M0071 (approved)", "G-M0071", (how, "T-01")))
            self.assertIn("Task T-01 of goal G-M0071", text, how)


AGENTS = "agents:\n  - name: u-a\n    platform: claude-code\n    command: claude\n    workdir: /Users/example/none-here\n"


class SeedRewriteTests(unittest.TestCase):
    def test_a_second_seed_of_the_same_file_rewrites_and_replaces_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            store, home = base / "store", base / "home"
            root = home / "root"
            (root / ".git" / "info").mkdir(parents=True)
            for n in range(2):
                (store / "seed").mkdir(parents=True, exist_ok=True)
                (store / "seed" / "agents.yaml").write_text(AGENTS, encoding="utf-8")
                (store / "seed" / ".again").write_text("", encoding="utf-8")
                seed.apply(store, home, None, lambda *a: None, lambda *a: None, "toy")
                lines = []
                got = seed.place(home, root, lines.append, "toy")
                if n == 0:
                    self.assertEqual(got.get("workdirs"), 1)
                else:
                    self.assertNotIn("workdirs", got)
                    self.assertFalse([x for x in lines if "was rewritten" in x or "the seed replaced" in x], lines)


class ProbeLineTests(unittest.TestCase):
    def test_a_short_step_says_nothing_and_a_long_one_says_its_seconds(self):
        self.assertEqual(container.signin_probe_line("toy", 3), "")
        self.assertIn("took 93 s", container.signin_probe_line("toy", 93.4))
        self.assertEqual(container.signin_probe_line("toy", None), "")


class BedrockHintTests(unittest.TestCase):
    def test_a_bedrock_route_says_why_it_is_not_known_and_what_to_do(self):
        out = []

        class P:
            id = "toy"
        container.signin_lines(P(), {}, {"bedrock-aider": ["u-x"]}, out.append)
        self.assertEqual(len(out), 1)
        self.assertIn("never probed", out[0])
        self.assertNotIn("aws configure", out[0])  # G-0681e (e2e33 A4) on purpose: a shadow slice names no owner step for a Bedrock route; the credentials sit with the proxy
        self.assertIn("no sign in is asked of the owner", out[0])


class WatchTimeTests(unittest.TestCase):
    def test_the_span_words(self):
        self.assertEqual(signinwatch._span(300), "5 min")
        self.assertEqual(signinwatch._span(3 * 3600 + 600), "3 h 10 min")
        self.assertEqual(signinwatch._span(3 * 86400 + 4 * 3600), "3 d 4 h")


if __name__ == "__main__":
    unittest.main()
