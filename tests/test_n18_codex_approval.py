"""n18 (Q-1875, guide G-0421 note 8): every non interactive codex run says `approval_policy="never"`, so a judge that resumes a thread
is not stopped with exit 2 ("This thread is configured to ask a human for approval"). The sandbox word stays and no bypass word is added."""
import unittest

from umwayi import clisession, routeplatform

UUID = "0199a213-81c0-7800-8aa1-bbab2a035a53"
NEVER = ["-c", 'approval_policy="never"']


class CodexApprovalArgv(unittest.TestCase):
    def test_a_fresh_reader_run_pins_the_exact_argv(self):
        self.assertEqual(routeplatform.exec_argv("codex", "/x/codex", "P"),
                         ["/x/codex", "exec", *NEVER, "--skip-git-repo-check", "--json", "--color", "never", "-s", "read-only", "P"])

    def test_a_resumed_reader_run_pins_the_exact_argv(self):
        self.assertEqual(routeplatform.exec_argv("codex", "/x/codex", "P", UUID, True),
                         ["/x/codex", "exec", "resume", *NEVER, "--skip-git-repo-check", "--json", UUID, "P"])

    def test_a_builder_run_keeps_its_write_sandbox_and_gets_the_policy(self):
        argv = routeplatform.exec_argv("codex", "/x/codex", "P", write=True)
        self.assertEqual(argv[:4], ["/x/codex", "exec", *NEVER])
        self.assertEqual(argv[-3:], ["-s", "workspace-write", "P"])

    def test_a_named_model_stays_after_the_policy(self):
        argv = routeplatform.exec_argv("codex", "/x/codex", "P", model="gpt-x")
        self.assertEqual(argv[:4], ["/x/codex", "exec", *NEVER])
        self.assertIn("-m", argv)

    def test_the_session_turns_of_the_container_carry_the_policy(self):
        self.assertEqual(clisession.turn_argv("codex", "/x", "P", None, False), ["/x", "exec", *NEVER, "--skip-git-repo-check", "--json", "P"])
        self.assertEqual(clisession.turn_argv("codex", "/x", "P", "ID", True),
                         ["/x", "exec", "resume", *NEVER, "--skip-git-repo-check", "--json", "ID", "P"])

    def test_no_bypass_word_and_no_top_level_word_after_exec(self):
        for argv in (routeplatform.exec_argv("codex", "/x", "P"), routeplatform.exec_argv("codex", "/x", "P", UUID, True),
                     routeplatform.exec_argv("codex", "/x", "P", write=True)):
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", argv)
            self.assertNotIn("-a", argv)  # `codex exec -a never` is refused by codex 0.178.0 (`-a` is a top level word)


if __name__ == "__main__":
    unittest.main()
