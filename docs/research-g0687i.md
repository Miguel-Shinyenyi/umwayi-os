# Research G-0687i: a builder's story with no analogy is refused

## Purpose

Owner decision, chat, 2026-12-26 (yes): a builder's pull request story with no analogy must be refused, so the builder writes one before the pull request opens. This reverses the soft half of the owner's 2026-12-25 withdrawal (G-0633), where a story with no marker was used and `story_advice` only printed a line. The older refusal of G-0489 (commit a4b675e9, a comparison marker made `story_of` return None and `pr_text` add a plain sentence) refused the opposite thing; its shape (a fixed word list, a fixed sentence, a refusal beside `story_of`) is reused. Check: `tests/test_g0687i_story_refusal.py`. Owner stop: yes (a code change to the pull request path).

Risk first: a hands-off run may loop on a weak writer. The bound is the fix cap (3 tries, then `needs owner (fix_cap)`, `umwayi/goalpacket.py` CAUSES `fix_cap`) and the next builder, which is a fresh one, not the same helper again. A writer that never writes an analogy ends in `needs owner`, not in a pull request with a story umwayi made up.

## Current state

- `umwayi/goalpr.py` `STORY_MARKERS`, `story_marker`, `story_of` (returns None for a story under 100 words, over 3000 characters or over 8 paragraphs, and then the fixed story stands) and `builder_story` (reads the free text of the status part).
- The builder prompt asks for exactly one analogy sentence (`umwayi/goalrun.py` `_STATUS_FORMAT`).
- Before this change `story_advice` printed one line in `goalpr.open_draft` and the pull request opened all the same. By then the branch is pushed, so a refusal there would leave a task in review with no pull request and no recovery.
- The build reads the status part in `_Run.scope_check`. A part that is missing or invalid ends the build as `status_file_invalid` with an error line (`_part_error_line`), and the fix try prompt shows that line as `Failure:` (`goalfix` state error, `goallog.error_line`).

## Decisions log

- Where the refusal lives: in `_Run.story_check`, called from `scope_check` after the helper's own status part was read. A usable story (`story_of` not None) with no marker ends the build as `status_file_invalid` with one fixed line (`goalpr.STORY_REFUSAL`) as the error line. No new cause word: `status_file_invalid` already means "the status part is not acceptable" (`failed`, `outcome`), and its error line is already carried to the next try. A fix try runs the same `scope_check`, so the second story is checked the same way. Source: a commit-msg hook refuses a message that does not follow the rule before the commit exists: https://git-scm.com/docs/githooks
- The re-ask: the next try is a fresh builder (the loop's fix try) that is shown the refusal as its `Failure:` line. This is the "once" of the re-ask in the brief, with a different carrier than `_PlanRun.replan_for_field`. A second run of the same helper inside one `_Run` was not built: it would need a second `begin_builder`, run lock and commit path, and a weak writer would only repeat itself. The bound is the fix cap. Source: a Job retries a failed pod on a new pod up to `backoffLimit`, then marks the job failed: https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy
- The line (printable ASCII, under 200 characters, so it fits the error line shape): "The story has no analogy and one is required: add one sentence that compares the change to everyday life (for example: It is like ..., Think of ..., Imagine ...)." It names the rule and gives the examples.
- One sentence: zero analogies is refused; two or more marker sentences print `STORY_ONE_ADVICE` once (soft, `story_advice`), in the build and in `open_draft`. Source for a hard floor and a soft ceiling: a linter has errors and warnings: https://eslint.org/docs/latest/use/configure/rules
- Markers added for everyday phrasing: `just like`, `much like`, `a bit like`, `acts like`, `behaves like`, `the way a`, `the way an`, `picture an`. "It is like a smoke alarm that says which room has the smoke" (pull request 569) already passed through `like a`. A word that only contains a marker (`likely`, `unlike`, `justlike`) is not one, by the same boundary rule as before.
- Not refused: a story that is too short, too long or missing. The fixed story stands for it, as before, and a part that umwayi wrote itself (`write_status_part`) has no story and is not refused. The owner's decision names a story that is usable and has no analogy.
- `open_draft` keeps a printed line only. A task built before this change may already be in review, and a refusal after the push cannot be recovered by the loop.
- Pins changed: `tests/test_g0633_story_analogy.py` (soft behaviour reversed, comment added; `STORY_ADVICE` became `STORY_REFUSAL`). `tests/test_goalpr.py` needed no change.

## Open questions

- A short story (under 100 words) is still not refused and gets the fixed story. Should it be refused too? That would make every story obligatory, a stronger rule than the owner's words.
- A task already in review with a no-analogy story gets a pull request with the soft line only. Say if those should be sent to a fix try as well.
- When the fix cap ends the refusal as `needs owner (fix_cap)` in shadow mode, should umwayi instead fall back to its fixed story (as for a missing story) so the pull request opens and the panel is not left waiting on a weak writer? It would make the refusal a soft rule after 3 tries. Say which you want; no code changes until then.
- The refusal is a failed try. If the owner prefers a cause word of its own (`story_no_analogy`) for the logbook, it needs a row in `CAUSES` and its pins (`tests/test_goalpacket.py`).
