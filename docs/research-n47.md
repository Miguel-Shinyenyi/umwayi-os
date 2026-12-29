# Research n47: judge supply

## Purpose

The plan vote needs two live judge helpers. In e2e58 it reached one verdict. This note covers the judge supply fixes of builder n47: a judge out after a second slow start, an author never seated, a gate refusal that says not signed in, and a Judge supply line that names every agent of agents.yaml that is not a judge.

## Current state

- `deploy/judgelog.py`: a second slow_start of one judge in a slice puts it out for the slice at once (`judgeslice.note_slow_start`, `LINE_SLOW_TWICE`). The first may still be kept. The kept test counts the judge seat, not the tester seat. A cut that shows usage words is a limit and is not counted.
- `deploy/judgelog.py`: a refusal of `agent run` with the word gate and `not signed in` in its last lines writes the sign in readiness mark. No draw seats the agent until its login file changes.
- `deploy/panelstep.py`: `plan` holds the guide and `also` in `shadow.AUTHORS` for the whole vote. `judges_for`, `judges_fallback`, `reseat_next` and `reseat_fallback` never seat them, in the short case too.
- `deploy/shadow.py`: `roster_left_out` gives each agent of agents.yaml that the roster filters removed one fixed word. `judge_roster` says one `Judge roster: NAME left out (WORD).` line per agent and slice.
- `deploy/judgesupply.py`: the `out:` list names them as `NAME not_in_roster (WORD)`, a judge silent on this vote as `silent_on plan G-X`, an author as `author`.

Where the Bedrock agents went (code reading, no Modal state): a Bedrock OpenCode builder row has `writes: true`, so `roleseats.fits(row, "judge")` is false and `writers_of` hides it from the supply line. A Bedrock Aider row is on `routeplatform.NO_READ_ONLY` (Aider edits files). A Bedrock OpenCode reader row is dropped by the `bedrock-opencode` switch, a route pause (`roleseats.route_paused_names`), `probecount.not_working` or the rules (`rule_open`). The next Modal run says which, per agent.

## Decisions log

- 2026-12-30: second slow_start of a slice is out for the slice. Reason: e2e58 u-vibe was cut at 90.2 s, kept, then failed at once.
- 2026-12-30: authors are a contextvar, not a parameter, so the fallback paths that take only `names` see it. Emulates: a scheduler filter that runs before every placement. Not emulated: preemption.
- 2026-12-30: the line names filtered agents, as a scheduler lists the nodes it filtered out and why (Kubernetes kube-scheduler docs, unfetched: the page was refused by the fetch tool).
- Q-1939 (reserve judge at 30 s of silence) is not built. Hedged requests are the proven pattern (Dean and Barroso, The Tail at Scale, https://research.google/pubs/the-tail-at-scale/, fetched: "we suggest that large online services need to create a predictably responsive whole out of less predictable parts"; the page text holds no sentence on hedging itself). It needs the first output time of a run, and a route platform echoes only at the end.

## Open questions

- May Bedrock reader rows judge? The price rule for builder models is output at most US$2.50 per 1M. Recommendation: only reader rows (`read_only: true`, `writes: false`) of models under that price, behind the owner's yes, because a judge ask is one short turn and the Bedrock route is already paid.
- Q-1939: stream the first byte time from `agent run` before any hedge. Recommendation: log the first output second per judge run for one Modal run, then choose the hedge delay from that data.
