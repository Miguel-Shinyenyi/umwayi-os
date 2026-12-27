"""G-0713a (owner order 2026-12-26: umwayi-os continues at the AGENT level when helpers run short; E39-09, E39-13 to E39-15, E39-17).

The roster of every judge draw is built from agents.yaml (`shadow.judge_roster`): the project's panel names first, then every other eligible
judge agent, with no ten name cap. The tester is kept off the builder's helper, the guide turn does not skip a helper with no history, a
builder redraw respects the timeout fit, and a judge that is asked again with a verdict in hand says why. Fakes only: scratch roots, three
helpers with four agents each, a projects.json panel of three names that is never written."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import amendvote, driver, panelstep, shadow
from tests.test_g0710s1_agent_rotation import Base as S1Base
from umwayi import agents, amend, panel, research, roleseats

SEED = "ab" * 8
PANEL3 = ["a1", "b1", "c1"]  # the names of the projects.json panel, one agent of each helper


def row(name, platform):
    return NS(name=name, platform=platform, provider=None, model=name, models=(), aliases=(), kinds=None, writes=False, timeout_minutes=120)


ROWS = [row(f"a{i}", "claude-code") for i in (1, 2, 3, 4)] + [row(f"b{i}", "opencode") for i in (1, 2, 3, 4)] \
    + [row(f"c{i}", "vibe") for i in (1, 2, 3, 4)]  # twelve agents: more than the ten name cap
PLAT = {r.name: r.platform for r in ROWS}


def verdict(nonce):
    return f"{panel.TAG} {nonce} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "fine"})


class Base(S1Base):
    gone = frozenset()

    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(agents, "load", return_value=ROWS),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                  mock.patch.object(roleseats, "draw_gone", lambda root, kind, now=None, loaded=None: set(self.gone))):
            p.start()
            self.addCleanup(p.stop)


class RosterTests(Base):
    def test_the_roster_is_the_panel_names_first_then_every_other_eligible_judge_with_no_cap(self):
        got = shadow.judge_roster(self.root, PANEL3)
        self.assertEqual(got[:3], PANEL3)
        self.assertEqual(sorted(got), sorted(PLAT))
        self.assertEqual(len(got), 12)
        self.assertIsNone(shadow.panel_problem(self.root, got), "twelve names are a panel for a draw")

    def test_a_typed_list_of_eleven_keeps_the_cap_of_ten(self):
        shadow._ROSTERS[:] = []  # no roster was built: a typed list (`--panel`, projects.json) is the only source of names
        typed = [r.name for r in ROWS[:11]]
        self.assertEqual(shadow.panel_problem(self.root, typed), "not_three_agents")
        self.assertIsNone(shadow.panel_problem(self.root, typed[:10]))

    def test_a_benched_agent_is_not_added(self):
        type(self).gone = frozenset({"a2", "b2"})
        self.addCleanup(lambda: setattr(type(self), "gone", frozenset()))
        got = shadow.judge_roster(self.root, PANEL3)
        self.assertNotIn("a2", got)
        self.assertNotIn("b2", got)
        self.assertEqual(got[:3], PANEL3)

    def test_an_unreadable_agents_file_leaves_the_panel_as_written(self):
        with mock.patch.object(agents, "load", side_effect=OSError("no file")):
            self.assertEqual(shadow.judge_roster(self.root, PANEL3), PANEL3)

    def test_a_judge_draw_seats_an_agent_that_is_not_in_the_panel_list_when_the_panel_names_are_out(self):
        type(self).gone = frozenset(PANEL3)
        self.addCleanup(lambda: setattr(type(self), "gone", frozenset()))
        with self.assertRaises((panel.PanelError, panel.PanelWait)):  # the old roster: no judge is left
            shadow.judges_for("c1", PANEL3, SEED, "plan", root=self.root)
        roles = shadow.judges_for("c1", shadow.judge_roster(self.root, PANEL3), SEED, "plan", root=self.root)
        self.assertFalse(set(roles.judges) & set(PANEL3), roles)
        self.assertEqual(len({PLAT[n] for n in roles.judges}), 2, "two helpers first")

    def test_the_driver_gives_every_judge_draw_the_roster_and_the_projects_file_is_not_written(self):
        projects = Path(self.root) / "projects.json"
        projects.write_text(json.dumps([{"id": "self", "panel": PANEL3}]), encoding="utf-8")
        before = projects.read_bytes()
        fake = NS(root=self.root, p=NS(panel=tuple(PANEL3)))
        got = driver.Driver.judge_names(fake)
        self.assertEqual(got[:3], PANEL3)
        self.assertEqual(len(got), 12)
        self.assertEqual(fake.p.panel, tuple(PANEL3))
        self.assertEqual(projects.read_bytes(), before)
        text = Path(driver.__file__).read_text(encoding="utf-8")
        self.assertNotIn("list(self.p.panel)", text, "every call site uses the one function")


class AmendTests(Base):
    def test_an_amendment_vote_decides_with_three_agents_of_one_helper_when_no_other_helper_is_free(self):
        type(self).gone = frozenset(n for n, p in PLAT.items() if p != "claude-code")  # helpers B and C are out
        self.addCleanup(lambda: setattr(type(self), "gone", frozenset()))
        voted, asked = [], []

        def record_vote(root, aid, judges, texts, nonce, today=None, now=None, send=None, same_platform_ok=False):
            voted.append((judges, texts, same_platform_ok))
            return {"id": aid, "status": amend.ACCEPTED}

        def ask(root, name, prompt):
            asked.append(name)
            return verdict(prompt.rsplit("Nonce: ", 1)[1].strip())
        with mock.patch.object(amend, "stopped", lambda root: False), \
                mock.patch.object(amend, "show", lambda root, aid: {"id": aid, "status": amend.OPEN}), \
                mock.patch.object(amend, "_judge_prompt", lambda record, nonce: "Judge.\nNonce: " + nonce), \
                mock.patch.object(amend, "record_vote", record_vote), mock.patch.object(amendvote, "_send", return_value=True):
            got = amendvote.start_vote(self.root, "A-0003", "c1", shadow.judge_roster(self.root, PANEL3), run=ask, today="2026-12-26")
        self.assertEqual(got["status"], amend.ACCEPTED)
        self.assertEqual(len(asked), 2)
        self.assertEqual({PLAT[n] for n in asked}, {"claude-code"})
        self.assertEqual(len(set(asked)), 2)
        self.assertNotIn("c1", asked)
        self.assertTrue(voted[0][2])  # both judges of the one helper must still accept


class TesterTests(unittest.TestCase):
    def test_the_testers_of_the_builders_helper_go_last(self):
        helper = {"o1": "opencode", "o2": "opencode", "x": "codex", "y": "vibe"}.get
        self.assertEqual(panelstep.builder_helper_last(["o2", "x", "o1", "y"], "o1", helper), ["x", "y", "o2", "o1"])

    def test_in_the_short_case_the_order_is_as_it_was(self):
        helper = {"o1": "opencode", "o2": "opencode", "o3": "opencode"}.get
        self.assertEqual(panelstep.builder_helper_last(["o3", "o2"], "o1", helper), ["o3", "o2"])


class RedrawTests(unittest.TestCase):
    def test_the_builder_redraw_skips_an_agent_whose_timeout_is_under_the_task_need(self):
        from umwayi import goalrun as gr
        root = Path(tempfile.mkdtemp())
        rows = [NS(name="u-out", platform="opencode", writes=True, timeout_minutes=120, aliases=()),
                NS(name="u-short", platform="codex", writes=True, timeout_minutes=60, aliases=()),
                NS(name="u-long", platform="vibe", writes=True, timeout_minutes=120, aliases=())]
        said = []
        stub = NS(root=root, goal="G-M0143", task="T-01", say=said.append, env=NS(now=lambda: 1000), canon=lambda n: n,
                  g={"builder": "u-out", "tester": "u-t", "guide": "u-g"}, agent_of=lambda r: "u-out", packet=NS(size=60))  # 60 min needs 90
        with mock.patch.object(gr.agents, "load", return_value=rows), mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "not_ready", return_value={"u-out": "sign_in"}), \
                mock.patch.object(roleseats, "eligible", return_value=["u-out", "u-short", "u-long"]), \
                mock.patch("umwayi.datarule.reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "lru", side_effect=lambda r, k, names, helper_of: list(names)):
            got = gr._Run.redraw_benched(stub, "builder", "u-out")
        self.assertEqual(got, "u-long", said)


class GuideTests(unittest.TestCase):
    def test_a_candidate_with_no_past_goal_of_its_helper_plans_with_the_helper_default(self):
        from tests.test_loop_guide_turn import GuideTurnTests as G
        from umwayi import goal as gl, goalloop
        case = G("test_the_name_after_the_last_guide_plans_next")
        case.setUp()
        try:
            last = case.g["guide"]
            with mock.patch.object(gl, "OWN_MODEL", ()):  # oc-guide is then a helper whose model umwayi chooses, with no goal of its helper yet
                self.assertEqual(goalloop._guide_turn(case.ctx, case.g, {goalloop.GUIDES_ENV: f"{last},oc-guide"}), ("oc-guide", "", ""))
        finally:
            case.tearDown()
            case.doCleanups()  # the setUp patch of `roleseats.pool` is stopped here, or it stays on for every test after this one

    def test_the_repeat_line_is_for_the_same_agent_not_a_sibling_of_one_helper(self):
        from umwayi import goalloop, rolerotation
        root = Path(tempfile.mkdtemp())
        loaded = [NS(name="g-one", platform="claude-code"), NS(name="g-two", platform="claude-code")]
        said = []
        ctx = NS(root=root, say=said.append)
        with mock.patch.object(agents, "load", return_value=loaded):
            rolerotation.save(root, "guide", "g-one", "claude-code")
            goalloop._note_guide(ctx, "g-two")
            self.assertEqual([s for s in said if "guide" in s and "only candidate" in s], [], "a sibling agent is no repeat")
            rolerotation.save(root, "guide", "g-two", "claude-code")
            goalloop._note_guide(ctx, "g-two")
            self.assertTrue(any("g-two" in s for s in said), said)


class ReaskTests(unittest.TestCase):
    def test_an_accept_with_no_sources_is_asked_again_only_with_a_line_that_says_why(self):
        from deploy import researchstep
        root = Path(tempfile.mkdtemp())
        today = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        topic = "queue scheduling for coding agents"
        research.append(root, topic, "https://example.org/queues", "A merge queue tests each change.", "test", today)
        asked, said = [], []

        def run(r, agent, prompt):
            asked.append(agent)
            n = prompt.rsplit("Nonce: ", 1)[1].strip()
            return ("Sources: R-0001\n" if "Your last answer was refused" in prompt else "") + verdict(n)
        with mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "1"}), mock.patch("deploy.researchstep.ensure", return_value=True):
            first, second, _r = panelstep._vote_text(str(root), "the plan of goal G-1", "Is it good?", NS(judges=("a", "b")), run, data=topic, out=said.append)
        self.assertEqual((first.verdict, second.verdict), ("accept", "accept"))
        self.assertEqual(sorted(asked), ["a", "a", "b", "b"])
        reasks = [s for s in said if "is asked once more" in s]
        self.assertEqual(len(reasks), 2, said)
        self.assertTrue(all("Sources" in s for s in reasks))


if __name__ == "__main__":
    unittest.main()
