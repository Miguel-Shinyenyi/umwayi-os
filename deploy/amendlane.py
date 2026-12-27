"""G-0702b (E36-01): the panel's amendment lane. A call that no rule matches does not bench builders for good: it becomes a vote.

Flow position: goals build tasks in parallel (the builder step). In shadow mode nobody answers an Ask me first, so a builder that makes a
plain read only call (`ls`, `id`, `git status`, `pytest`, `tool search`, `readdir`) that no rule of its platform matches is out for hours and
the next builder fails the same way. This lane, at the panel steps after the loop:

1. counts the unmatched calls from the logbook (`umwayi.amend.unmatched_shapes`), and files one proposal for a new Yes rule for each read only
   shape that repeats on at least two runs (`amend.propose_new_rule`);
2. asks two judges of two platforms (`deploy.amendvote.start_vote`, the vote of every amendment);
3. after an accept, files ONE open question for rules.yaml (`amend.owner_question`) and writes the rule to the ROOT's rules.yaml, after a backup
   (`amend.apply_in_shadow`), only after the owner's Yes (G-0714b, Q-1626, owner 2026-12-27: the panel and the owner both allow an owner file write). The owner's own
   rules.yaml of the umwayi-os repository is never read or written here: only the file of the root the loop runs in.

Only in shadow mode (the panel stands in for the owner, 2026-12-25), and never while STOP-AMEND is in the root. The floors stay: a No rule beats
a Yes rule, the always owner stop lowers a Yes, and a shape that is not read only is never proposed. Fixed lines only, one per step.

    python3 -m deploy.amendlane ROOT --panel A B C [--date YYYY-MM-DD]
"""
from __future__ import annotations

import sys
from pathlib import Path

from deploy import amendvote
from umwayi import amend
from umwayi.errors import UmwayiError

LINE_PROPOSED = "Amendment {aid} proposed for rule {rule} ({harms} unmatched calls on {runs} runs of {platform} {call})."
LINE_VOTED = "Amendment {aid} for rule {rule}: the panel voted, result {status}."
LINE_VOTED_ACCEPTED = "Amendment {aid} for rule {rule}: the panel voted, result accepted. No veto notice goes out: rules.yaml is an owner file and the rule is written only after the owner's Yes."  # G-0716q (E42-32)
LINE_APPLIED = "Amendment {aid} applied in shadow mode: rule {rule} is in rules.yaml now (backup {backup} first)."
LINE_ASKED = "Amendment {aid} for rule {rule}: accepted by the panel; rules.yaml is an owner file, so open question {qid} waits for the owner's Yes. The rule is NOT written."  # G-0714b (Q-1626)
LINE_NEVER = "Amendment {aid} for rule {rule}: refused by the hard list, no vote and no apply ({why})."
LINE_BREAKER_OPEN = "Amendment lane: stopped for this slice, no judge gave a verdict in 2 rounds earlier."  # G-0716w
LINE_FAILED ="Amendment {aid} for rule {rule}: {step} did not finish ({why}). Nothing was changed."


def _call(row) -> str:
    return row["type"] + (f" ({row['word']})" if row["type"] in amend.rules.SHELL_TYPES else "")


def _rule_id(row) -> str:
    return amend.rule_id_for(row["platform"], row["type"], row["word"])  # G-0703a: the id only; a scoped rule (rm) needs the root only for its text


def propose_new(root, today, out) -> list:
    """Step 1: one proposal for each read only shape at the threshold that has no proposal and no rule yet. The ids filed."""
    filed = []
    for row in amend.unmatched_shapes(root, today):
        if not amend.shape_eligible(row["platform"], row["type"], row["word"]):
            continue
        if not amend.evidence_open({"harms": row["harms"], "tasks": row["tasks"]}):
            continue
        rid = _rule_id(row)
        if amend._rule_by_id(root, rid) is not None or amend.open_target(root, rid) is not None:
            continue
        try:
            record = amend.propose_new_rule(root, row["platform"], row["type"], row["word"], "shadow", today)
        except amend.AmendError as e:
            out(LINE_FAILED.format(aid="A-????", rule=rid, step="the proposal", why=str(e)))
            continue
        filed.append(record["id"])
        out(LINE_PROPOSED.format(aid=record["id"], rule=rid, harms=row["harms"], runs=row["tasks"], platform=row["platform"], call=_call(row)))
    return filed


LINE_TIME = "Amendment lane: its time share is used up with {n} proposal(s) left; the next pass takes them. Plans and answers vote first."  # G-0714d (E40-10)


def run(root, names, today=None, now=None, out=print, ask=None, seed=None, ensure=None, time_ok=None) -> list:
    """The three steps. `ask(root, name, prompt)` asks one judge (tests pass a fake). Returns the ids that moved. Never raises.
    `time_ok()` (G-0714d, E40-10: the lane took 1693 s of a 3520 s review lane while 3 plans and 18 asks waited) is asked before each vote; False
    ends the pass at once with one line, and the proposals left stay open for the next pass."""
    root = Path(root)
    moved: list = []
    try:
        from umwayi import gapfeed
        if amend.stopped(root) or not gapfeed.shadow_on_root(root) or len(list(names)) < 2:
            return moved
        if amendvote.breaker_open(root):  # G-0716w (E43-29): the circuit breaker stopped the lane earlier in this slice
            out(LINE_BREAKER_OPEN)
            return moved
        moved += propose_new(root, today, out)
        listed = list(amend.list_all(root))
        for pos, (aid, kind, target, status) in enumerate(listed):
            if kind != amend.NEW_RULE:
                continue
            if time_ok is not None and status == amend.OPEN and not time_ok():
                out(LINE_TIME.format(n=sum(1 for _a, k, _t, s in listed[pos:] if k == amend.NEW_RULE and s == amend.OPEN)))
                break
            if status in (amend.OPEN, amend.ACCEPTED):
                why = amend.refuse_never(root, aid, today)  # Q-1460: the hard list, before a vote and before an apply
                if why:
                    out(LINE_NEVER.format(aid=aid, rule=target, why=why[:120]))
                    continue
            if status == amend.OPEN:
                try:
                    record = amendvote.start_vote(root, aid, list(names)[0], list(names), run=ask, seed=seed, today=today, now=now, out=out)
                except (amend.AmendError, UmwayiError, OSError) as e:
                    out(LINE_FAILED.format(aid=aid, rule=target, step="the vote", why=str(e)))  # G-0706b (NEW-A-06): the full cause, not a cut text
                    if isinstance(e, amendvote.LaneStop):
                        break  # G-0716w (E43-29, Q-1738): the breaker stops the whole lane, not only this vote
                    continue
                out((LINE_VOTED_ACCEPTED if record["status"] == amend.ACCEPTED else LINE_VOTED).format(aid=aid, rule=target, status=record["status"]))
                status = record["status"]
                moved.append(aid)
            if status == amend.ACCEPTED:
                if amend.owner_approval(root, aid) is None:  # G-0714b (Q-1626): the panel AND the owner; no skipping
                    try:
                        if ensure is None:
                            from deploy import researchstep
                            ensure = researchstep.ensure
                        qrow, _added = amend.owner_question(root, aid, today, ensure=ensure, out=out)
                    except (amend.AmendError, UmwayiError, OSError) as e:
                        out(LINE_FAILED.format(aid=aid, rule=target, step="the open question", why=str(e)))
                        continue
                    out(LINE_ASKED.format(aid=aid, rule=target, qid=qrow.id))
                    continue
                try:
                    record = amend.apply_in_shadow(root, aid, today=today, now=now)
                except (amend.AmendError, UmwayiError, OSError) as e:
                    out(LINE_FAILED.format(aid=aid, rule=target, step="the apply", why=str(e)))
                    continue
                out(LINE_APPLIED.format(aid=aid, rule=target, backup=record.get("backup")))
                moved.append(aid)
    except Exception:  # noqa: BLE001  a fault here never stops the panel steps
        try:
            out("Amendment lane: stopped by an unexpected error. Nothing more was done in it.")
        except Exception:  # noqa: BLE001
            pass
    return moved


def main(argv=None, out=print) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        root = argv[0]
        names = []
        for tok in argv[argv.index("--panel") + 1:]:
            if tok.startswith("--"):
                break
            names.append(tok)
        today = argv[argv.index("--date") + 1] if "--date" in argv else None
        if not Path(root).is_dir() or not names:
            raise ValueError
    except (ValueError, IndexError):
        out("usage: python3 -m deploy.amendlane ROOT --panel A B C [--date YYYY-MM-DD]")
        return 64
    run(root, names, today=today, out=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
