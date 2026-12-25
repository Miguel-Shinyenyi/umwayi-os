"""G-0660 (e2e30 read5 #2): the `Slice end: no PR because` line was printed by every loop process (three times in one second). One
process says it per run. Fakes only."""
from tests.test_g0612_owner_list_quiet import Quiet
from tests.test_g0655_log_once import OtherProcess
from umwayi import goal as gl, goalloop


class SliceEndOnce(Quiet):
    def setUp(self):
        super().setUp()
        # run_loop stamps the module wide _BEGUN (seconds left at the start) and an earlier test can leave it set: restore it, or the slice
        # end line reads a stale clock when this module runs after another (G-0660, seen in a 531 test batch, passes alone).
        begun = goalloop._BEGUN[:]
        goalloop._BEGUN[0], goalloop._BEGUN[1] = None, 0.0
        self.addCleanup(lambda: goalloop._BEGUN.__setitem__(slice(None), begun))

    def end(self, said):
        ctx = gl.make_ctx(self.root, out=said.append)
        st = goalloop._State(goalloop.shared_said(ctx.root))
        # the loop that said it is told from the other by pid and id(state): keep every state alive, or a freed one lets the next reuse its id
        # and the second "process" reads as the same loop (a test only: real loops are separate processes with their own pid)
        self.states = getattr(self, "states", []) + [st]
        st.begin()
        goalloop._slice_end(ctx, st)

    def test_two_loop_processes_say_the_slice_end_once(self):
        (self.root / ".umwayi" / "goals").mkdir(parents=True, exist_ok=True)
        self.park()
        a, b = [], []
        self.end(a)
        with OtherProcess():
            self.end(b)
        self.assertEqual(len([l for l in a if l.startswith("Slice end: no PR because")]), 1, a)
        self.assertEqual([l for l in b if l.startswith("Slice end")], [], b)
