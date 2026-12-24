"""G-0575: an agent whose builder or guide run just ended with an exit code is not drawn again for COOL_S seconds (no wall clock:
every time is injected). A swap stays a usage limit only, so the mark never reaches `out_today`."""
import unittest
from unittest import mock
from types import SimpleNamespace

from tests.test_g0524_guide_proven import plant
from tests.test_panel_approves import Case
from umwayi import goalrun as gr, roleseats


class Cooling(Case):
    def setUp(self):
        super().setUp()
        plant(self.root)

    def test_mark_and_expiry(self):
        t = 2_000_000
        self.assertTrue(roleseats.mark_cooling(self.root, "u-vibe", now=t))
        self.assertEqual(roleseats.cooling(self.root, t + roleseats.COOL_S - 1), {"u-vibe"})
        self.assertEqual(roleseats.cooling(self.root, t + roleseats.COOL_S + 1), set())
        self.assertFalse(roleseats.mark_cooling(self.root, "Bad Name", now=t))
        self.assertNotIn("u-vibe", roleseats.out_today(self.root, now=t))  # not a usage limit, not a bench

    def test_a_proven_guide_that_ended_with_an_exit_code_cools_off(self):
        t = 2_000_000
        line = roleseats.mark_guide_out(self.root, "claude-guide", roleseats.COOL_WORD, now=t)
        self.assertEqual(line, "Agent claude-guide is not drawn again for 10 minutes: its guide run just ended with an exit code.")
        self.assertEqual(roleseats.cooling(self.root, t + 1), {"claude-guide"})
        self.assertNotIn("claude-guide", roleseats.eligible(self.root, "guide", now=t + 1))
        self.assertNotIn("claude-guide", roleseats.pool(self.root, "guide", ["claude-guide", "u-vibe"], now=t + 1))
        self.assertIn("u-vibe", roleseats.pool(self.root, "guide", ["claude-guide", "u-vibe"], now=t + 1))
        self.assertEqual(roleseats.pool(self.root, "guide", ["claude-guide", "u-vibe"], now=t + roleseats.COOL_S + 1)[0], "claude-guide")

    def test_other_refusal_words_and_limits_do_not_cool_a_proven_guide(self):
        t = 2_000_000
        self.assertIsNone(roleseats.mark_guide_out(self.root, "claude-guide", "unclear", now=t))
        self.assertIsNone(roleseats.mark_guide_out(self.root, "claude-guide", "usagelimit", now=t))
        self.assertEqual(roleseats.cooling(self.root, t), set())

    def test_an_unproven_guide_keeps_the_four_hour_mark(self):
        t = 2_000_000
        self.assertIn("4 hours", roleseats.mark_guide_out(self.root, "u-vibe", roleseats.COOL_WORD, now=t))
        self.assertEqual(roleseats.cooling(self.root, t), set())

    def test_the_tester_draw_skips_a_marked_agent_too(self):
        t = 2_000_000
        roleseats.mark_cooling(self.root, "u-vibe", now=t)
        self.assertEqual(roleseats.pool(self.root, "tester", ["u-vibe", "u-codex"], now=t + 1), ("u-codex",))


class FixTry(unittest.TestCase):
    """`_FixRun._pick_rotated_builder` with the file reads replaced: the builder that just ended with an exit code does not take the next try,
    after ONE failed try (the old rule needed two with a refusal cause), and an old mark does not."""

    def pick(self, cooling):
        mk = lambda n, p: SimpleNamespace(name=n, platform=p, writes=True)  # noqa: E731
        agents = [mk("a-build", "claude-code"), mk("b-build", "kiro"), mk("c-build", "opencode")]
        stub = SimpleNamespace(root="/x", goal="G-0001", env=SimpleNamespace(now=lambda: 2_000_000), read_fix_events=lambda: [],
                               g={"builder": "a-build", "tester": "t", "guide": "g"})
        with mock.patch.object(gr.agents, "load", return_value=agents), \
                mock.patch.object(gr.agents, "canonical", side_effect=lambda _a, n: n), \
                mock.patch.object(gr, "_known_builder_names", return_value=["a-build", "b-build", "c-build"]), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "cooling", return_value=cooling):
            return gr._FixRun._pick_rotated_builder(stub)

    def test_a_cooling_builder_is_replaced(self):
        self.assertEqual(self.pick({"a-build"}), "b-build")

    def test_no_cooling_means_no_rotation(self):
        self.assertIsNone(self.pick(set()))
        self.assertIsNone(self.pick({"c-build"}))  # another agent cooling does not move this task's builder


class CoolBuilder(Case):
    """`_Run.cool_builder` for the cases of the Modal run e2e21: used up until TIME, not signed in, any other exit 2."""
    T = 1_800_000_000  # 2027-01-15 08:00:00 UTC

    def setUp(self):
        super().setUp()
        plant(self.root)

    def run_it(self, tail, klass, err=(), code=2):
        res = SimpleNamespace(code=code, reader=SimpleNamespace(tail=tail, err_tail=list(err)))  # G-0580: the error tail and a code, not the answer
        stub = SimpleNamespace(root=self.root, env=SimpleNamespace(now=lambda: self.T, when=lambda: "2027-01-15"), agent_of=lambda role: "u-vibe")
        gr._Run.cool_builder(stub, res, klass)

    def test_used_up_until_names_the_return_time(self):
        import calendar
        back = calendar.timegm((2027, 1, 15, 11, 25, 0))
        self.run_it(["Agent u-vibe: every model is used up until 2027-01-15 11:25 UTC. Nothing was started. (exit 2)"], "refused")
        self.assertEqual(roleseats.not_ready(self.root, back - 1), {"u-vibe": "usage_limit"})
        self.assertEqual(roleseats.not_ready(self.root, back + 1), {})
        self.assertIn("u-vibe", roleseats.out_today(self.root, now=back - 1))

    def test_not_signed_in_waits_for_the_login(self):
        self.run_it([], "no_login", err=["Error: Not signed in. Run `grok login`."])
        self.assertEqual(roleseats.not_ready(self.root, self.T + 3600), {"u-vibe": "sign_in"})
        self.assertEqual(roleseats.not_ready(self.root, self.T + roleseats.LOGIN_S + 1), {})

    def test_other_exit_two_only_cools(self):
        self.run_it(["boom"], "other")
        self.assertNotIn("u-vibe", roleseats.out_today(self.root, now=self.T + 1))
        self.assertEqual(roleseats.not_ready(self.root, self.T + 1), {"u-vibe": "exit_2"})
        self.assertEqual(roleseats.not_ready(self.root, self.T + roleseats.COOL_S + 1), {})

    def test_a_run_that_succeeds_ends_the_mark(self):
        self.run_it(["boom"], "other")
        stub = SimpleNamespace(root=self.root, agent_of=lambda role: "u-vibe")
        gr._Run.note_run_ok(stub, "builder")
        self.assertEqual(roleseats.not_ready(self.root, self.T + 1), {})


class Readiness(Case):
    T = 1_800_000_000

    def setUp(self):
        super().setUp()
        plant(self.root)

    def test_reasons_from_the_error_lines(self):
        w = lambda cli, lines, code=1: (roleseats.error_why(cli, lines, code) or (None,))[0]  # noqa: E731
        self.assertEqual(w("cursor", ["Weekly usage limit reached. It resets in 2 days."]), "usage_limit")
        self.assertEqual(w("grok", ["Error: Not signed in"]), "sign_in")
        self.assertEqual(w("muse", ["Error: requires a payment method"]), "payment_required")
        self.assertEqual(w("muse", ["subscription allowance unavailable"]), "usage_limit")
        self.assertEqual(w("claude-code", ["You've hit your limit"]), "usage_limit")
        self.assertIsNone(w("codex", ["boom"]))

    def test_until_shapes(self):
        t = self.T
        self.assertEqual(roleseats.until_of("limit reached, resets in 2 days", t), t + 2 * 86400)
        self.assertEqual(roleseats.until_of("resets in 3 hours", t), t + 3 * 3600)
        self.assertEqual(roleseats.until_of("every model is used up until 2027-01-15 11:25 UTC", t), 1_800_000_000 + 3 * 3600 + 25 * 60)
        self.assertIsNone(roleseats.until_of("try later", t))
        roleseats.mark_not_ready(self.root, "u-vibe", "usage_limit", "resets in 2 days", now=t)
        self.assertEqual(roleseats.not_ready(self.root, t + 2 * 86400 - 1), {"u-vibe": "usage_limit"})
        self.assertEqual(roleseats.not_ready(self.root, t + 2 * 86400 + 1), {})
        roleseats.mark_not_ready(self.root, "u-codex", "usage_limit", "no time here", now=t)
        self.assertEqual(roleseats.not_ready(self.root, t + roleseats.COOL_S + 1), {"u-vibe": "usage_limit"})

    def test_a_changed_login_file_clears_a_sign_in_mark(self):
        import os
        import pathlib
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            f = os.path.join(home, ".codex")
            os.makedirs(f)
            pathlib.Path(f, "auth.json").write_text("a")
            roleseats.mark_not_ready(self.root, "u-codex", "sign_in", "", now=self.T, cli="codex", home=home)
            self.assertEqual(roleseats.not_ready(self.root, self.T + 5, home=home), {"u-codex": "sign_in"})
            pathlib.Path(f, "auth.json").write_text("a longer file")  # signed in again: the size changes
            self.assertEqual(roleseats.not_ready(self.root, self.T + 5, home=home), {})

    def test_login_table_matches_the_deploy_table(self):
        from deploy import snapshot
        self.assertEqual({k: tuple(v) for k, v in roleseats.LOGIN_FILES.items()}, {k: tuple(v) for k, v in snapshot.LOGIN_FILES.items()})

    def test_success_clears_and_draw_skips_every_role(self):
        t = self.T
        roleseats.mark_not_ready(self.root, "claude-guide", "exit_2", now=t)
        for kind in ("builder", "tester", "guide"):
            self.assertNotIn("claude-guide", roleseats.eligible(self.root, kind, now=t + 1))
        self.assertTrue(roleseats.mark_ready(self.root, "claude-guide"))
        self.assertFalse(roleseats.mark_ready(self.root, "claude-guide"))
        self.assertEqual(roleseats.not_ready(self.root, t + 1), {})

    def test_the_draw_lines(self):
        t = self.T
        roleseats.mark_not_ready(self.root, "u-vibe", "sign_in", now=t, cli="vibe", home="/nonexistent")
        self.assertEqual(roleseats.skip_lines(self.root, ["u-vibe", "u-codex"], t + 1, home="/nonexistent"),
                         ["Draw: u-vibe skipped: not signed in (until you sign in again)"])
        self.assertIsNone(roleseats.none_line(self.root, "guide", ["u-vibe", "u-codex"], t + 1, home="/nonexistent"))
        roleseats.mark_not_ready(self.root, "u-codex", "usage_limit", "resets in 2 days", now=t)
        line = roleseats.none_line(self.root, "guide", ["u-vibe", "u-codex"], t + 1, home="/nonexistent")
        self.assertEqual(line, "Draw: every agent of the guide role is not ready (not signed in, usage limit reached), so nothing is started.")


if __name__ == "__main__":
    unittest.main()
