"""deploy/projects.py (G-0256 T-02): the projects file, its loader and the public repo check."""
import copy
import json
import unittest

from deploy import projects as pj

GOOD = {"id": "toy", "kind": "hackathon", "repo": "https://github.com/someone/toy", "branch_prefix": "umwayi/",
        "volume": "umwayi-project-toy", "queue_file": "queue.md", "daily_cap_uu": 100, "schedule": "0 */6 * * *",
        "enabled": False, "licence": "MIT"}
SELF = dict(GOOD, id="self", kind="self", repo="https://github.com/someone/tool", volume="umwayi-project-self")
SELF.pop("licence")


def text(*items):
    return json.dumps({"version": 1, "projects": list(items)})


class FileTests(unittest.TestCase):
    def test_the_real_file_is_well_formed_and_only_the_owners_enabled_projects_run(self):
        found = pj.load()
        self.assertEqual([p.kind for p in found].count("self"), 1)
        self.assertEqual(
            [p.id for p in found if p.enabled], [],
            "GUARD: no project is enabled in deploy/projects.json since the owner stopped the scheduled runs on 2026-12-23, until the "
            "faults of the Modal runs are fixed. Enabling one (only self may be) starts unattended slices on Modal, so it is a "
            "deliberate edit by the owner, together with this test.")
        self.assertEqual(pj.main(["check"], out=lambda s: None), 0)

    def test_the_example_file_shows_a_toy_and_two_hackathon_projects_and_enables_none(self):
        found = pj.load(pj.FILE.with_name("projects.example.json"))
        self.assertEqual([p.id for p in found], ["self", "toy", "open-agentic-web", "twilio"])
        self.assertEqual([p.kind for p in found[1:]], ["hackathon"] * 3)
        self.assertFalse(any(p.enabled for p in found))
        self.assertTrue(all(p.licence in pj.OPEN_LICENCES for p in found[1:]))
        self.assertTrue(all("/OWNER/" in p.repo for p in found))  # a place holder: the owner names the real repos
        self.assertEqual(len({p.schedule for p in found}), 4)  # no two start in the same minute

    def test_a_deadline_is_a_date_and_a_project_is_past_it_the_day_after(self):
        p = pj.find(pj.parse(text(SELF, dict(GOOD, deadline="2026-12-20"))), "toy")
        self.assertEqual([p.past_deadline(d) for d in ("2026-12-19", "2026-12-20", "2026-12-21")], [False, False, True])
        self.assertFalse(pj.find(pj.parse(text(SELF, GOOD)), "toy").past_deadline("2099-01-01"))
        for bad in ("soon", "2026-13-01", "20261220", 20261220, None, "2026-12-32"):
            with self.assertRaises(pj.ProjectsError, msg=bad):
                pj.parse(text(SELF, dict(GOOD, deadline=bad)))

    def test_a_panel_is_two_to_six_different_agent_names_or_none(self):
        self.assertEqual(pj.find(pj.parse(text(SELF, GOOD)), "toy").panel, ())
        self.assertEqual(pj.find(pj.parse(text(SELF, dict(GOOD, panel=["a", "b", "c"]))), "toy").panel, ("a", "b", "c"))
        self.assertEqual(pj.find(pj.parse(text(SELF, dict(GOOD, panel=["a", "b"]))), "toy").panel, ("a", "b"))
        for bad in (["a"], ["a", "a", "b"], ["a", "b", "c d"], "abc", ["a", "b", 3], None):
            with self.assertRaises(pj.ProjectsError, msg=bad):
                pj.parse(text(SELF, dict(GOOD, panel=bad)))

    def test_panel_merges_is_off_by_default_and_needs_a_panel(self):
        self.assertFalse(pj.find(pj.parse(text(SELF, dict(GOOD, panel=["a", "b", "c"]))), "toy").panel_merges)
        self.assertTrue(pj.find(pj.parse(text(SELF, dict(GOOD, panel=["a", "b", "c"], panel_merges=True))), "toy").panel_merges)
        for bad in (dict(GOOD, panel_merges=True), dict(GOOD, panel=["a", "b", "c"], panel_merges="yes")):
            with self.assertRaises(pj.ProjectsError):
                pj.parse(text(SELF, bad))
        self.assertTrue(pj.find(pj.parse(text(SELF, dict(GOOD, panel=["a", "b", "c"], panel_approves=True))), "toy").panel_approves)
        with self.assertRaises(pj.ProjectsError):
            pj.parse(text(SELF, dict(GOOD, panel_approves=True)))
        self.assertTrue(pj.find(pj.load(), "self").panel_merges)  # the owner, 2026-12-27: the self project lets the panel merge (rules gate and veto window still apply)
        self.assertFalse(any(p.panel_merges for p in pj.load() if p.id != "self"))  # no other project does
        mine = pj.find(pj.load(), "self")  # the owner, 2026-12-20 (G-0369): the self project seats a panel that approves plans
        self.assertTrue(mine.panel_approves and len(mine.panel) >= 2)
        five = pj.find(pj.parse(text(SELF, dict(GOOD, panel=["a", "b", "c", "d", "e"]))), "toy")  # more than one agent of a helper
        self.assertEqual(len(five.panel), 5)
        self.assertTrue(pj.find(pj.parse(text(SELF, dict(GOOD, panel=["a", "b"], panel_merges=True))), "toy").panel_merges)
        for bad in (["a"], [f"a{i}" for i in range(11)], ["a", "b", "c", "a"]):
            with self.assertRaises(pj.ProjectsError, msg=bad):
                pj.parse(text(SELF, dict(GOOD, panel=bad)))
        # the owner's number of matching shadow rows before the panel acts: 0 to 20, 20 when not given, only with a panel
        with_panel = dict(GOOD, panel=["a", "b", "c"])
        self.assertEqual(pj.find(pj.parse(text(SELF, with_panel)), "toy").panel_after, 20)
        self.assertEqual(pj.find(pj.parse(text(SELF, dict(with_panel, panel_after=0))), "toy").panel_after, 0)
        for bad in (-1, 21, True, "0", 1.5):
            with self.assertRaises(pj.ProjectsError, msg=bad):
                pj.parse(text(SELF, dict(with_panel, panel_after=bad)))
        with self.assertRaises(pj.ProjectsError):
            pj.parse(text(SELF, dict(GOOD, panel_after=0)))
        self.assertTrue(all(0 <= p.panel_after <= 20 for p in pj.load()))  # G-0369: self sets 3, the owner's number
        self.assertEqual(pj.find(pj.load(), "self").panel_after, 3)

    def test_builders_are_one_to_twelve_different_agent_names_of_a_project_with_a_panel(self):
        # the owner, 2026-12-12: the builders take turns when the panel approves a plan
        with_panel = dict(GOOD, panel=["a", "b", "c"])
        self.assertEqual(pj.find(pj.parse(text(SELF, with_panel)), "toy").builders, ())
        self.assertEqual(pj.find(pj.parse(text(SELF, dict(with_panel, builders=[]))), "toy").builders, ())
        self.assertEqual(pj.find(pj.parse(text(SELF, dict(with_panel, builders=["x", "y"]))), "toy").builders, ("x", "y"))
        for bad in (["x", "x"], ["x y"], "x", [1], list("abcdefghijklmnopqrstuvwxyz") + ["aa"], True):  # G-0424, G-0559: 26 at most
            with self.assertRaises(pj.ProjectsError, msg=bad):
                pj.parse(text(SELF, dict(with_panel, builders=bad)))
        with self.assertRaises(pj.ProjectsError):
            pj.parse(text(SELF, dict(GOOD, builders=["x"])))  # no panel: nobody approves, so nobody takes turns
        self.assertTrue(all(len(set(p.builders)) == len(p.builders) <= 26 for p in pj.load()))  # G-0369: self names its builders
        self.assertTrue(pj.find(pj.load(), "self").builders)

    def test_testers_and_guides_are_lists_of_the_same_kind(self):
        # the owner, 2026-12-12: all three helpers hold every role, so the tester and the guide take turns too
        with_panel = dict(GOOD, panel=["a", "b", "c"])
        for key in ("testers", "guides"):
            self.assertEqual(getattr(pj.find(pj.parse(text(SELF, with_panel)), "toy"), key), ())
            self.assertEqual(getattr(pj.find(pj.parse(text(SELF, dict(with_panel, **{key: ["x", "y"]}))), "toy"), key), ("x", "y"))
            for bad in ("x", ["x", "x"], [1], ["a b"], list("abcdefghijklmnopqrstuvwxyz") + ["aa"]):
                with self.assertRaises(pj.ProjectsError):
                    pj.parse(text(SELF, dict(with_panel, **{key: bad})))
            with self.assertRaises(pj.ProjectsError):
                pj.parse(text(SELF, dict(GOOD, **{key: ["x"]})))

    def test_loops_is_one_by_default_and_at_most_four(self):
        self.assertEqual(pj.find(pj.parse(text(SELF, GOOD)), "toy").loops, 1)
        self.assertEqual(pj.find(pj.parse(text(SELF, dict(GOOD, loops=3))), "toy").loops, 3)
        for bad in (0, 5, "2", True, 1.5, None):
            with self.assertRaises(pj.ProjectsError, msg=bad):
                pj.parse(text(SELF, dict(GOOD, loops=bad)))

    def test_lanes_is_off_by_default_and_is_true_or_false(self):
        self.assertIs(pj.find(pj.parse(text(SELF, GOOD)), "toy").lanes, False)
        self.assertIs(pj.find(pj.parse(text(SELF, dict(GOOD, lanes=True))), "toy").lanes, True)
        for bad in (1, "true", None, ["plan"]):
            with self.assertRaises(pj.ProjectsError, msg=bad):
                pj.parse(text(SELF, dict(GOOD, lanes=bad)))

    def test_a_project_is_a_user_with_its_own_home_and_its_root_inside_it(self):
        p = pj.find(pj.parse(text(SELF, GOOD)), "toy")
        self.assertEqual((p.user, p.home, p.root), ("umwayi-toy", "/home/umwayi-toy", "/home/umwayi-toy/root"))
        self.assertLessEqual(len(pj.USER_PREFIX) + 24, 32)  # a Linux user name is at most 32 characters
        self.assertEqual(p.owner_and_name, ("someone", "toy"))

    def test_each_bad_field_is_refused_and_named_without_its_value(self):
        bad = {"id": ["Toy", "x", "a" * 30, "../x", 7], "kind": ["other", None],
               "repo": ["http://github.com/a/b", "https://token@github.com/a/b", "https://github.com/a/b/c",
                        "https://gitlab.com/a/b", "git@github.com:a/b"],
               "branch_prefix": ["umwayi", "/x/", "A/"], "volume": ["x", "Has_Upper"],
               "queue_file": ["../queue.md", "/abs/queue.md", "queue.txt"],
               "daily_cap_uu": [0, -1, True, "5", 100_001, 1.5], "schedule": ["often", "* * * *", "61 x * * *"],
               "enabled": ["yes", 1, None], "licence": ["Proprietary", None, ""]}
        for field, values in bad.items():
            for v in values:
                with self.assertRaises(pj.ProjectsError, msg=(field, v)) as c:
                    pj.parse(text(SELF, dict(GOOD, **{field: v})))
                if isinstance(v, str) and len(v) > 3:
                    self.assertNotIn(v, str(c.exception))

    def test_unknown_and_missing_keys_and_wrong_shapes_are_refused(self):
        for item in (dict(GOOD, token="x"), {k: v for k, v in GOOD.items() if k != "volume"}, "toy", None):
            with self.assertRaises(pj.ProjectsError):
                pj.parse(text(SELF, item))
        for whole in ("", "[]", "{}", json.dumps({"version": 2, "projects": [SELF]}), text(), "x" * (pj.MAX_BYTES + 1),
                      json.dumps({"version": 1, "projects": [SELF], "more": 1})):
            with self.assertRaises(pj.ProjectsError):
                pj.parse(whole)

    def test_ids_volumes_and_repos_are_not_shared_and_there_is_one_self_project(self):
        for other in (dict(GOOD, id="self"), dict(GOOD, volume=SELF["volume"]), dict(GOOD, repo=SELF["repo"].upper().replace("HTTPS://GITHUB.COM", "https://github.com"))):
            with self.assertRaises(pj.ProjectsError):
                pj.parse(text(SELF, other))
        with self.assertRaises(pj.ProjectsError):
            pj.parse(text(GOOD))  # no self project
        with self.assertRaises(pj.ProjectsError):
            pj.parse(text(SELF, dict(SELF, id="self2", volume="umwayi-project-b", repo="https://github.com/a/b")))

    def test_a_file_that_cannot_be_read_is_exit_2_and_usage_is_64(self):
        said = []
        self.assertEqual(pj.main(["check", "/nonexistent/projects.json"], out=said.append), 2)
        self.assertEqual(pj.main(["nope"], out=said.append), 64)
        self.assertEqual(pj.main([], out=said.append), 64)
        self.assertNotIn("/nonexistent", said[0])


class PublicTests(unittest.TestCase):
    def setUp(self):
        self.toy = pj.find(pj.parse(text(SELF, GOOD)), "toy")
        self.body = {"private": False, "visibility": "public", "archived": False, "license": {"spdx_id": "MIT"}}
        self.asked = []

    def fetch(self, status=200, body=None):
        def f(url):
            self.asked.append(url)
            return status, copy.deepcopy(self.body if body is None else body)
        return f

    def test_a_public_repo_with_the_named_licence_has_no_problem(self):
        self.assertEqual(pj.public_problems(self.toy, self.fetch()), [])
        self.assertEqual(self.asked, ["https://api.github.com/repos/someone/toy"])

    def test_each_reason_is_a_problem(self):
        cases = [(404, None), (200, []), (200, dict(self.body, private=True)), (200, dict(self.body, visibility="internal")),
                 (200, dict(self.body, archived=True)), (200, dict(self.body, license=None)),
                 (200, dict(self.body, license={"spdx_id": "NOASSERTION"})), (200, dict(self.body, license={"spdx_id": "Apache-2.0"})),
                 (200, {k: v for k, v in self.body.items() if k != "private"})]
        for status, body in cases:
            self.assertTrue(pj.public_problems(self.toy, self.fetch(status, body)), (status, body))

    def test_a_fetch_that_fails_is_a_problem_and_never_an_error(self):
        def boom(url):
            raise OSError("no network")
        self.assertEqual(len(pj.public_problems(self.toy, boom)), 1)

    def test_the_self_project_needs_no_licence_line_but_must_be_public(self):
        me = pj.find(pj.parse(text(SELF, GOOD)), "self")
        self.assertEqual(pj.public_problems(me, self.fetch(body=dict(self.body, license=None))), [])
        self.assertTrue(pj.public_problems(me, self.fetch(body=dict(self.body, private=True))))


if __name__ == "__main__":
    unittest.main()
