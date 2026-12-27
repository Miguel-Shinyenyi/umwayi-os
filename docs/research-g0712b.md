# Research: open questions for the owner files (G-0712b)

## Purpose

The owner ordered (2026-12-26): where a fix needs an owner file to change, the panel validates the need by research, writes a detailed
recommendation, and the user agrees or disagrees. Meanwhile everything runs with the files as they are. This file records what was copied.

## Current state

- Source, fetched 2026-12-26: https://peps.python.org/pep-0001/ (PEP 1). Findings quoted: "The final authority for PEP approval is the Steering
  Council." and "The PEP author is responsible for building consensus within the community and documenting dissenting opinions." and
  "When a PEP is Accepted, Rejected or Withdrawn, the PEP should be updated accordingly."
- Emulated: the proposal is a written record with a rationale, options and a recommendation, the author does not decide it, a maintainer does,
  and a rejection stays on record so the same proposal is not argued again. Here the author is the panel, the final authority is the owner, and
  the record is a queue row (kind `decision`) plus `.umwayi/open-questions/KEY.md`; a No that stands (`taskqueue.kept_no`) is the record.
- Not emulated: a numbered public process, a draft status machine, an editor role. The queue already has ids and statuses.
- Where it sits in the flow: gaps and stuck tasks found by the gap feed or goal creation, before a plan. The step made automatic: filing and
  deduping the question. Not automatic by design: the decision and the edit of the owner file.
- Code: `umwayi/openq.py` (new), `umwayi/queuedecide.py` (`NEVER` gets `owner-file-change`, not soft in shadow mode), `deploy/driver.py`
  (owner flow lines, `Open questions: N` at the slice end). Check: `tests/test_g0712b_open_questions.py`.

## Decisions log

- Row kind: the existing `decision` kind and the existing `queue answer`, no new command. A cause word was not added to `rootstate`.
- Dedupe: the title holds a hash of file plus exact old and new text, so `taskqueue.add_once` and `kept_no` dedupe by file plus change.
- Agree writes nothing; the owner applies it. `umwayi/panel.py` and `umwayi/amend.py` are refused as targets.
- G-0712c: the trigger is `deploy/openqlane.py` (open gap rows with the cause `tool_blocked_by_rule`, `rules_said_ask`, `config`, `rule_blocks_tool`). Emulated: the amendment lane (a lane after the loop, one try per item, a fixed parsed answer as `panel.parse_verdict`) and the research step. The guide names the file and the exact change in one parsed line; no free prose is read. Cap of 2 new questions a slice is a count, not a limit on work. A row is tried once.

## Open questions

- The `umwayi view` JSON has a fixed schema of counts; it was not changed. The owner flow lines carry the list.
- No env name was added, so `docs/environment.md` is unchanged.
