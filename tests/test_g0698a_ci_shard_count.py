"""G-0698a: the shard file and the matrix agree on the shard count, and every test file is in exactly one shard."""
import json
import unittest
from pathlib import Path

from tools import ci_map, ci_plan, ci_shards

REPO = Path(__file__).resolve().parent.parent
ASSIGN = json.loads((REPO / "tools" / "ci_shards.json").read_text(encoding="utf-8"))


class ShardCountTests(unittest.TestCase):
    def test_every_test_file_is_in_exactly_one_shard(self):
        found = ci_shards.find_test_files(REPO)
        self.assertEqual(sorted(found), sorted(ASSIGN["files"]))
        for name, entry in ASSIGN["files"].items():
            self.assertIn(entry["shard"], range(1, ASSIGN["shards"] + 1), name)
        self.assertEqual(ci_shards.assignment_problems(ASSIGN, REPO), [])

    def test_no_shard_is_empty(self):
        used = {v["shard"] for v in ASSIGN["files"].values()}
        self.assertEqual(used, set(range(1, ASSIGN["shards"] + 1)))

    def test_the_matrix_of_equals_the_shard_count_in_the_json(self):
        data = ci_map.load_map()
        plan = ci_plan.build_plan(["tools/ci_shards.json"], "pull_request", data, ASSIGN)
        matrix = plan["matrix"]["include"]
        self.assertTrue(matrix)
        self.assertEqual({m["of"] for m in matrix}, {ASSIGN["shards"]})
        self.assertEqual({m["shard"] for m in matrix}, set(range(1, ASSIGN["shards"] + 1)))


if __name__ == "__main__":
    unittest.main()
