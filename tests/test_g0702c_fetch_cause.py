"""G-0702c (E36-38): the line "main could not be updated now, so the remote main was fetched alone" names its cause."""
import tempfile
import types
import unittest
from unittest import mock

from tests import test_g0688a_leftovers as base
from umwayi import goalloop, goalrun as gr, goalsync


class FetchCause(base.RefreshOriginLoopTests):
    def test_the_line_names_the_lock_that_held_main(self):
        with tempfile.TemporaryDirectory() as d:
            _remote, root = self.clone(d)
            busy = types.SimpleNamespace(line="main was not updated: a goal run is going.", busy=True, moved=False, current=False)
            said = []
            with mock.patch.object(goalsync, "_switched_off", return_value=None):
                self.run_pass(gr.Outcome(0, "queued", "", "waiting"), root=root, taken=busy, st=goalloop._State(), said=said, parallel=None)
            lines = [s for s in said if goalsync.FETCH_LINE in s]
            self.assertEqual(len(lines), 1, said)
            self.assertTrue(lines[0].endswith("Cause: a goal run is going."), lines[0])  # old code: no cause


if __name__ == "__main__":
    unittest.main()
