# Open questions for the owner files

## Purpose

An owner file (queue.md rows, rules.yaml, agents.yaml, units.yaml, autonomy.yaml, guidance.yaml, credits.yaml, jobs.yaml, main-goal.md, `.github/*`,
deploy/projects.json) changes only when the panel AND the owner both allow it, never one alone (owner 2026-12-27). When a stuck task or a gap needs one to
change, the panel judges the write necessary and files ONE open question, backed by stored research. The user agrees or disagrees with
`umwayi queue answer ID Yes` or `... No --revisit-if none`; the Yes is the approval row. Without it nothing is written and everything keeps running
with the file as it is. Shadow mode never agrees for the owner. Code: `umwayi/openq.py`. Research: [research-g0712b.md](research-g0712b.md), [research-g0714b.md](research-g0714b.md).

## Current state

The module, the never word `owner-file-change` and the owner flow lines exist. The trigger is built (G-0712c): `deploy/openqlane.py` runs in the driver's amend lane. For an open gap row with the cause `tool_blocked_by_rule`, `rules_said_ask`, `config` or `rule_blocks_tool` it asks the guide one question in a fixed one line shape (`UMWAYI-OWNERQ NONCE {json}` or `none`), runs the research step, files the question and says `Open question Q-nnnn filed for FILE: ...`. At most 2 new questions in a slice. A row is tried once (`.umwayi/open-questions/tried.json`). The gap row keeps going and nothing waits. Check: `tests/test_g0712c_open_question_trigger.py`.
The owner flow prints `Open questions for you (owner files): N`, and the slice end prints `Open questions: N` when N is above 0.
Built in G-0714b: an unparseable guide answer is asked once more with a new nonce, then `none` (`tried.json` keeps both tries); an ask that ends on `deadline_passed` files one question (keep the denial) and never approves; an owner file is written by a panel merge or an accepted amendment of `rules.yaml` only after the Yes row (`openq.approved_files`, `panel.never_delegated`, `amend.owner_question`), and the write closes the row. Check: `tests/test_g0714b_owner_decisions.py`.

## Decisions log

- 2026-12-26 (G-0712c): the trigger is a lane next to the amend lane, not a hook in `gapfeed.feed` (a feed call must not wait for a model). It never calls `umwayi/amend.py`.
- 2026-12-26: owner order; reuse the `decision` row kind and `queue answer`; a No that stands is not filed again.
- 2026-12-27 (owner, G-0714b): owner files may change only when the panel and the owner both allow it, no skipping; Q-1454 is a test that a guard only PR gets a backup and an owner file PR needs the Yes row. This replaces the 2026-12-26 rule that the panel never applies one.
- 2026-12-27 (owner, G-0714b): E36-36 Sources check keeps its rule; the `proxy_body` check runs first, then one in-try re-ask, and only a second miss counts.
- 2026-12-27 (owner, G-0714b): Q-1492 the OpenCode plugin passes the hook's own deny text to the model (a guard adapter).
- 2026-12-27 (owner, G-0714b): an unparseable guide answer is retried once with a new nonce.
- 2026-12-27 (owner, G-0714b): the ask timer stays a denial and files one open question when it ends on `deadline_passed`; never an auto approval.
- 2026-12-27 (owner): Q-1400 draw part is built (`redraw_benched`, G-0694d); the Mistral key for Vibe is not open.

## Open questions

None open. A new row is added here when an issue needs an owner file and the owner has not answered.
