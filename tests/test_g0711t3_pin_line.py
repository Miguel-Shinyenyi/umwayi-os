"""G-0711c T3 (E38-37, e2e38 lines 629 to 650): four unrelated goals printed the same first pin. The line now names the task file that matched."""
import tempfile
import types
import unittest
from pathlib import Path

from umwayi import goalrun


class PinLine(unittest.TestCase):
    def test_the_line_names_the_matched_task_file(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "tests").mkdir()
            (Path(d) / "tests" / "test_widget.py").write_text("from umwayi import widget\n\ndef test_a():\n    widget.run()\n", encoding="utf-8")
            fake = types.SimpleNamespace(root=d, packet=types.SimpleNamespace(files=["umwayi/widget.py"]), goal="G-0001", task="T-01",
                                         say=said.append, research_topic=lambda: "t", env=types.SimpleNamespace(when=lambda: "2026-12-26"))
            goalrun._Run.task_pins(fake)
        self.assertEqual(len(said), 1, said)
        self.assertIn("first tests/test_widget.py:1 (imports, matched the task file umwayi/widget.py).", said[0])


if __name__ == "__main__":
    unittest.main()
