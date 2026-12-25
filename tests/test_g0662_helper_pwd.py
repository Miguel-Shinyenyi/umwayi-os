"""G-0662 (e2e Modal, G-M0116 T-01): a helper started in a task worktree read the PWD of the process that started umwayi (the empty
agentwork folder). The child's PWD is the folder it starts in. Real child, fake helper that prints its folder and PWD. No network."""
import os
import subprocess
import sys
import tempfile
import unittest

from umwayi import agents

PRINT = "import os;print(os.path.basename(os.getcwd()), os.path.basename(os.environ['PWD']))"


class HelperPwd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.empty = os.path.join(os.path.realpath(self.tmp.name), "agentwork")
        self.tree = os.path.join(os.path.realpath(self.tmp.name), "task-tree")
        os.mkdir(self.empty)
        os.mkdir(self.tree)

    def run_helper(self, env):
        out = subprocess.run([sys.executable, "-c", PRINT], cwd=self.tree, env=env, capture_output=True, text=True, check=True)
        return out.stdout.split()

    def test_the_old_start_leaves_a_stale_pwd(self):
        self.assertEqual(self.run_helper({"PWD": self.empty}), ["task-tree", "agentwork"])

    def test_the_child_pwd_is_the_folder_it_starts_in(self):
        env = agents.with_cwd_pwd({"PWD": self.empty}, self.tree)
        self.assertEqual(self.run_helper(env), ["task-tree", "task-tree"])

    def test_a_missing_pwd_is_set_too(self):
        self.assertEqual(agents.with_cwd_pwd({}, self.tree), {})  # the allow lists decide the names: none is added

    def test_a_path_that_is_not_absolute_changes_nothing(self):
        self.assertEqual(agents.with_cwd_pwd({"PWD": "x"}, "tree"), {"PWD": "x"})
        self.assertEqual(agents.with_cwd_pwd({"PWD": "x"}, None), {"PWD": "x"})


if __name__ == "__main__":
    unittest.main()
