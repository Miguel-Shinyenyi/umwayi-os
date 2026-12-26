"""Q-1441 (G-0703d, e2e36 line 1855: panel 378 s, phases named 115 s): the parts of the panel window that no phase named are timed and printed
(`seats`, `review wait`, `clip`, `amendments`), so `other` is what is really unnamed. Fake clock; the real `_timed` and `phases_line`."""
from tests import test_g0702f_driver_budget as base


class Phases(base.Case):
    def test_the_timed_extra_parts_are_named_before_other(self):
        d = self.make()
        d._phase_s = {"answers": 10, "pull requests": 19, "queue": 77, "late": 9}
        d._timed("review wait", lambda: setattr(d, "clock_ticks", 1))
        d._phase_s["review wait"] = 120
        d._phase_s["amendments"] = 40
        line = d.phases_line(378)
        self.assertIn("late 9 s, review wait 120 s, amendments 40 s, other 103 s (of 378 s)", line)  # old code: other 263 s

    def test_a_part_of_zero_seconds_is_not_printed(self):
        d = self.make()
        d._phase_s = {"answers": 1, "clip": 0}
        self.assertNotIn("clip", d.phases_line(10))

    def test_timed_adds_the_seconds_of_the_driver_clock(self):
        d = self.make()
        d._phase_s = {}
        ticks = iter([100, 107])
        d.mono = lambda: next(ticks)
        d._timed("seats", lambda: None)
        self.assertEqual(d._phase_s["seats"], 7)
