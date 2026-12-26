# Research G-0688b: short stories refused, a cause word of its own, a fixed story after two refusals, a fetch once per head

## Purpose

Owner answers, chat, 2026-12-26, to the open questions of [research-g0687i.md](research-g0687i.md): refuse a story under 100 words too, give the refusal its own cause word `story_no_analogy`, and after the second refusal use umwayi's fixed story so the pull request opens. Builder R built `goalsync.refresh_origin` (it can take up to 20 s on a busy start pass); it now fetches once per task and head in a slice. Check: `tests/test_g0688b_story_fallback.py`. Owner stop: yes (code change to the build and pull request path).

Risk first: a short or missing story now fails a build, and every shared test status part needed a story (`tests/goal/runsupport.py` `STORY`). The bound is two refusals, then the fixed story. A hands-off run is never stalled by a writer's phrasing.

## Current state

- `umwayi/goalpr.py` `story_refusal` refuses a text that is missing or under `STORY_MIN_WORDS` (line `STORY_SHORT_REFUSAL`), and a usable story with no marker (`STORY_REFUSAL`). A text over the limits (too long, too many paragraphs) is not refused: `story_of` gives the fixed story for it.
- `umwayi/goalrun.py` `_Run.story_check` runs only for a part the helper wrote. A part that umwayi wrote (`write_status_part`) never reaches it, and a part whose `what` line says "written by umwayi, not the helper" is skipped as well (a later fix try reads that part again).
- `story_refusals` counts `story_refused` events of the task's own log, as `no_change_runs` counts `no_change_free` (`STORY_REFUSALS_MAX = 2`).
- `umwayi/goalpacket.py` CAUSES row `story_no_analogy` is `("failed", "outcome")`. `status_file_invalid` stays for a part that does not parse. The fix packet and slice lines print the cause word, so they name it with no further change.
- `goalpr.pr_text(story_fallback=True)` tells the fixed story, one analogy sentence (`STORY_FALLBACK_ANALOGY`) and one fixed line (`STORY_FALLBACK_LINE`) when the builder's story is still refusable. The fixed story is 100 words or more, checked by the test with `story_marker` and `STORY_MIN_WORDS`.
- `goalsync.refresh_origin(root, task=None, clock=time.monotonic)` keeps `(real root, task) -> (origin/main head after the fetch, time)` in `_FETCHED`. The goal loop passes the task.

## Decisions log

- Short or missing stories are refused (owner, 2026-12-26). Replaces the open question "a short story is not refused". One line (`STORY_SHORT_REFUSAL`, printable ASCII, under 200 characters) asks for 100 words and one analogy. Source: a commit-msg hook refuses a message that breaks the format before the commit exists: https://git-scm.com/docs/githooks
- Own cause word `story_no_analogy` (owner, 2026-12-26). Replaces the open question on a cause word. It covers both story refusals. Source: Kubernetes names each failure with its own reason string so a reader can tell causes apart: https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy
- Fallback after the second refusal (owner, 2026-12-26). Replaces the open question on the fix cap. The first two refusals fail the try and the next fresh builder is shown the line. The third bad story is accepted, one `story_fallback` event is written, one fixed line is said, and the pull request tells umwayi's fixed story with one analogy and one fixed line that names the fallback. If a later try writes a good story, that story stands (the fallback applies only while the story is still refusable). Source: a retry policy with a bound, then a fixed outcome, as in exponential backoff with a retry limit: https://docs.aws.amazon.com/general/latest/gr/api-retries.html
- Refusals are counted from the task's own log, as `NO_CHANGE_FREE` and `SATISFIED_FREE` are, so a restarted loop keeps the count. Source: an append-only log as the source of truth for a retry count: https://kubernetes.io/docs/concepts/architecture/controller/
- `open_draft` prints no refusal line for a task whose part umwayi wrote or whose story fell back; the line would be false.
- Fetch once per head in a slice: the same task is not fetched again while `origin/main` still holds the head of its last fetch and fewer than `REFRESH_MIN_S` (300 s) have passed. Another task, a moved head or a later slice fetches. A call with no task is not limited. Source: git's own `fetch.writeCommitGraph` and `gc.auto` style rate limit, and the HTTP conditional request that skips work when nothing changed: https://developer.mozilla.org/en-US/docs/Web/HTTP/Conditional_requests
- Pins changed: `tests/test_g0687i_story_refusal.py` (short story now refused, cause word), `tests/goal/runsupport.py`, `tests/goal/wholesupport.py` and `tests/test_muse_try_05.py` (the shared fake status part carries a 104 word story with one analogy).

## Open questions

- The shared test status parts now carry a story. A test elsewhere that writes its own literal part through the real supervisor would fail with `story_no_analogy`. CI shows which; the fix is to add `rs.STORY`.
- `REFRESH_MIN_S` is 300 s, a guess for one slice. Say if the loop's slice is shorter or longer.
- A task already in review with a short story still gets a pull request with the fixed story (no refusal after the push). Say if those should go to a fix try.
