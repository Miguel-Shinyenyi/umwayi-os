# Research g0702d: judge reasons, vibe replies, one CI clock

## Purpose

Close four e2e 36 issues in the panel and the CI watch. E36-02: u-codex rejected queue decisions with `unsafe` and no reason, so every
decision split. E36-05: u-vibe gave `wrong_nonce` three times and sat out one hour. E36-08, E36-18, E36-33: pull request 573 showed two
CI ages in one second and a first look that reset.

Flow position: panel votes stand in for the owner in shadow mode (queue decisions, plans, pull requests). The CI watch is the step
after a goal forms its pull request. Each fix makes one wait or one split clear itself, with one fixed log line.

## Current state

Local reproduction on this Mac, scratch folder, no keys typed:

- E36-02. `codex exec --sandbox read-only` on the real queue decision prompt (built with `panelstep._vote_text`), 3 runs: all three
  rejected with code `unclear` and gave a reason, but on the line BEFORE the verdict line. The parser read the reason only after the
  verdict line, so the log said "It gave no reason". The prompt also said "A reply with no reason line still counts" (`umwayi/panel.py`
  REASON_ASK). The cause of the reject: the queue prompt carried the report block (`diligence.JUDGE_BLOCK`: "Check the report for its
  `Read:` and `Research:` lines"), and a queue row has no report, so codex rejected for the missing lines (all three replies say so).
- E36-05. `vibe --output json --resume ID` on two prompts with different nonces: the array holds the whole history (user, reasoning,
  assistant per turn: 6 then 9 messages). Both replies were right here. The code (`clisession.answer_text`) took the LAST assistant
  message of the whole array, so a turn that ended with no assistant text (reasoning or a tool turn) returned the assistant text of an
  earlier vote, with that vote's nonce. That is exactly `wrong_nonce` (`verdictwhy.why_not`: a tag line with a different nonce). I could
  not make vibe end a turn with no text on demand; the fixture uses the captured array shape.
- E36-08. `gh pr view 573`: still OPEN, CI running, no merge. The split vote while CI ran was kept for the head and not re-asked (log
  1433, 1825). The later stop was the budget class (`owner (budget)`, log 1826), fixed by G-0699 (hub/g0699-int). No code change for the
  vote or the slot.
- E36-18, E36-33. `goalci._CI_FIRST` is a per process monotonic dict. Two loop processes each had their own first look (416 s and
  251 s in one second), a restarted process said 0 s. `saidmemo` keys the line by `first looked at // 300`, so the two buckets differed
  and both lines were said.

## Decisions log

1. A reject with the code `unsafe` or `not_the_goal` and no reason is asked once more for the reason (`judgelog.REASON_REMINDER`); still
   none: the judge abstains (`unclear`, no vote counted) with the line "reject without a reason, counted as unclear". Emulates Promptfoo
   `llm-rubric`: the grader returns `reason`, `score`, `pass`; transport or parse failures of the grader are failures, not votes
   (https://www.promptfoo.dev/docs/configuration/expected-outputs/model-graded/llm-rubric/, fetched: "If the model omits both fields, or supplies only an invalid score, grading fails."). The bench after three silent votes already is the circuit breaker open state with a wait (Resilience4j,
   https://resilience4j.readme.io/docs/circuitbreaker, fetched: it "rejects calls with a `CallNotPermittedException` when it is OPEN", then HALF_OPEN after the wait duration). Not emulated: the model side JSON mode.
2. The parser reads a `reason:` line up to three lines before the verdict line too (`panel._reason_before`). The prompt says an accept
   may leave the reason out and a reject must give it.
3. A queue decision gets `diligence.JUDGE_BLOCK_QUEUE`: no `Read:` or `Research:` demand; `unsafe` only for money, a secret, a push to
   main, publishing or a guard file.
4. Asks per decision: unchanged. `MAX_SAME_INPUT_ASKS` (2) and the plan key cache already stop a third ask of one judge on one input in a
   slice. The reason gate removes the split that caused the re-asks, so the reserve judge is not needed for it.
5. vibe: only the messages after the last `user` message are this turn's (`clisession.answer_text`). A turn with no text is an empty
   reply, which the existing repair asks once more, not a `wrong_nonce`. No tolerant nonce read.
6. One CI first look: a wall clock in `.umwayi/goals/.ci-first.json` under one lock, read by every process and every slice (a day of
   memory). The process clock is the fallback when the folder is unusable. Emulates the Zuul and merge queue idea of one shared state of a
   change, not one per worker (Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html, fetched: it "rejects calls with a `CallNotPermittedException` when it is OPEN", then HALF_OPEN after the wait duration).

## Open questions

- None that block. Live check for the next Modal run: no `u-codex ... answered with a verdict (reject, unsafe) ... It gave no reason`
  without the line `asking once more for the reason` before it; no `why wrong_nonce` for u-vibe; each `CI waits: ... first looked at N s
  ago` for one pull request shows N growing, never a reset, and one line per 300 s window.
- E36-05 asked that after the bench the stand-in is asked once per decision. The judge cache (`judgecache`) already reuses a stand-in's
  verdict for the same input in a slice; I found no per ask stand-in run to remove, so no change. Queue row if the next run shows one.
