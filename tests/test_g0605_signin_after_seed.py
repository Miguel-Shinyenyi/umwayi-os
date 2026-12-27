"""G-0605 (e2e28, Q-1298): the sign-in marks and probes run in the driver after the seed step, when agents.yaml is readable. Fakes only: no CLI is run."""
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, driver, seed
from umwayi import roleseats

YAML = ("agents:\n"
        "  - name: c-a\n    platform: claude-code\n    command: claude\n    model: sonnet\n    workdir: /no-such-owner-folder/c\n"
        "  - name: x-a\n    platform: codex\n    command: codex\n    workdir: /no-such-owner-folder/x\n"
        "  - name: v-a\n    platform: vibe\n    command: vibe\n    workdir: /no-such-owner-folder/v\n")


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0605-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "root").mkdir()
        (self.home / ".seed").mkdir()
        (self.home / ".seed" / "agents.yaml").write_text(YAML, encoding="utf-8")
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=None, repo="r", kind="self")
        self.out = []

    def driver(self, environ):
        return driver.Driver(self.project, home=str(self.home), environ=environ, out=self.out.append)

    def seeded(self):
        seed.place(self.home, self.home / "root", lambda line: None, "toy")


class EarlyPassTests(Fixture):
    def test_the_early_pass_says_when_the_agents_file_could_not_be_read(self):
        def boom():
            raise ValueError("secret text that must not be printed")
        self.assertEqual(container.signin_marks(self.project, {"claude": True}, self.out.append, load=boom), [])
        self.assertEqual(self.out[-1], "project toy: Sign-in check: the agents file could not be read (ValueError), the probes run after the seed step")
        self.assertNotIn("secret", " ".join(self.out))

    def test_the_states_word_round_trips_names_and_booleans_only(self):
        word = container.signin_states_word({"codex": False, "claude": True, "x": None})
        self.assertEqual(word, "claude=1,codex=0")
        self.assertEqual(container.signin_states_of(word), {"claude": True, "codex": False})
        self.assertEqual(container.signin_states_word({}), "-")
        self.assertEqual(container.signin_states_of("-"), {})


class DriverPassTests(Fixture):
    def asked(self, answers):
        seen = []

        def probe_of(project, environ, which, direct=False):
            seen.append(("direct", direct, environ.get(container.PROBE_ENV)))

            def one(cli):
                seen.append(cli)
                return answers.get(cli)
            return one
        return probe_of, seen

    def test_without_the_env_word_nothing_runs(self):
        self.seeded()
        probe_of, seen = self.asked({})
        self.assertEqual(self.driver({}).signin_marks(probe_of=probe_of), [])
        self.assertEqual((self.out, seen), ([], []))

    def test_after_the_seed_step_every_working_cli_is_probed_and_has_a_line(self):
        self.seeded()
        probe_of, seen = self.asked({"vibe": True})
        d = self.driver({driver.SIGNIN_ENV: "claude=1,codex=1"})
        self.assertEqual(d.signin_marks(probe_of=probe_of), [])
        self.assertEqual(seen, [("direct", True, "1"), "vibe"])  # claude and codex came from the early states
        # G-0674b (e2e31 B3): claude and codex were said by the early pass of the container, so the late pass says only what is new
        self.assertEqual(self.out, ["project toy: Sign-in check: vibe signed in", "Project toy: Sign-in result after the probes: signed in (vibe)."])  # G-0714e: one line with the final state

    def test_a_failing_probe_marks_that_clis_agents_sign_in(self):
        self.seeded()
        probe_of, _ = self.asked({"vibe": False})
        d = self.driver({driver.SIGNIN_ENV: "-"})
        self.assertEqual(d.signin_marks(probe_of=probe_of), ["vibe"])
        self.assertIn("project toy: Sign-in check: vibe not signed in", self.out)
        self.assertEqual(roleseats.not_ready(str(self.home / "root"), home=str(self.home)).get("v-a"), "sign_in")

    def test_before_the_seed_step_it_says_so_and_a_fault_never_raises(self):
        probe_of, _ = self.asked({})
        d = self.driver({driver.SIGNIN_ENV: "claude=1"})
        self.assertEqual(d.signin_marks(probe_of=probe_of), [])
        self.assertIn("the agents file is not placed yet", self.out[-1])  # G-0666c (e2e31 F2): a missing agents file is a state, not a fault; a real fault keeps the old line (test above)
        self.assertEqual(d.signin_marks(marks=lambda *a, **k: 1 / 0, probe_of=probe_of), [])

    def test_the_direct_probe_starts_no_runuser(self):
        calls = []
        probe = container.signin_probe(self.project, {"UMWAYI_PROBE": "1"}, lambda n: "/bin/" + n, direct=True,
                                       runner=lambda argv, **kw: calls.append(list(argv)) or types.SimpleNamespace(returncode=0, stdout=b"", stderr=b""))
        probe("vibe")
        self.assertTrue(calls)
        self.assertNotIn("runuser", calls[0][0])


if __name__ == "__main__":
    unittest.main()
