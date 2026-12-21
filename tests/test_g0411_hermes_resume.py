"""G-0411 (owner run 9, round 6, 2026-12-21): Hermes printed its `not connected to any AI provider` block (words `/login`, `API key`,
`add a key`) for a resume, the flow called it a sign in fault and never created the session again. A failed resume is now ALWAYS
followed by one create turn, unless the text says a usage or credit limit was hit, or the CLI timed out. The create turn then
decides, so a real sign in fault still shows in its own reason.

Hermes resume argv, read from the vendor source at commit bfc3c81c (hermes_cli/_parser.py, read 2026-12-21): the `chat` subparser
declares `--resume` / `-r SESSION_ID`, the boolean `--oneshot` and `-q`, so `chat --oneshot --resume ID -q PROMPT` is a valid
form and stays as built. Runs on temporary folders with a fake runner."""
from __future__ import annotations

import os
import unittest

from tests.test_g0370_session_probe import Done
from tests.test_g0372_cli_session_flags import UUID, CliProbeTests, Fake
from umwayi import clisession

NOT_CONNECTED = ("Hermes is not connected to any AI provider yet. Run `hermes model` to pick one,\n"
                 "type `/login` in chat, or add a key with `hermes auth add <provider>`.\n"
                 "(Advanced: put an API key such as OPENROUTER_API_KEY in the .env file.)\n\nGoodbye!\n")


def setUpModule():
    """G-0427: kimi and amp are off by default (the free rule); the inherited probe tests still switch them on."""
    from unittest import mock as _mock
    patch = _mock.patch("deploy.container.cli_on", return_value=True)
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class WordTests(unittest.TestCase):
    def test_the_hermes_resume_argv_and_the_create_argv(self):
        self.assertEqual(clisession.turn_argv("hermes", "/h", "P", "local-" + "a" * 64, True),
                         ["/h", "chat", "--oneshot", "--resume", "local-" + "a" * 64, "-q", "P"])
        self.assertEqual(clisession.turn_argv("hermes", "/h", "P", None, False), ["/h", "chat", "--oneshot", "-q", "P"])

    def test_the_not_connected_block_is_a_sign_in_word_but_does_not_end_the_flow(self):
        self.assertEqual(clisession.fail_word(NOT_CONNECTED), "not_signed_in")
        self.assertFalse(clisession.resume_gives_up("not_signed_in", NOT_CONNECTED))

    def test_a_limit_word_ends_the_flow(self):
        self.assertTrue(clisession.resume_gives_up("not_signed_in", "Error: usage limit reached, sign in again later"))
        self.assertTrue(clisession.resume_gives_up("not_signed_in", "You are out of credits, please log in to add credits"))
        self.assertTrue(clisession.resume_gives_up("timed_out", ""))
        self.assertTrue(clisession.resume_gives_up("failed", ""))
        self.assertFalse(clisession.resume_gives_up("no_answer", ""))


class ResumeFlow(Fake):
    """Vibe fails a resume with the given text; a create answers."""

    def __init__(self, text, create_text=None):
        super().__init__()
        self.text, self.create_text = text, create_text

    def __call__(self, argv, **kw):
        words = list(argv)
        if self.cli_of(words) == "vibe" and "--resume" in words:
            self.calls.append(words)
            return Done(1, self.text.encode())
        if self.cli_of(words) == "vibe" and self.create_text is not None and "--resume" not in words:
            self.calls.append(words)
            return Done(1, self.create_text.encode())
        return super().__call__(argv, **kw)


class FlowTests(CliProbeTests):
    def prime(self):
        self.run_step(Fake())
        self.next_day()

    def test_a_resume_with_the_not_connected_block_is_created_again(self):
        self.prime()
        fake = ResumeFlow(NOT_CONNECTED)
        counts = self.run_step(fake)
        self.assertIn("Session probe: vibe resume failed, created again (works)", self.text())
        self.assertEqual(counts["failed"], 0)
        self.assertIn(UUID, " ".join(fake.of("vibe")[0]))  # the old id was tried first

    def test_a_resume_that_names_a_limit_does_not_create(self):
        self.prime()
        fake = ResumeFlow("Error: usage limit reached. Please log in to upgrade.")
        counts = self.run_step(fake)
        text = self.text()
        self.assertNotIn("Session probe: vibe resume failed, created again", text)
        self.assertIn("Session probe: vibe did not work (not_signed_in)", text)
        self.assertEqual(len(fake.of("vibe")), 1)
        self.assertGreaterEqual(counts["failed"], 1)

    def test_a_create_that_also_fails_prints_its_own_reason(self):
        self.prime()
        fake = ResumeFlow(NOT_CONNECTED, create_text="Error: authentication failed, please log in")
        self.run_step(fake)
        text = self.text()
        self.assertIn("Session probe: vibe did not work (not_signed_in)", text)
        self.assertNotIn("Session probe: vibe resume failed, created again", text)
        self.assertEqual(len(fake.of("vibe")), 2)  # the resume that failed, then the create that failed


if __name__ == "__main__":
    unittest.main()
