"""G-0672n (owner, 2026-12-25): the panel cap is ten so Antigravity and Cursor sit. The cap holds for ten names, an agent that is out
of usage is skipped and one that is ready is drawn, and a builder or author never judges. The real `shadow.judges_for` runs;
only the agents file reads are faked."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelimit, judgeslice, projects, shadow
from umwayi import panel

REPO = Path(__file__).resolve().parent.parent
PLATS = [("p-claude", "claude-code"), ("p-opencode", "opencode"), ("p-copilot", "copilot"), ("p-droid", "droid"),
         ("p-codex", "codex"), ("p-vibe", "vibe"), ("p-agy", "antigravity"), ("p-cursor", "cursor"), ("p-grok", "grok"),
         ("p-spare", "hermes")]
PLAT = dict(PLATS)
SEED = "cd" * 16


class Planted(unittest.TestCase):
    def plant(self, out=()):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        for obj, target, value in ((shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                                   (shadow, "writers_of", lambda root, names: set()),
                                   (shadow, "judge_pool", lambda environ=None: tuple(p for _, p in PLATS)),
                                   (judgelimit, "out_today", lambda root, *a, **k: set(out)),
                                   (judgeslice, "out_slice", lambda root, *a, **k: set())):
            p = mock.patch.object(obj, target, value)
            p.start()
            self.addCleanup(p.stop)

    def judged(self, builder, key):
        r = shadow.judges_for(builder, [n for n, _ in PLATS], SEED, key, root=self.root)
        return [*r.judges] + ([r.reserve] if r.reserve else [])


class CapTests(Planted):
    def test_the_cap_is_ten_and_ten_names_pass_but_eleven_do_not(self):
        self.plant()
        self.assertEqual(panel.MAX_PANEL, 10)
        names = [n for n, _ in PLATS]
        self.assertEqual(len(names), 10)
        self.assertIsNone(shadow.panel_problem(self.root, names))
        self.assertEqual(shadow.panel_problem(self.root, names + ["p-extra"]), "not_three_agents")

    def test_the_projects_file_takes_ten_and_refuses_eleven(self):
        raw = json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))
        for n, ok in ((10, True), (11, False)):
            data = json.loads(json.dumps(raw))
            row = [p for p in data["projects"] if p.get("id") == "self"][0]
            row["panel"] = [f"u-a{i}" for i in range(n)]
            for key in ("builders", "testers", "guides"):
                row.pop(key, None)
            row.pop("panel_merges", None)
            row.pop("panel_approves", None)
            if ok:
                found = projects.find(projects.parse(json.dumps(data)), "self")
                self.assertEqual(len(found.panel), 10)
            else:
                with self.assertRaises(projects.ProjectsError):
                    projects.parse(json.dumps(data))

    def test_project_self_seats_agy_cursor_and_grok_and_not_hermes(self):
        raw = json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))
        project = [p for p in raw["projects"] if p.get("id") == "self"][0]
        for n in ("u-agy", "u-cursor", "u-grok"):
            self.assertIn(n, project["panel"])
            self.assertIn(n, project["guides"])
            self.assertIn(n, project["testers"])
            self.assertIn(n + "-build", project["builders"])
        self.assertIn("u-hermes-build", project["builders"])
        self.assertNotIn("u-hermes", project["panel"])
        self.assertIn("u-guide", project["guides"])
        self.assertLessEqual(len(project["panel"]), panel.MAX_PANEL)


class DrawTests(Planted):
    def test_agy_and_cursor_are_drawn_when_ready(self):
        self.plant()
        seated = set()
        for i in range(40):
            seated.update(self.judged("p-claude", f"pr {i}"))
        self.assertIn("p-agy", seated)
        self.assertIn("p-cursor", seated)

    def test_agy_and_cursor_are_skipped_when_out_of_usage(self):
        self.plant(out=("p-agy", "p-cursor"))
        for i in range(40):
            seated = self.judged("p-claude", f"pr {i}")
            self.assertNotIn("p-agy", seated)
            self.assertNotIn("p-cursor", seated)

    def test_a_builder_or_author_never_judges_and_nor_does_its_helper(self):
        self.plant()
        for builder, plat in PLATS:
            for i in range(12):
                seated = self.judged(builder, f"plan {i}")
                self.assertNotIn(builder, seated)
                for n in seated:
                    self.assertNotEqual(PLAT[n], plat, (builder, n))


if __name__ == "__main__":
    unittest.main()
