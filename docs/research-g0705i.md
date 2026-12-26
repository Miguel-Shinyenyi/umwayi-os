# Research g0705i: judge vibe wrong_nonce, agent name mask, sources check

## Purpose

Close three items. E37-08 (E36-05 seen again live: `judge u-vibe gave no usable answer 3 times in a row, out for one hour`). Q-1455 (bound the `u-` agent name that skips the key mask). E36-36 (the Sources check failed a try that had made a change).

## Current state

E37-08. Run on the Mac with the installed vibe, scratch folder, the vote prompt shape of `deploy/panelstep.py` `_vote_text` and the judge flags of `routeplatform.exec_argv`. Five turns (one new session, four `--resume`) all gave the right nonce. So the cause was not the reply text of one turn. What changed per turn: `--output json` of a resumed session prints the whole history (6, 9, 12, 15 messages; 1.7 KB then 7, 11, 13, 16 KB with a short prompt). `--output streaming` of a resumed turn printed 1820 bytes, this turn only, one JSON object per line.

Cause. A judge session lives for a day and holds every vote (about 12 KB of prompt each). The history passes 1 MiB. `reply_text` reads `stdout[:ANSWER_MAX]` (1 MiB) and a run keeps only `MUSE_OUTPUT_MAX` (1 MiB, the first bytes). The array is cut before the reply, so `json.loads` fails, `_json_values` then decodes each indented object of the array as its own value, and `answer_text` takes the last whole assistant message: an earlier vote with its own nonce. `verdictwhy.why_not` calls that `wrong_nonce`. The re-ask uses the same resumed session, so it fails the same way, three times, and the bench follows. PR 574 (last user message slice) only helped while the array was whole. Reproduced: a vibe shaped history of 1.2 MB gave `UMWAYI-VERDICT 000000000000004d ...` and `wrong_nonce` for the new nonce, complete or cut.

Fix. A resumed vibe turn runs with `--output streaming` (`umwayi/routeplatform.py`), so no history is printed. `clisession.answer_text` returns None for a vibe output that holds a cut pretty printed array, so an earlier vote is never read as this reply. A first turn keeps `--output json`. `deploy/judgelog.py` is unchanged: its re-ask works once the reply is this turn's.

Q-1455. `refusalnote.agent_shaped`: shape `u-` and lower case words, at most 48 characters, and no segment that is a key prefix (`sk`, `akia...`, `asia...`, `ghp`, `gho`, `ghs`, `xox...`, `pk`, `rk`). Anything else goes through `scribe.scrub_message`.

E36-36. `goalrun._Run.try_has_change` (a commit past the base, or a dirty tree). A try with a change and no research id is kept: the fixed line `pinning.LINE_SOURCE_KEPT` is printed, the source note event is recorded (the pull request text names it) and the tester judges the change. A try with no change still fails as before, bounded by `SOURCE_REFUSALS_MAX`.

Flow place. E37-08: panel votes (shadow mode stands in for the owner), the judge must answer without a bench. Q-1455: the refusal line the fix try packet reads. E36-36: builder tries, tester stage; the change is not thrown away.

## Decisions log

- Use the CLI's own per turn output mode and not a tolerant nonce read. Source: https://docs.mistral.ai/vibe/code/cli/work-with-cli (found by web search, the page text itself was not fetched): "--output ... text (the default), json, and streaming. Streaming emits newline-delimited JSON per message." Also read on the Mac: `vibe --help` lists `--output <OUTPUT> ... [possible values: text, json, streaming]`.
- A circuit breaker with a cool down already exists (`LINE_SILENT_OUT`); it is kept. Source: https://resilience4j.readme.io/docs/circuitbreaker (fetched in round E36-05: an open state with a wait duration).
- Secret masks match key shapes wherever they sit. Source: https://docs.github.com/en/code-security/secret-scanning/introduction/supported-secret-scanning-patterns (fetched): provider patterns are "Secrets tied to a specific service provider (such as AWS, Azure, Stripe)", detected by regex. The page names no `AKIA` prefix; our prefix list is our own and is labelled so. The agent registry check of the Q-1455 spec was not built: the shape plus prefix rule needs no file read in a pure function.
- E36-36 emulates a merge queue that keeps a green change and records a note for a missing field. Not emulated: asking the same builder again (it costs a run and the change is already there).

## Open questions

- Existing judge sessions on Modal already hold more than 1 MiB. Streaming does not read them, so they work again at once. The owner may still want a size cap on a resumed session; no rule was added.
- The live vibe on Modal may differ from the Mac version. The next run must show the line below.
- Live lines to look for: no `Panel: judge u-vibe gave no usable answer` and no `why wrong_nonce` for u-vibe; `agent u-bedrock-opencode-gptoss120b, platform` unchanged; where a try had a change and no source id, `Sources: ... the change is kept and goes to the tester`.
