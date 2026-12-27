"""G-0709p2 (guide G-0402 asks 3, 4 and 6). Ask 3: the 5 percent Bedrock credit stop still ends a run that loops calls, through the real stop file the
proxy reads, and the slice start line prints the credits left and the stop level in UU. Ask 4: two judges of one platform (shadow mode, no two platforms
free) are said once, counted in the slice end line, and need both yes. Ask 6: a login that really expired still marks the helper not signed in and asks
for the sign in, with the real texts of tests/fixtures/failcause_texts.json. Fakes only: no network, no AWS call."""
from __future__ import annotations

import json
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, driver, panelstep, shadow, signin_assist
from tests.test_g0560_bedrock_proxy import GPT_PATH, LOCAL, ProxyBase
from tests import test_g0566_proxy_caps as caps
from tests import test_g0705k_no_owner_votes as k
from tests.test_g0705k_quorum_fallback import BUILDER, GUIDE, SPARE, VIBE, Base
from umwayi import bedrockgate, panel, roleseats, taskqueue

NOW = 1798156800  # 2026-12-25 00:00 UTC
FIXTURE = Path(__file__).parent / "fixtures" / "failcause_texts.json"


def plant_credits(left_uu, total_uu=12000):
    root = tempfile.mkdtemp()
    Path(root, "credits.yaml").write_text(
        f"version: 1\ncredits:\n  bedrock:\n    total_uu: {total_uu}\n    left_uu: {left_uu}\n    read: 2026-12-23\n", encoding="utf-8")
    return root


class CreditStopLoopTests(ProxyBase):
    """The real Proxy, the real stop file, the real `stop_verdict` over a planted credits.yaml. A harness that loops calls is ended by the stop."""

    def test_a_loop_of_calls_is_ended_by_the_five_percent_stop_through_the_stop_file(self):
        root = plant_credits(left_uu=601)  # the stop is at 600 UU of 12000: one more UU of proxy spend ends it
        statuses = []
        for _ in range(12):
            statuses.append(self.call(f"/model/{GPT_PATH}/converse", body=json.dumps({"messages": [{"text": "x" * 4000}]}).encode())[0])
            container.watch_stop(str(self.stop), lambda: container.stop_verdict(root, str(self.usage), 0, lambda: NOW), caps.StopWatcherTests.Done(1))
        self.assertEqual(statuses[0], 200)
        self.assertEqual(statuses[-1], 403)
        self.assertIn(403, statuses)
        self.assertEqual(set(statuses[statuses.index(403):]), {403})  # once the stop is written, every later call is refused
        self.assertLess(len(self.up.seen), 12)  # a refused call never reached the upstream
        self.assertEqual(Path(self.stop).read_text(encoding="utf-8").split(" (left")[0], f"Bedrock: stop, {bedrockgate.STOP_PERCENT} percent of the credits is left")
        self.assertEqual(self.proxy.stop_file, self.stop)  # the file the watcher wrote is the file the proxy reads


class StartLineTests(unittest.TestCase):
    def test_the_slice_start_line_has_the_credits_left_and_the_stop_level_in_uu(self):
        root = plant_credits(left_uu=11000)
        line = container.credit_start_line(root, lambda: NOW)
        self.assertEqual(line, "Bedrock credits at slice start: 11000 UU left of 12000 UU; the stop is at 600 UU (5 percent), so 10400 UU may still be spent")

    def test_no_reading_says_so(self):
        self.assertIn("no usable reading", container.credit_start_line(tempfile.mkdtemp(), lambda: NOW))

    def test_harness_proxy_prints_it_once_at_slice_start(self):
        root, lines = plant_credits(left_uu=9000), []
        from tests.test_g0560_bedrock_proxy import LauncherTests
        from deploy import proxylaunch
        popen, _ = LauncherTests().popen_of("bedrockproxy listening 127.0.0.1:41999\n")
        d = tempfile.mkdtemp()

        def starter(folder, **kw):
            return proxylaunch.running(folder, popen=popen, make_token=lambda: LOCAL, timeout_s=2, getuid=lambda: 0, workdir=d, **kw)
        with container.harness_proxy("/logins/u", {"UMWAYI_CLI_BEDROCK_AIDER": "1"}, lines.append, "p1", starter=starter, root=root,
                                     verdict=lambda: None, now=lambda: NOW, every=0.01):
            pass
        starts = [x for x in lines if "credits at slice start" in x]
        self.assertEqual(starts, ["project p1: Bedrock credits at slice start: 9000 UU left of 12000 UU; the stop is at 600 UU (5 percent), so 8400 UU may still be spent"])


class SamePlatformTests(Base):
    NAMES = [BUILDER, GUIDE, SPARE]  # the builder, then two agents of one platform: no two platforms are free

    def test_two_judges_of_one_platform_are_said_flagged_and_counted(self):
        lines = []
        roles = shadow.judges_fallback(self.root, BUILDER, self.NAMES, "plan G-1", lines.append)
        self.assertEqual(roles.judges, (GUIDE, SPARE))
        self.assertTrue(roles.same_platform)
        self.assertEqual(lines, [shadow.LINE_SAME_PLATFORM % ("plan G-1", "claude-code")])
        d = driver.Driver.__new__(driver.Driver)
        d.same_platform_votes = 0
        d.note_vote(lines[0])
        self.assertTrue(driver.SAME_PLATFORM_LINE in lines[0])
        d.vote_asks = d.vote_count = 0
        d._loop_total = 0
        d.root = self.root
        d.p = mock.Mock(lanes=False, loops=1)
        end = d.slice_end_lines()
        self.assertIn("Same platform votes: 1 (both judges had to say yes).", end)

    def test_two_platforms_free_says_nothing_and_is_not_flagged(self):
        lines = []
        roles = shadow.judges_fallback(self.root, BUILDER, [BUILDER, GUIDE, "u-codex"], "plan G-1", lines.append)
        self.assertFalse(roles.same_platform)
        self.assertEqual(lines, [])

    def test_no_such_vote_adds_no_line_to_the_slice_end(self):
        d = driver.Driver.__new__(driver.Driver)
        d.same_platform_votes, d.vote_asks, d.vote_count, d._loop_total, d.root = 0, 0, 0, 0, self.root
        d.p = mock.Mock(lanes=False, loops=1)
        lines = d.slice_end_lines()
        self.assertFalse(any(x.startswith("Same platform votes") for x in lines))  # G-0713d: no line of its own prints when there were none
        said = [x for x in lines if "Same platform votes" in x]  # the one place the words appear is the Checked and zero proof line
        self.assertTrue(all(x.startswith("Proof lines not printed this slice:") and "Checked and zero" in x for x in said), said)

    def test_a_third_voice_never_turns_a_split_of_same_platform_judges_into_a_yes(self):
        yes = panel.Verdict("accept", ("ok",), "fine")
        no = panel.Verdict("reject", ("scope",), "no")
        roles = panel.Roles(BUILDER, (GUIDE, SPARE), reserve="u-reserve", same_platform=True)
        asked = []
        got = panelstep._tiebreak(roles, yes, no, "Q-1", lambda r: asked.append(r) or yes, lambda line: None)
        self.assertEqual(got, (roles, yes, no))
        self.assertEqual(asked, [])  # the reserve was not asked
        self.assertNotEqual(panel.decide(yes, no, 2)[0], panel.MERGE)
        self.assertEqual(panel.decide(yes, yes, 1)[0], panel.MERGE)

    def test_two_platforms_still_use_the_reserve_as_before(self):
        yes = panel.Verdict("accept", ("ok",), "fine")
        no = panel.Verdict("reject", ("scope",), "no")
        roles = panel.Roles(BUILDER, (GUIDE, VIBE), reserve="u-reserve")
        got = panelstep._tiebreak(roles, yes, no, "Q-1", lambda r: yes, lambda line: None)
        self.assertEqual((got[1].verdict, got[2].verdict), ("accept", "accept"))


class QueueSamePlatformTests(k.NoOwnerTests):
    def test_a_queue_vote_of_two_same_platform_judges_prints_one_line_and_both_yes_answers_it(self):
        row = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", "2026-12-26")
        self.assertEqual(self.run_rows([BUILDER, GUIDE, SPARE]), ["answered"], self.out)
        said = [x for x in self.out if x.startswith(driver.SAME_PLATFORM_LINE)]
        self.assertEqual(said, [shadow.LINE_SAME_PLATFORM % (f"queue {row.id}", "claude-code")])

    def test_a_split_of_two_same_platform_judges_is_a_wait_never_a_yes(self):
        row = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", "2026-12-26")
        self.judge = lambda root, agent, prompt: k.line(prompt.rsplit("Nonce: ", 1)[1].strip(), "accept" if agent == GUIDE else "reject")
        got = self.run_rows([BUILDER, GUIDE, SPARE])
        self.assertNotIn("answered", got, self.out)
        self.assertEqual([r.status for r in taskqueue.list_rows(self.root) if r.id == row.id], ["open"])


def agent(name, platform, provider=None):
    return types.SimpleNamespace(name=name, platform=platform, provider=provider)


class ExpiredLoginStillAsksForSignInTests(unittest.TestCase):
    """G-0402 ask 6: a bare non zero exit is no longer not signed in, but a run whose login really expired (sign in words in the text) still is.
    The texts are the real ones of tests/fixtures/failcause_texts.json, read through deploy/signin_assist.py and the container sign in lines."""

    @staticmethod
    def rows():
        return [r for r in json.loads(FIXTURE.read_text(encoding="utf-8"))
                if r["cause"] == "not_signed_in" and r["text"] and (r["cli"] in signin_assist.PROBE or r["cli"] in signin_assist.EXIT_STATUS)]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0709p2-")
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.root = str(Path(self.home) / "root")
        Path(self.root).mkdir()
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=self.home, enabled=True, owner=None)

    def test_the_fixture_has_real_expired_login_texts_for_several_helpers(self):
        self.assertGreaterEqual(len({r["cli"] for r in self.rows()}), 4)

    def test_the_probe_says_not_signed_in_for_each_real_text(self):
        for r in self.rows():
            def run(argv, **kw):
                return types.SimpleNamespace(returncode=r["code"], stdout=r["text"].encode(), stderr=b"")
            self.assertEqual(signin_assist.state_of(r["cli"], self.home, {}, run, which=lambda p: "/bin/" + p), signin_assist.NOT_SIGNED, r["cli"])

    def test_a_bare_non_zero_exit_with_no_login_word_is_not_not_signed_in(self):
        def run(argv, **kw):
            return types.SimpleNamespace(returncode=1, stdout=b"", stderr=b"")
        self.assertNotEqual(signin_assist.state_of("vibe", self.home, {}, run, which=lambda p: "/bin/" + p), signin_assist.NOT_SIGNED)

    def test_the_container_marks_the_helper_not_signed_in_and_asks_for_the_sign_in(self):
        for r in self.rows():
            cli = r["cli"]
            platform = {"claude": "claude-code"}.get(cli, cli)
            name = f"u-{cli}-a"
            home = tempfile.mkdtemp(dir=self.home)
            Path(home, "root").mkdir()
            project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=home, enabled=True, owner=None)

            def run(argv, **kw):
                return types.SimpleNamespace(returncode=r["code"], stdout=r["text"].encode(), stderr=b"")
            probe = container.signin_probe(project, {"UMWAYI_PROBE": "1"}, lambda p: "/bin/" + p, runner=run, direct=True)
            out = []
            marked = container.signin_marks(project, {}, out.append, load=lambda: [agent(name, platform)], probe=probe, environ={"UMWAYI_PROBE": "1"},
                                            now=1000, direct=True)
            self.assertEqual(marked, [cli], (cli, out))
            self.assertIn(container.SIGNIN_MARK_LINE % cli, out)
            self.assertIn(f"project toy: Sign-in check: {cli} not signed in", out)
            self.assertEqual(roleseats.not_ready(str(Path(home, "root")), now=1001, home=home), {name: "sign_in"})
            self.assertIn(f"Sign in needed for: {cli}.", container.SIGNIN_FIX_LINE % ", ".join(marked))


if __name__ == "__main__":
    unittest.main()
