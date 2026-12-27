# Research G-0715j: panel judges, roster and plans (e2e41)

## Purpose
Seven findings of run e2e41. Flow place: the panel step, between a plan made by the guide (goal creation) and the approval that lets tasks build. The fixes make the seat draw, the verdict reading and the tie break automatic, so no owner step is needed.

## Current state
- E41-12 (Q-1659, Q-1663). `roleseats.fits` returned False for any kind outside builder, tester and guide, so `eligible(root, "judge")` was always empty and `shadow.judge_roster` never added an agent. The old tests mocked `fits` and hid it. Now `judge` is a kind of its own: a CLI that can start as a reader and an agent that does not write (the tester rule, Muse included). Real `agents.yaml` (read only copy): before 0 eligible, roster 3 with 0 outside; after 31 eligible, roster 31 with 28 outside. Draws keep helper diversity first (`panel.pick`, G-0712a).
- E41-01, 11, 13, 37, 38. `panel.read_accept` marks an accept that was only read from words. `judgelog` treats it as no verdict line (asked with the shape, then for one word, then an abstention); `panelstep._finish` and `shadow.vote` never count it. A read reject stays a reject. A strict reject that says only `unclear` joins the reason gate (`REASON_CODES`): asked once for the reason, then silent. H's `research.ids_line` reaches the re-ask through `run` (H test kept).
- E41-02, 03 (Q-1646, Q-1647). `judgeslice.note_silent` and `silent_on` keep, per slice, the judges silent on a subject (key of the plan, answer, queue row or pull request). `judges_for`, `judges_fallback`, `reseat_next` and `reseat_fallback` leave them out, so a silent seat falls to the next free helper.
- E41-20 (Q-1665). `panelstep.plan` asks the idle reserve once on a 1-1 split, before the rechecks and the replan (`_tiebreak`). Two judges of one helper and one model keep a split a wait (G-0709p2). A reserve of another model may break it (G-0710c ruling kept).
- E41-15 (Q-1664). `goalfiles.gap_held` reads the open gap rows; `plan_overlap_of` counts a parked task of such a row as a holder of its files.
- E41-06. `driver.say_order` and `say_order_done` print the order (answers, pull requests, plans) with counts. The order itself already ran answers first (G-0476, G-0714d); the log never showed it.
- E41-16. `judgeslice.note_cause` keeps the cause of a judge put out for the slice; `shadow.seat_words` reads it, so the refusal line and the seat line tell one cause. No usage mark is written by it.

## Decisions log
- Tie break by the third voter: emulated Raft (randomized timeouts exist so a split is resolved quickly instead of retried; here the reserve is the third voter). Not emulated: terms and re-election.
- Reviewer choice: emulated GitHub review assignment (round robin "chooses reviewers based on who's received the least recent review request", and busy members are passed over) for the seat order and for skipping a judge that failed on a subject. Not emulated: load balance counts over 30 days.
- Do not offer a failed task to the same worker again at once: a Kubernetes Job backs off between retries (unfetched: the page was fetched but its backoff section was past the read limit; named from memory).
- Sources fetched 2026-12-27:
  - https://docs.github.com/en/organizations/organizing-members-into-teams/managing-code-review-settings-for-your-team : "The round robin algorithm chooses reviewers based on who's received the least recent review request"; "Any team members that have set their status to "Busy" will not be selected for review."
  - https://en.wikipedia.org/wiki/Raft_(algorithm) : "Raft uses a randomized election timeout to ensure that split vote problems are resolved quickly."
  - Raft paper (raft.github.io/raft.pdf): unfetched as text (compressed PDF).
  - Gerrit and Zuul reviewer assignment: unfetched.

## Open questions
- `umwayi/panel.py` is a guard file (new `read_accept`): owner stop.
- The order of steps is unchanged. If the next run shows asks still waiting with plans voted, the cause is the answer skips named by the new line, not the order.
- Live lines the next run must show: `Judge roster: N agents of M helpers, K outside the projects.json panel` with K above 0; `Panel judge ..: no verdict line, its words are never read as an accept.`; `Plan of goal G: the judges split; reserve judge .. broke the tie`; `Panel order: answers first (..)` and `Panel order: answers done before the first plan vote`; one cause word in `silent ask, cause X` and `Panel seat: NAME not drawn: X`.
