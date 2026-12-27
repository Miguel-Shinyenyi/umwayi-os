"""G-0402 ask 2 (guide, PR 575 review; the test G-0401 ask 3 asked for): a pull request that touches only an owner file is never merged by the panel.

The real decision path is `shadow.judge` (the merge step of the panel judge) -> `panel.panel_result` -> `panel.never_delegated`; the merge step in
deploy/panelstep.py asks `never_delegated` again before it merges. The list of the guide: rules.yaml, agents.yaml, units.yaml, autonomy.yaml,
credits.yaml, jobs.yaml, guidance.yaml, queue.md, main-goal.md, .github, deploy/projects.json. Outside shadow mode every one is the owner's, with two
accepting judges and green checks. queue.md was the one that no list named: it merged. Fixed in umwayi/panel.py NEVER.

Shadow mode is different on purpose, by the owner's order of 2026-12-25/26 (G-0631, G-0699: in shadow mode the panel stands in for the owner and no
file class holds it back; a backup is saved first, and money, secrets and publishing stay human). The test pins that order and the actions that
still stop, so a change of it is a visible choice. The guide's wish that shadow mode never merges these files contradicts that order: see
docs/research-g0709a.md, Open questions."""
from __future__ import annotations

import unittest
from unittest import mock

from deploy import shadow
from umwayi import panel, panelbackup

from tests import test_panel as tp


class Judging(unittest.TestCase):
    """The fake judges of tests/test_panel.py, without its own tests."""
    setUp = tp.ShadowTests.setUp
    run_judge = tp.ShadowTests.run_judge
    judge = tp.ShadowTests.judge


OWNER_FILES = ["rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "credits.yaml", "jobs.yaml", "guidance.yaml", "queue.md",
               "main-goal.md", ".github/workflows/ci.yml", ".github/CODEOWNERS", "deploy/projects.json"]


class OutsideShadowMode(Judging):
    def test_never_delegated_names_every_owner_file(self):
        for path in OWNER_FILES:
            self.assertIsNotNone(panel.never_delegated([path]), path)

    def test_two_accepting_judges_and_green_checks_do_not_merge_a_pull_request_that_touches_only_one_owner_file(self):
        for number, path in enumerate(OWNER_FILES, start=100):
            self.facts["paths"] = [path]
            row = self.judge(number)
            self.assertEqual((row["panel"], path), ("owner", path))

    def test_one_owner_file_among_ordinary_files_is_enough(self):
        self.facts["paths"] = ["docs/a.md", "queue.md", "tests/test_x.py"]
        self.assertEqual(self.judge(150)["panel"], "owner")

    def test_an_ordinary_pull_request_still_merges_so_the_test_is_not_vacuous(self):
        self.facts["paths"] = ["docs/a.md"]
        self.assertEqual(self.judge(151)["panel"], "merge")

    def test_queue_md_has_its_own_word(self):
        self.assertEqual(panel.never_delegated(["queue.md"]), "owner_file")
        self.assertIsNone(panel.never_delegated(["docs/queue.md.txt"]))


class InShadowMode(Judging):
    """The owner's order, pinned: the file class does not hold the panel back, the named actions still do."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(panelbackup, "shadow_on", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_shadow_mode_does_not_hold_a_file_class_back_and_a_vote_decides(self):
        self.facts["paths"] = ["umwayi/panel.py"]  # G-0714b (Q-1626): a guard file; an owner file such as queue.md needs the owner's Yes row
        self.assertEqual(self.judge(160)["panel"], "merge")

    def test_an_owner_file_waits_for_the_owner_row_even_in_shadow_mode(self):
        self.facts["paths"] = ["queue.md"]
        self.assertEqual(self.judge(160)["panel"], "owner")

    def test_money_secret_and_publish_actions_still_go_to_the_owner_in_shadow_mode(self):
        for action in panel.NEVER_ACTIONS:
            self.assertEqual(panel.never_delegated(["queue.md"], [action], shadow=True), action)

    def test_an_unreadable_path_is_still_closed_in_shadow_mode(self):
        self.assertEqual(panel.never_delegated(["../queue.md"], shadow=True), "path_unclear")
        self.assertIs(shadow.panel, panel)


if __name__ == "__main__":
    unittest.main()
