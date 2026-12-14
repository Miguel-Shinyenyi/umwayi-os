"""One pull request at a time, umwayi's and the outside builder's together (the owner, 2026-12-14).

Until now a pull request from outside did not hold umwayi's publish slot (the owner, 2026-12-11), and umwayi kept two of
its own open. On 2026-12-14 that gave four open at once: each merge moved main under the others, each needed main
merged in and its CI run again, and known limit numbers clashed. Now `goal publish` opens nothing while a pull request
from outside is open. The outside builder keeps the same rule on its side: it opens one only when none is open.

A real `goal publish` on a real root; `origin` is a local bare repo taken to be on GitHub and `gh` is a double, as in
tests/test_goalpublish_says_pr.py.
"""
import json
import unittest

from tests.test_goalpublish_says_pr import SaysPr
from tests.test_goalpush import BRANCH


def listed(*pairs):
    return 0, json.dumps([{"number": n, "headRefName": h} for n, h in pairs]).encode()


class PublishTests(SaysPr):
    def setUp(self):
        super().setUp()
        self.open_now = listed()

    def _gh(self, argv):
        self.gh_calls.append(argv)
        if argv[1:3] == ["pr", "create"]:
            return self.create
        if "--head" in argv:
            return self.lookup
        return self.open_now

    def publish_now(self):
        self.in_review()
        self.gh_calls.clear()
        return self.publish()

    def kinds(self):
        return [a[1:3] for a in self.gh_calls]

    def test_an_open_pull_request_from_outside_makes_the_publish_wait(self):
        self.open_now = listed((9, "fix/outside"))
        code, out, err = self.publish_now()
        self.assertNotEqual(code, 0)
        self.assertIn("pull request #9 from outside is open", err)
        self.assertIn("one pull request is open at a time", err)
        self.assertIn("Nothing was pushed", err)
        self.assertEqual(self.kinds(), [["pr", "list"]], "one question to GitHub, and no pull request was opened")

    def test_with_nothing_open_the_publish_goes_on_to_open_one(self):
        code, out, err = self.publish_now()
        self.assertEqual(self.kinds()[:2], [["pr", "list"], ["pr", "create"]], out + err)
        self.assertNotIn("from outside", out + err)

    def test_a_list_that_cannot_be_read_pushes_nothing(self):
        self.open_now = (1, b"")
        code, out, err = self.publish_now()
        self.assertNotEqual(code, 0)
        self.assertIn("could not be read", err)
        self.assertEqual(self.kinds(), [["pr", "list"]])

    def test_umwayis_own_other_pull_request_is_named_before_an_outside_one(self):
        self.open_now = listed((9, "fix/outside"), (7, "umwayi/g-9999-t-01"))
        code, out, err = self.publish_now()
        self.assertNotEqual(code, 0)
        self.assertIn("pull request #7 is open", err)
        self.assertNotIn("from outside", err)
        self.assertNotEqual(BRANCH, "umwayi/g-9999-t-01")


if __name__ == "__main__":
    unittest.main()
