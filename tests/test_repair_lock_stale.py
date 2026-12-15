"""G-0214-T-02: a stale repair lock file left behind by a dead repair is cleared and the next repair proceeds.

The set up is that of tests/test_repair_lock_scope.py (real git, a fake GitHub, one conflicting pull request).
A crashed repair is played by a helper process that holds the repair lock and is then killed, leaving the
lock file behind as a stale remainder. The next repair must still go through.
"""

import subprocess
import sys
import time
import unittest
from pathlib import Path

from tests.goal import test_goal_repair_lock as rl
from umwayi import goalrun as gr

HOLDER_SRC = (
    "import sys, time\n"
    "from umwayi import goalrun as gr\n"
    "with gr.repair_lock(sys.argv[1]):\n"
    "    time.sleep(30)\n"
)


class StaleRepairLockTests(rl.RepairCase):
    def test_a_stale_repair_lock_is_cleared_and_the_repair_proceeds(self):
        """A stale repair lock left by a crashed repair is cleared so the next repair proceeds."""
        lock_path = Path(self.root) / gr.REPAIR_LOCK_REL
        proc = subprocess.Popen([sys.executable, "-c", HOLDER_SRC, str(self.root)])
        try:
            held = False
            for _ in range(100):
                if self.repair_lock_held():
                    held = True
                    break
                time.sleep(0.1)
            self.assertTrue(held, "the expired lock holder never held the repair lock")
            proc.kill()
            proc.wait(timeout=30)
            # The killed holder leaves an expired stale lock file behind on disk.
            self.assertTrue(lock_path.exists(), "the stale repair lock file should remain on disk")
            # The stale lock is cleared: the repair lock can be taken again.
            with gr.repair_lock(self.root):
                pass
            self.step()
            self.assert_merged_and_pushed()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)


if __name__ == "__main__":
    unittest.main()
