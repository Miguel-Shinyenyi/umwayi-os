# Research G-0724b: the judge of a pull request gets what a reviewer reads

## Purpose

A judge of a pull request is told to accept only when the change does what its description says. It was given no description. Give it the title, the body, the task's checks and files and the check results; say in the log which judge was unclear and why; never start a fix try for an unclear vote alone; and move a flipping judge's next ask to a reserve. Linked from [panel.md](panel.md). Evidence: Modal run e2e49 (Q-1809, Q-1811, Q-1812, Q-1815). Owner question 2026-12-28: how can they be unclear when they have context, unless they were not given the pull request's context and code.

## Current state

Fetched 2026-12-28.

1. Zheng et al., Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena, https://arxiv.org/abs/2306.05685 (fetched, abstract). Quote: "We examine the usage and limitations of LLM-as-a-judge, including position, verbosity, and self-enhancement biases". Emulated: the same judge flipping on one input is treated as a reliability fault, so its next ask goes to another judge, and the prompt is fixed text plus capped data, not free chat. Not emulated: swapping the order of the two answers (a verdict here is one change, not a pair).
2. GitHub docs, About pull request reviews, https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/about-pull-request-reviews (fetched). Quote: "Reviewers can also comment on specific lines, suggest exact changes, and discuss implementation details." The page names no description or checks tab; that a human reviewer reads description, checks and diff together is from the GitHub pull request screen, unfetched.

Facts in the code (read before the change):

- `deploy/shadow.py judge_prompt` gave a judge the diff (data block), main goal, context, code map and one line per open goal. No body, no task checks or files, no CI state.
- `umwayi/panel.py parse_lenient` turns a reply with no verdict line and no single verdict word at its start or end into a fixed reject `unclear`. So `unclear` is a reply format fault. A judge without the description has less to say, which makes it likelier.
- The log said only `the judges do not agree (unclear)`.
- `panelstep.merge` started a fix try on two rejects whatever the codes (`fix:unclear`, `fix_waits:scope,unclear`).
- `_split_rechecks` asked the same judge again after it changed its code (9 runs of one judge on G-M0175 T-01).

## Decisions log

- Q-1811: `shadow.pr_info_text` builds one data block: title, check line, body (cut at 4000 characters with the marker `(body cut: longer than 4000 characters)`), and, when the body has `Built-by: umwayi-os goal G task T`, the task's checks and files from the packet. The block is cut to 6000 characters and per platform by `judgeprime.cap_data`. MAX_DIFF_CHARS stays. The packet text is already in the body. A pull request with no task gets the title, check line and body.
- Q-1812: no edit of the guard file `umwayi/panel.py`. `shadow._ask_judge` (the old closure of `vote`) prints one line for an unclear reply: judge, reply length, how it was read, what ended the run (`last_outcome()["why"]`).
- Q-1809: `shadow.settle_unclear` asks an unclear judge once more with the new context and a note, then the next reserve once. Still unclear, the seat stays. `panelstep.merge` returns `waits` (vote kept) when the pull request's checks passed and the only reject code is `unclear`. A real code (`scope`, `tests_missing`) keeps the old path, so `scope,unclear` still starts a fix try.
- Q-1815: `panelstep._seat_out_flippers`: after a recheck, a judge whose codes differ from its codes one recheck ago gives its seat to the reserve for the next ask, with a line.

- Coordinator order (pull request 595 deleted the status part that merged pull request 590 added, and no judge saw main): `shadow.main_changed` (read only git: `merge-base origin/main HEAD`, then the files the pull request touches that main changed after the base, at most 20, with the subject of main's commit so a merge names its number) goes into the same data block under "Files of this change that main changed after the branch base". One fixed line (`REVERT_LINE`) tells the judge to reject with `scope` or `wrong_behaviour` when the change deletes or reverts content a merged pull request added, unless the description says so. If the branch head is not in the clone the block is empty (the judge is asked as before).
- Does the panel already read a draft? `judge_early` (driver) reads every loop pull request in review whose `ci_running` is True, and `ci_running` is True for a draft, so a draft pull request of a task in review is voted on before CI (log: `was read while its checks run`). That path covers pull requests that belong to a task (`loop_pulls`). It does not cover an outside pull request: `open_prs` leaves drafts out, so a draft opened by hand (as 595 was, by the report) is never voted on. Not changed here: `deploy/driver.py` is builder g0724a's.

## Open questions

- Outside draft pull requests are not voted. Recommendation: let `open_prs` keep drafts for the early read only (a vote kept at the head, nothing merged); it is a driver change for a later task.

- A `scope` reject from one judge and `unclear` from the other (the #593 wording) still starts a fix try. Recommendation: keep it. The scope reject is a real code and the rule of the brief keeps that path. Reconsider after the next run shows whether those fix tries pass.
- `waits` repeats on each pass while the head stays the same, because the vote is kept. Recommendation: accept it, a new head or a judge change ends it; a counter would need a new file.
