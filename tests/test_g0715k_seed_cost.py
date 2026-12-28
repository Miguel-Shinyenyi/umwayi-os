"""G-0715k: the e2e41 findings of the seed, the amendments, the cost lines and the Bedrock refusals. Real functions, scratch roots, no network, no helper.
E41-45 (Q-1668)  an applied amendment is checked against rules.yaml after the seed: kept, written again under the owner's Yes, or asked again;
E41-52 (Q-1671)  a 413 with the body over a limit that equals the cap is learned, and the fit line stands with the sizes;
E41-33 (Q-1676)  an upstream 400 is classified by cause and is a free restart once;
E41-48 (Q-1672)  `Top 3 cost` ranks measured first, labels each row, stands as its own line, and its reserve rows agree with `not settled`;
E41-51 (Q-1673)  the session store says passes, saved, skipped and seconds once at the slice end;
E41-17/18        a lane names only its own runs in its settle notes; a second container says the lease first."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import driver, seed, sessionstore
from tests.test_g0702b_unmatched_calls import ROOT_RULES
from umwayi import aiderbedrock, amend, budget, goalloop, goalrun, openq, research, taskqueue, units

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")
MODEL = "qwen.qwen3-next-80b-a3b"


class Scratch(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="g715k"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "rules.yaml").write_text(ROOT_RULES, encoding="utf-8")
        taskqueue.add(self.root, "task", "seed row", "x", TODAY)


class AmendmentAfterSeed(Scratch):
    """E41-45: the seed replaces rules.yaml; an applied amendment must not vanish with it."""

    def applied(self, with_yes=True):
        aid = amend.propose_new_rule(self.root, "opencode", "tool_search", "none", "shadow", TODAY)["id"]
        rec = amend._load(self.root, aid)
        rec.update({"status": amend.ACCEPTED, "evidence": {"harms": 3, "tasks": 2, "failed_or_capped": 0, "by_task": {}}})
        amend._save(self.root, rec)
        if with_yes:
            row, _ = amend.owner_question(self.root, aid, TODAY, ensure=self.ensure)
            taskqueue.answer(self.root, row.id, "Yes", TODAY, revisit_if="none")
            amend.apply_in_shadow(self.root, aid, today=TODAY)
        else:  # a record applied before the gate existed (A-0004 of e2e40): applied, no owner Yes on it
            amend.backup_rules(self.root, aid)
            amend._append_blocks(self.root, rec)
            rec.update({"status": amend.APPLIED, "applied_at": TODAY, "backup": f"rules-before-{aid}.yaml"})
            amend._save(self.root, rec)
        return aid

    def ensure(self, root, topic, today, out=print):
        research.append(root, topic, "https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/",
                        "If any of the controllers in either phase reject the request, the entire request is rejected immediately.", "t", today)

    def seed_over(self):
        """The real seed step: the staged copy of the owner's Mac replaces rules.yaml of the root."""
        home = Path(tempfile.mkdtemp(prefix="g715khome"))
        self.addCleanup(shutil.rmtree, home, True)
        (home / ".seed").mkdir()
        (home / ".seed" / "rules.yaml").write_text(ROOT_RULES, encoding="utf-8")
        said = []
        seed.place(home, self.root, said.append, "p", today=TODAY)
        return said

    def run_check(self):
        said = []
        got = amend.recheck_applied(self.root, TODAY, out=said.append, ensure=self.ensure)
        return got, said

    def test_a_rule_that_stays_in_the_file_is_kept_and_the_line_says_so(self):
        self.applied()
        got, said = self.run_check()
        self.assertEqual(got, {"kept": 1, "reproposed": 0})
        self.assertEqual(said[-1], "Amendments applied: 1 (kept after the seed), re-proposed 0.")

    def test_no_amendment_prints_the_line_with_the_reason(self):
        got, said = self.run_check()
        self.assertEqual(got["kept"], 0)
        self.assertEqual(said, ["Amendments applied: 0 (kept after the seed), re-proposed 0 (no amendment is applied)."])

    def test_the_seed_wipes_the_rule_and_it_is_never_written_again_by_umwayi(self):
        """Owner 2026-12-27: the Mac copy of rules.yaml is the only source; a rewrite every slice is waste."""
        self.applied(with_yes=True)
        self.seed_over()
        self.assertNotIn("auto-yes-opencode-search", (self.root / "rules.yaml").read_text(encoding="utf-8"), "the seed replaced the file: the rule is gone")
        before = (self.root / "rules.yaml").read_bytes()
        got, said = self.run_check()
        self.assertEqual(got, {"kept": 0, "reproposed": 1}, said)
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before, "not written again, even with a Yes on the record")
        self.assertEqual(said[-1], "Amendments applied: 0 (kept after the seed), re-proposed 1.")

    def test_a_record_with_no_owner_yes_is_asked_again_once_and_never_written(self):
        aid = self.applied(with_yes=False)
        self.seed_over()
        before = (self.root / "rules.yaml").read_bytes()
        got, said = self.run_check()
        self.assertEqual(got, {"kept": 0, "reproposed": 1}, said)
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before, "rules.yaml is an owner file: nothing is written without the Yes")
        self.assertEqual(openq.count(self.root), 1)
        self.assertTrue([x for x in said if "NOT in rules.yaml" in x and aid in x], said)
        self.assertEqual(said[-1], "Amendments applied: 0 (kept after the seed), re-proposed 1.")
        got, _ = self.run_check()  # the next slice asks the same question: one row, not two
        self.assertEqual(openq.count(self.root), 1)

    def test_the_driver_step_prints_the_line_every_slice(self):
        self.applied()
        said = []
        fake = NS(root=self.root, p=NS(id="p"), today=lambda: TODAY, out=said.append)
        driver.Driver.recheck_amendments(fake)
        self.assertEqual(said[-1], "Project p: Amendments applied: 1 (kept after the seed), re-proposed 0.")


class RunFake(Scratch):
    """A run object for `end_on_proxy_body`."""

    def fake_run(self, lines):
        said, events = [], []
        fake = NS(root=str(self.root), goal="G-1", task="T-01", said=said, events=events,
                  fix_started=True, try_done=False, origin=("failed", "builder"))  # Q-1876: a fix try of a failed task keeps its state, so the line says not counted
        fake.say = said.append
        fake.keep_why = lambda x: said.extend(x)
        fake.agent_of = lambda role: "u-bedrock-aider-qwen-next"
        fake.proxy_body_agents = lambda: []
        fake.swap_proxy_body_agent = lambda agent: True
        fake.record_event = lambda kind, data: events.append((kind, data))

        def finish(cause, **kw):
            said.append(("finish", cause))
            raise StopIteration(cause)
        fake.finish = finish
        res = NS(code=1, reader=NS(out=[], tail=lines, err_tail=[]))
        return fake, res


class BodyFit(RunFake):
    """E41-52: body 1039619 bytes against a limit of 1024000 bytes, the cap of qwen3-next is 1024000 as well."""

    def test_the_cap_is_learned_when_the_limit_equals_the_cap(self):
        self.assertEqual(aiderbedrock.cap_of(self.root, MODEL), 1024000)
        self.assertFalse(aiderbedrock.learn_cap(self.root, MODEL, 1024000), "the old call (no body): nothing to learn")
        self.assertTrue(aiderbedrock.learn_cap(self.root, MODEL, 1024000, 1039619))
        now = aiderbedrock.cap_of(self.root, MODEL)
        self.assertEqual(now, 1024000 - (1039619 - 1024000) - aiderbedrock.LEARN_MARGIN)
        self.assertLess(now, 1024000 - 15619)
        self.assertFalse(aiderbedrock.learn_cap(self.root, MODEL, 1024000, 1024000), "a body at the limit teaches nothing")

    def test_a_413_prints_the_fit_line_with_the_sizes_and_learns(self):
        line = "Bedrock proxy refused body: status 413, 1039619 bytes, limit 1024000 bytes, model " + MODEL
        fake, res = self.fake_run([line])
        with mock.patch.object(goalrun, "_note_result"), self.assertRaises(StopIteration):
            goalrun._Run.end_on_proxy_body(fake, "builder", res)
        fit = [x for x in fake.said if isinstance(x, str) and "Aider fit after the 413" in x]
        self.assertEqual(len(fit), 1, fake.said)
        self.assertIn("body 1039619 bytes, limit 1024000 bytes, over by 15619 bytes", fit[0])
        self.assertIn("1024000 bytes before, 1000189 bytes now", fit[0])  # 1024000 - 15619 - 8192
        self.assertLess(aiderbedrock.cap_of(self.root, MODEL), 1024000)


class Upstream400(RunFake):
    """E41-33: a Bedrock 400 on the 20B model read as `made no change at all` and halted the goal."""

    LINE = ("upstream error 400 ValidationException: Input is too long for requested model. The prompt has 130001 tokens and the context window is 128000 tokens. "
            "Reduce the length of the prompt.")

    def test_the_cause_word_is_input_too_long_and_a_plain_400_is_rejected(self):
        got = goalrun.proxy_400(NS(out=[], tail=["upstream status 400: not retried by the proxy", self.LINE], err_tail=[]))
        self.assertEqual(got[0], "input_too_long")
        self.assertIn("Reduce the length of the prompt", got[1])
        other = goalrun.proxy_400(NS(out=[], tail=["upstream error 400 ValidationException: malformed tool name"], err_tail=[]))
        self.assertEqual(other[0], "rejected")
        self.assertIsNone(goalrun.proxy_400(NS(out=[], tail=["Tokens: 806 sent, 572 received"], err_tail=[])))

    def test_the_proxy_keeps_300_characters_of_the_400_message_and_names_the_cause(self):
        from deploy import bedrockproxy as bp
        body = json.dumps({"__type": "ValidationException", "message": "Input is too long for requested model. " + "x" * 400}).encode()
        text = bp.error_line(400, body)
        self.assertLessEqual(len(text), bp.ERR_MAX + 20, "the one line cap stays")
        self.assertEqual(bp.cause_of_400_body(body), "input_too_long", "read from the whole message, before the cap cuts it")
        self.assertEqual(bp.cause_of_400_body(b"[1]"), "rejected")
        self.assertEqual(bp.cause_400("upstream error 400 ValidationException: bad tool"), "rejected")
        self.assertLessEqual(len(bp.error_line(500, body)), bp.ERR_MAX + 20)

    def test_a_400_ends_the_try_as_a_free_restart_with_a_smaller_cap(self):
        model = "openai.gpt-oss-20b-1:0"
        fake, res = self.fake_run([self.LINE])
        res.code = 0  # the builder exited 0 with no change: the e2e41 case
        with mock.patch.object(goalrun, "_note_result"), mock.patch.object(goalrun.agents, "find", return_value=NS(model=model)), \
                mock.patch.object(goalrun.agents, "load", return_value=[]), self.assertRaises(StopIteration) as stopped:
            goalrun._Run.end_on_proxy_body(fake, "builder", res)
        self.assertEqual(str(stopped.exception), goalrun.PROXY_BODY_CAUSE, "the same end as the 413: the try is not counted")
        self.assertEqual(fake.events[0][0], goalrun.goallog.PROXY_BODY_KIND)
        text = " ".join(x for x in fake.said if isinstance(x, str))
        self.assertIn("upstream 400, cause input_too_long", text)
        self.assertIn("NOT counted", text)
        self.assertEqual(aiderbedrock.cap_of(self.root, model), 512000 * 3 // 4)

    def test_a_run_with_no_400_line_is_untouched(self):
        fake, res = self.fake_run(["Tokens: 806 sent, 572 received"])
        with mock.patch.object(goalrun, "_note_result"):
            self.assertIsNone(goalrun._Run.end_on_proxy_body(fake, "builder", res))
        self.assertEqual(fake.said, [])


def _led(settled, held, before=()):
    led = budget.Ledger()
    for run in (*before, *settled, *held):
        led.reserves[run] = budget.Reserve(run, f"u-{run[:3]}", "opencode", 600 * units.MICROS_PER_UU, "2026-12-26")
    for run, (tag, uu) in settled.items():
        led.settles[run] = budget.Settle(run, f"u-{run[:3]}", "opencode", tag, uu * units.MICROS_PER_UU, (), (0, 0, 0, 0), 1, 0)
    return led


def _row(task, run, seconds, uu):
    return {"task": task, "run": run, "role": "builder", "seconds": seconds, "uu": uu, "cause": "fix try 1"}


class TopCost(unittest.TestCase):
    def test_measured_ranks_first_declared_second_and_each_row_says_which(self):
        a, b, c, d = ("a" * 16, "b" * 16, "c" * 16, "d" * 16)
        rows = [_row("G-1 T-01", a, 219, 100), _row("G-2 T-01", b, 430, 31), _row("G-3 T-01", c, 120, 100), _row("G-4 T-01", d, 50, 600)]
        led = _led({a: ("declared", 100), b: ("measured", 31), c: ("declared", 100)}, [d])
        line = budget.top_line(rows, led)
        self.assertLess(line.index("G-2 T-01"), line.index("G-1 T-01"), "the only measured run is first, though it cost the least")
        self.assertIn("31 UU measured, settled in 430 s", line)
        self.assertEqual(line.count("100 UU declared, settled in"), 2)
        self.assertTrue(line.startswith("Top 3 cost (settled, measured first, then declared): "))

    def test_the_reserve_rows_agree_with_the_not_settled_count_of_the_spend_line(self):
        a, b = "a" * 16, "b" * 16
        held = ["h1" * 8, "h2" * 8, "h3" * 8, "h4" * 8]
        led = _led({a: ("measured", 31)}, held, before=[b])
        line = budget.top_line([_row("G-2 T-01", a, 430, 31), _row("G-3 T-01", held[0], 10, 0)], led, before=frozenset({b}))
        self.assertIn("4 run(s), 2400 UU reserved", line)  # the ledger's own count: 4 not settled, not the 1 row of the loop log
        old = budget.top_line([_row("G-2 T-01", a, 430, 31), _row("G-3 T-01", held[0], 10, 0)], led)
        self.assertIn("1 run(s)", old, "without `before` the old rows rule stays")

    def test_the_top_cost_is_its_own_line_after_the_spend_line(self):
        said = []
        fake = NS(p=NS(id="p"), out=said.append, mono=lambda: 10, _slice_from_mono=0, _end_said=False, ask_clock_mark=lambda *a, **k: None)
        fake.spent_line = lambda minutes: "Slice spent: 1 runs."
        fake.top_cost_line = lambda: "Top 1 cost (settled, measured first, then declared): x."
        fake.run_table_lines = lambda: []
        fake.slice_end_lines = lambda: []
        fake.pool_end_line = lambda: "Pool: spun up 0, discarded 0, UU spent 0"  # G-0716n
        driver.Driver.say_end_lines(fake)
        self.assertEqual(said[:2], ["Project p: Slice spent: 1 runs.", "Project p: Top 1 cost (settled, measured first, then declared): x."])
        self.assertEqual(said[2], "Project p: Pool: spun up 0, discarded 0, UU spent 0")


class SessionTotals(unittest.TestCase):
    def test_one_line_says_passes_saved_skipped_and_seconds_at_the_slice_end(self):
        home, store = Path(tempfile.mkdtemp(prefix="g715kh")), Path(tempfile.mkdtemp(prefix="g715ks"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(shutil.rmtree, store, True)
        db = home / "root" / ".umwayi" / "sessions"
        db.mkdir(parents=True)
        (db / "u-a.json").write_text("{}", encoding="utf-8")
        (db / "u-b.json").write_text("{}", encoding="utf-8")
        seen, said, t = {}, [], [0.0]
        clock = lambda: t.__setitem__(0, t[0] + 1.0) or t[0]  # noqa: E731
        sessionstore.save_changed(store, home, seen, said.append, now=clock)
        sessionstore.save_changed(store, home, seen, said.append, now=clock)
        self.assertFalse([x for x in said if "pass(es)" in x], "said only at the slice end")
        (db / "u-a.json").write_text('{"n": 1}', encoding="utf-8")
        sessionstore.save_changed(store, home, seen, said.append, force=True, now=clock)
        self.assertFalse([x for x in said if "pass(es)" in x], "save_changed itself never says it: the pinned pass lines stay")
        sessionstore.say_totals(seen, said.append)
        totals = [x for x in said if "pass(es)" in x]
        self.assertEqual(len(totals), 1, said)
        # G-0716n: exact, worked out from the fixture and written as text (not from the constant): 3 passes (two plain, one forced); saved 2 + 0 + 1 = 3
        # (pass 1 saves u-a and u-b, pass 2 finds both unchanged, pass 3 saves only the changed u-a); skipped 0 + 2 + 1 = 3 (pass 2 skips both, pass 3 skips
        # u-b); the fake clock ticks 1.0 on each call and a pass reads it twice, so 1 s a pass and 3 s.
        self.assertEqual(totals[0], "Session store: 3 pass(es), 3 unit(s) saved, 3 skipped (unchanged by size, time or content hash, or held back), 3 s.")
        self.assertEqual(seen["q:tot"], [0, 0, 0, 0.0], "the count starts again after the line")


class LaneNotes(Scratch):
    def test_a_lane_names_only_its_own_runs_in_the_settle_notes(self):
        led = _led({"a" * 16: ("measured", 5), "b" * 16: ("measured", 7)}, [])
        with mock.patch.object(budget, "read_ledger", return_value=led), mock.patch.object(goalloop.saidmemo, "once", side_effect=lambda *a, **k: "x"):
            both = goalloop.settle_notes(self.root, frozenset(), environ={"UMWAYI_SLICE_ID": "s"})
            mine = goalloop.settle_notes(self.root, frozenset(), environ={"UMWAYI_SLICE_ID": "s"}, own=frozenset({"a" * 16}))
        self.assertEqual(len(both), 2)
        self.assertEqual(len(mine), 1)
        self.assertIn("run " + "a" * 16, mine[0])


class LeaseFirst(unittest.TestCase):
    def test_a_second_container_says_the_lease_before_any_boot_line(self):
        from deploy import container
        store = Path(tempfile.mkdtemp(prefix="g715kl"))
        self.addCleanup(shutil.rmtree, store, True)
        (store / "lease").write_text("9999999999\n", encoding="ascii")
        said = []
        project = NS(id="p", enabled=True, home=str(store))
        with mock.patch.object(container.snapshot, "LEASE", "lease"):
            res = container.run_slice(project, 600, store, run=mock.Mock(), out=said.append, now=lambda: 1000.0, environ={})
        self.assertEqual((res["exit"], res["why"]), (0, "lease_held"))
        self.assertEqual(len(said), 1, said)
        self.assertIn("another container holds the lease", said[0])


if __name__ == "__main__":
    unittest.main()
