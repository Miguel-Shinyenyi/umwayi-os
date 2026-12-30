# Research n56: honest pool demand and Bedrock reader judges

## Purpose

Q-1977, owner YES 2026-12-30. Item 1: in e2e59 the log said `Pool: judge 0 drawable` and `Pool: floor met for all roles` while 4 plans waited for judges. Item 2: the read only Bedrock rows (`u-bedrock-read-*`) were named `left out` in the judge roster; the owner wants them as judges under a switch, a price rule and the credit stop.

## Current state

- `pool.slice_pass` took judge demand from queued tasks and from goals not yet planned. A plan that is planned and waits for the panel was not counted, so the role looked idle. Now `pool.votes_waiting` reads `roleseats.standby_need` (plans waiting for the panel, tasks in review with an open pull request, the filter `goalpr.split_by_open_pr` through `roleseats._wait_for`). With demand and no drawable judge the existing `LINE_SHORT` prints (`no usable helper`).
- A Bedrock reader row is platform `opencode`, provider `amazon-bedrock`, `read_only: true`. `fits(agent, "judge")` already accepted it (it does not write), and the route switch `bedrock-opencode` is on by default, so it was a judge whenever the rules said Yes. Now `roleseats.bedrock_judge_words` closes it unless: switch `bedrock-judges` on (off by default, env `UMWAYI_CLI_BEDROCK_JUDGES`, flag `SWITCH_CLI_BEDROCK_JUDGES`), `read_only: true`, model in an allowed family (gpt-oss, Qwen, Kimi, GLM, Gemma, MiniMax, Nova 2 Lite; not Legacy, Anthropic, ergo, nova-pro, nova-lite), output price at most US$2.50 per 1M (`bedrockgate.LIST_MICROS_PER_MTOK`, the table the builder rule uses; no second table), and credits above the 5 percent stop (`bedrockgate.check`; no reading also closes). A paused route is closed by the existing `route_paused_names` in `draw_gone`.
- One place decides: `draw_gone(root, "judge")`, so the roster, the reseat and the pool all agree. `shadow.roster_left_out` names the words `cli_off`, `not_read_only`, `model_out`, `price_over`, `price_unknown`, `credit_floor`, and `benched` for a paused route.
- Judge calls use the existing agent run and credential proxy path with its call log. No network or process code was added in `umwayi/`.
- Helper identity: the panel counts the platform word (`panel.platforms_problem`, `panel.PANEL_PLATFORMS`, `shadow.platforms_of`). `bedrock-opencode` is a CLI switch name, not a platform. So Bedrock readers are the helper `opencode`, one vote with `u-opencode`. The supply line says `bedrock (N voices) is one helper in the platform count`.
- Live line: `Judge supply: Bedrock reader judges are on (N rows, cheapest model X, credits left Y UU); bedrock (V voices) is one helper in the platform count`, once per slice when the switch makes rows eligible.

## Decisions log

- Emulated: GitHub Actions Runner Controller, target = minRunners + jobs assigned (https://docs.github.com/en/actions/hosting-your-own-runners/managing-self-hosted-runners-with-actions-runner-controller/deploying-runner-scale-sets-with-actions-runner-controller, fetched: "The target number of runners created will be calculated as a sum of minRunners and the number of jobs assigned to the scale set"). Waiting votes are jobs assigned.
- Emulated: Kubernetes scheduler filtering, one decider with named reasons (https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/, fetched: "The filtering step finds the set of Nodes where it's feasible to schedule the Pod"). Not emulated: scoring, preemption.
- The gate lives in `draw_gone` (not a new filter in `_eligible`) so every judge draw path reads it.
- The unknown price closes the row (`price_unknown`): a model without a list price cannot be proven cheap.
- Not done: the Bedrock route as its own helper. It needs `PANEL_PLATFORMS` and `platforms_problem` in `umwayi/panel.py` (guard file, off limits) to know a second key for platform `opencode` with provider `amazon-bedrock`.
- Effect to know: before, enabled readers were judges by default; now they are out until the owner runs `python3 -m deploy.container cli self enable bedrock-judges`. Guide and tester seats are not gated by this switch.

## Open questions

- Should the Bedrock route count as its own helper in the quorum? Recommendation: yes, after the first run with the switch on shows the voices answer; the owner decides, and the change is in `umwayi/panel.py` (`PANEL_PLATFORMS`, `platforms_problem`) and `shadow.platforms_of` (return a route key for platform `opencode` with provider `amazon-bedrock`). Until then, readers help fill the supply but never make the second helper alone.
- Should `nova-micro` and `nova-lite` judge? Recommendation: no; docs/bedrock-harnesses.md records a bad judge format for nova-micro and the owner list names only Nova 2 Lite.
