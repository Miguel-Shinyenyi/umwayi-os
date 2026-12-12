"""`umwayi queue first` (the owner, 2026-12-12): the owner says which task row matters most, and `goal next` plans from
it before the older rows. queue.md is not changed; the order is a small file of the root."""
import io
import tempfile
import unittest
from pathlib import Path

from umwayi import taskqueue
from umwayi.cli import main
from umwayi.errors import UmwayiError

WHEN = "2026-12-12"


class FirstTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-queue-first-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ids = [taskqueue.add(self.root, "task", f"task {n}", "", WHEN).id for n in range(1, 5)]
        self.decision = taskqueue.add(self.root, "decision", "a decision", "", WHEN).id

    def order(self):
        return [r.id for r in taskqueue.open_tasks(self.root)]

    def test_the_queue_is_oldest_first_until_a_row_is_put_first(self):
        self.assertEqual(self.order(), self.ids)
        self.assertEqual(taskqueue.oldest_open_task(self.root).id, self.ids[0])
        before = (self.root / "queue.md").read_text(encoding="utf-8")
        taskqueue.put_first(self.root, self.ids[2], WHEN)
        self.assertEqual(self.order(), [self.ids[2], self.ids[0], self.ids[1], self.ids[3]])
        self.assertEqual(taskqueue.oldest_open_task(self.root).id, self.ids[2])
        self.assertEqual((self.root / "queue.md").read_text(encoding="utf-8"), before)  # queue.md itself is not changed

    def test_the_newest_choice_comes_first_and_undo_puts_a_row_back(self):
        taskqueue.put_first(self.root, self.ids[2], WHEN)
        taskqueue.put_first(self.root, self.ids[3], WHEN)
        self.assertEqual(self.order(), [self.ids[3], self.ids[2], self.ids[0], self.ids[1]])
        taskqueue.put_first(self.root, self.ids[2], WHEN)  # put first again: it moves to the front, once
        self.assertEqual(self.order(), [self.ids[2], self.ids[3], self.ids[0], self.ids[1]])
        taskqueue.put_first(self.root, self.ids[2], WHEN, undo=True)
        self.assertEqual(self.order(), [self.ids[3], self.ids[0], self.ids[1], self.ids[2]])

    def test_a_closed_row_falls_out_and_only_an_open_task_row_can_be_put_first(self):
        taskqueue.put_first(self.root, self.ids[1], WHEN)
        taskqueue.close(self.root, self.ids[1], WHEN)
        self.assertEqual(self.order(), [self.ids[0], self.ids[2], self.ids[3]])
        for bad in (self.ids[1], self.decision, "Q-9999"):
            with self.assertRaises(UmwayiError, msg=bad):
                taskqueue.put_first(self.root, bad, WHEN)

    def test_a_broken_order_file_means_oldest_first(self):
        path = self.root / taskqueue.FIRST_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        for bad in ("not json", '{"a": 1}', '["x", 7, "Q-00"]'):
            path.write_text(bad, encoding="utf-8")
            self.assertEqual(self.order(), self.ids, bad)

    def test_the_command_and_its_logbook_entry(self):
        out = io.StringIO()
        code = main(["--root", str(self.root), "queue", "first", self.ids[3], "--date", WHEN], out=out)
        self.assertEqual(code, 0)
        self.assertIn(f"{self.ids[3]} is first in the queue", out.getvalue())
        self.assertEqual(self.order()[0], self.ids[3])
        book = next(p for p in self.root.iterdir() if p.name.lower() == "logbook.md").read_text(encoding="utf-8")
        self.assertIn(f"{self.ids[3]} was put first in the queue", book)
        self.assertEqual(main(["--root", str(self.root), "queue", "first", self.ids[3], "--undo", "--date", WHEN], out=io.StringIO()), 0)
        self.assertEqual(self.order(), self.ids)


if __name__ == "__main__":
    unittest.main()
