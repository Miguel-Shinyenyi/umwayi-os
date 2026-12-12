"""The owner, 2026-12-12: "have it change across the free multiple models when one is used up".

An OpenCode agent may name further models (`models:` in agents.yaml). A model that answers a prompt with a usage limit
error is written down for the day in the root's state folder, and the run is done again with the next one. The run
tests start `python -m umwayi agent run o` as a real child process with the fake `opencode acp`.
"""

import json
import unittest

from umwayi import acp, agents, kill

from tests.agents.test_agents_opencode_file import oc
from tests.agents.test_agents_opencode_run import RunCase

A, B, C = "ollama/m", "ollama/second", "ollama/third"


class TheErrorTests(unittest.TestCase):
    def test_only_a_usage_limit_error_counts_as_used_up(self):
        yes = ({"error": {"code": -32603, "message": "Free usage limit reached. Connect a provider."}},
               {"error": {"code": 1, "message": "Internal error", "data": {"details": "Rate limit exceeded"}}},
               {"error": {"code": 1, "message": "quota exceeded"}})
        no = ({"error": {"code": -32603, "message": "Internal error"}}, {"error": "usage limit"}, {"result": {}},
              {"error": {"code": 1, "message": None}})
        self.assertTrue(all(acp._is_limit_error(m) for m in yes))
        self.assertFalse(any(acp._is_limit_error(m) for m in no))


class TheFileAndTheTurnTests(RunCase):
    def models(self, *more):
        self.write_agents(oc(provider="ollama", model=A, workdir=str(self.deep),
                             extra="    models:\n" + "".join(f"      - {m}\n" for m in more)))

    def used_up(self):
        path = self.root / kill.STATE_DIR / agents.MODELS_USED_UP
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def test_the_models_key_is_checked(self):
        self.models(B, C)
        [agent] = agents.load(self.root)
        self.assertEqual((agent.model, agent.models), (A, (B, C)))
        for bad in ((A,), (B, B), ("other/x",), ("no-slash",)):
            self.models(*bad)
            with self.assertRaises(Exception):
                agents.load(self.root)

    def test_the_model_in_use_is_the_first_one_not_used_up_today(self):
        self.models(B, C)
        [agent] = agents.load(self.root)
        (self.root / kill.STATE_DIR).mkdir(exist_ok=True)
        self.assertEqual(agents.model_now(self.root, agent, "2026-12-12"), A)
        self.assertTrue(agents.mark_used_up(self.root, agent, A, "2026-12-12"))
        self.assertEqual(agents.model_now(self.root, agent, "2026-12-12"), B)
        self.assertEqual(agents.model_now(self.root, agent, "2026-12-13"), A)  # a new day: the first one again
        agents.mark_used_up(self.root, agent, B, "2026-12-12")
        agents.mark_used_up(self.root, agent, C, "2026-12-12")
        self.assertEqual(agents.model_now(self.root, agent, "2026-12-12"), A)  # every one used up: the first again
        (self.root / kill.STATE_DIR / agents.MODELS_USED_UP).write_text("not json", encoding="utf-8")
        self.assertEqual(agents.model_now(self.root, agent, "2026-12-12"), A)  # an unreadable file changes nothing

    def test_a_used_up_model_is_written_down_and_the_run_is_done_again_with_the_next_one(self):
        self.models(B, C)
        r = self.run_run("Vote.", acp_spec={"limit_models": [A], "turns": [[{"chunk": "UMWAYI-VERDICT n {}"}]]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"the model {A} is used up for today. The run is done again with {B}.", r.stdout)
        self.assertIn("UMWAYI-VERDICT n {}", r.stdout)
        self.assertEqual(list(self.used_up()["o"]), [A])
        self.assertEqual(len(self.prompts()), 2)               # one refused by the limit, one answered
        r = self.run_run("Vote.", acp_spec={"limit_models": [A], "turns": [[{"chunk": "second run"}]]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("is used up", r.stdout)                # the next run starts on the second model at once
        self.assert_agent_gone()

    def test_when_every_model_is_used_up_the_run_fails_once_for_each_and_says_so(self):
        self.models(B)
        r = self.run_run("Vote.", acp_spec={"limit_models": [A, B]})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("no further model is left for today", r.stdout + r.stderr)
        self.assertEqual(sorted(self.used_up()["o"]), [A, B])
        self.assertEqual(len(self.prompts()), 2)

    def test_an_agent_with_no_further_models_fails_as_before_and_names_the_limit(self):
        self.write_agent(model=A)
        r = self.run_run("Vote.", acp_spec={"limit_models": [A]})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("usage limit is reached", r.stdout + r.stderr)
        self.assertEqual(self.used_up(), {})
        self.assertEqual(len(self.prompts()), 1)

    def test_another_error_is_not_taken_for_a_used_up_model(self):
        self.models(B)
        r = self.run_run("Vote.", acp_spec={"auth_required": "prompt"})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.used_up(), {})


if __name__ == "__main__":
    unittest.main()
