"""G-0533 (guide point 5 of pull request 551): a gap row that is open hides a `needs owner` task from the owner list only when its reason
word is one the panel may answer (`gapfeed.feedable`). No owner only reason is hidden by it, whatever row is open. Planted root, no helper."""
from deploy import notify, rootstate
from tests import test_g0527_handled_gaps as g27
from umwayi import gapfeed, goal as gl, goalloop, goalpacket as gp, goalrun as gr, goalstate as gs, needsyou, taskqueue

DAY = "2026-12-23"
# words of the never-panel kinds the code or the plan names that are not causes of `goalpacket.CAUSES`
EXTRA = ("dirty", "security", "keys", "money", "public_posting", "destructive", "guard_files", "rules_yaml", "root_dirty",
         "merge_conflict", "other", "stale", "busy", "config", "pr_closed")


def reason_words():
    words = set(EXTRA) | set(gr.MERGE_CAUSES) | set(needsyou.TABLE) | set(needsyou.needs_owner_causes())
    words |= {r for c, (state, r) in gp.CAUSES.items() if state == "needs owner"}
    return sorted(words)


class OwnerOnlyNeverHidden(g27.Base):
    def open_row(self, goal, word):
        text = gapfeed.title(goal, "T-01", word)
        return taskqueue.find_open(self.root, "task", text) or taskqueue.add(self.root, "task", text, "x", self.when)

    def test_a_word_that_is_not_feedable_is_never_handled_with_a_matching_row_open(self):
        goal = self.g_approved()
        checked = 0
        for word in reason_words():
            try:
                self.open_row(goal, word)
            except ValueError:
                continue
            checked += 1
            if not gapfeed.feedable(word):
                self.assertIsNone(gl.handled_gap(self.root, goal, "T-01", word), word)
        self.assertGreater(checked, 30)

    def test_every_owner_only_cause_stays_in_the_owner_list_and_the_notice_with_every_row_open(self):
        goal = self.g_approved()
        owner_causes = [c for c in needsyou.needs_owner_causes() if needsyou.who(c) == needsyou.OWNER]
        self.assertGreaterEqual(len(owner_causes), 10)
        for cause in owner_causes:
            before = rootstate.read(self.root, DAY)
            reason = gp.CAUSES[cause][1]
            gs.change_state(self.root, goal, "T-01", "needs owner", reason, when=self.when, now=self.clock(),
                            facts=[("cause", {"word": cause})])
            self.assertEqual(gs.read_task(self.root, goal, "T-01")["reason"], reason)
            for word in {cause, reason, *EXTRA}:  # every row a gap could carry is open
                try:
                    self.open_row(goal, word)
                except ValueError:
                    pass
            self.assertEqual(len(goalloop.waiting_for_owner(self.qctx())), 1, (cause, reason))
            self.assertEqual(goalloop.handled_lines(self.qctx()), [], (cause, reason))
            after = rootstate.read(self.root, DAY)
            self.assertEqual(after.handled, (), (cause, reason))
            self.assertTrue([m for m in notify.events("P", DAY, before, after, 100) if "needs you" in m.text], (cause, reason))
            gs.change_state(self.root, goal, "T-01", "queued", "answered", when=self.when, now=self.clock())

    def test_the_handled_group_names_the_row_and_a_closed_or_discarded_row_returns_the_task(self):
        goal = self.park()
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        self.assertIn(gl.HANDLED % (row.id, 1, 6), goalloop.handled_lines(self.qctx())[0])
        self.assertEqual(goalloop.waiting_for_owner(self.qctx()), [])
        taskqueue.close(self.root, row.id, self.when, reason="done")
        self.assertEqual(len(goalloop.waiting_for_owner(self.qctx())), 1)
        self.assertEqual(goalloop.handled_lines(self.qctx()), [])
        again = self.open_row(goal, "fix_cap")  # a new open row hands it back to goal creation
        self.assertEqual(goalloop.waiting_for_owner(self.qctx()), [])
        taskqueue.close(self.root, again.id, self.when, reason="discarded after 6 rounds (reason unclear)")
        self.assertEqual(len(goalloop.waiting_for_owner(self.qctx())), 1)
