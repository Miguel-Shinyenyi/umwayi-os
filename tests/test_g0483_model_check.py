"""G-0483 C (Q-1221): the models of an agent against the list the helper prints (deploy/modelcheck.py, container.check_agent_models)."""
import types
import unittest
from pathlib import Path

from deploy import container, modelcheck

FIXTURE = (Path(__file__).resolve().parent / "fixtures" / "droid_invalid_model.txt").read_text(encoding="utf-8")


class ParseTests(unittest.TestCase):
    def test_the_real_droid_text_gives_its_list(self):
        names = modelcheck.parse_droid(FIXTURE)
        self.assertIn("claude-sonnet-5-5", names)
        self.assertIn("muse-spark-1.3", names)
        self.assertGreater(len(names), 50)
        self.assertNotIn("No", names)

    def test_a_text_with_no_list_gives_none(self):
        self.assertEqual(modelcheck.parse_droid("Error: not logged in"), [])
        self.assertEqual(modelcheck.parse_droid(None), [])

    def test_unknown_names_are_returned_in_order_without_case(self):
        listed = modelcheck.parse_droid(FIXTURE)
        self.assertEqual(modelcheck.unknown(["Claude-Sonnet-5-5", "mistral-5-nano", "default", "zz-9"], listed),
                         ["mistral-5-nano", "zz-9"])
        self.assertEqual(modelcheck.unknown(["anything"], []), [])  # no list was read: nothing is called unknown


class WarmTests(unittest.TestCase):
    project = types.SimpleNamespace(home="/nonexistent-home", user="u", id="toy")

    def test_the_log_line_names_the_agent_and_the_unknown_model_and_the_helper_is_started_once(self):
        out, runs = [], []

        def runner(argv, env, cwd, timeout):
            runs.append(argv)
            return FIXTURE

        rows = [("u-droid", "droid", ("claude-sonnet-5-5", "mistral-5-nano")), ("u-droid2", "droid", ("gpt-5.5",)),
                ("u-claude", "claude-code", ("x",)), ("u-none", "droid", ())]
        n = container.check_agent_models(self.project, out.append, which=lambda x: x, runner=runner, agents_of=lambda root: rows)
        self.assertEqual(n, 1)
        self.assertEqual(out, ["Models: u-droid lists mistral-5-nano, droid does not know it"])
        self.assertEqual(runs, [["droid", "exec", "-m", "zzz", "hi"]])

    def test_a_helper_that_prints_no_list_gives_no_line(self):
        out = []
        n = container.check_agent_models(self.project, out.append, which=lambda x: x, runner=lambda *a: "boom",
                                         agents_of=lambda root: [("u-droid", "droid", ("x-1",))])
        self.assertEqual((n, out), (0, []))


if __name__ == "__main__":
    unittest.main()
