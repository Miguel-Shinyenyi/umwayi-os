# Research g0709p2: credit stop test, same platform judges, expired login

## Purpose

Guide row G-0402 asks 3, 4 and 6. Ask 3: prove the 5 percent Bedrock credit stop ends a looping run, and print the credit and the stop level at slice start. Ask 4: two judges of one platform need both yes. Ask 6: a really expired login still marks the helper not signed in.

Where it sits in the flow: ask 3 guards the money edge of step 5 (tasks built in parallel). Ask 4 sits in the panel vote that approves plans, answers and queue rows. Ask 6 sits in the slice start sign in check. The fixes make three things automatic: the stop is proven, the thin panel is said and counted, and the sign in ask is pinned.

## Current state

- The proxy has no call cap of its own. The stop is a file: `container.watch_stop` writes the line from `stop_verdict` (the same `bedrockgate.check` as `_reserve`) into the stop file that `Proxy.reserve_call` reads, answering 403. The new test runs a loop of real calls through a real `Proxy`, the real watcher and a planted `credits.yaml` with 601 UU left of 12000. Call 1 is 200, then the stop is written, every later call is 403 and none reaches the upstream.
- Slice start: `container.credit_start_line` prints credits left and the stop level in UU from `bedrockgate.status` (one line inside `harness_proxy`).
- `shadow.judges_fallback` seated two judges of one platform without a word. Now it sets `Roles.same_platform`, prints `LINE_SAME_PLATFORM` and the driver counts it in a `Same platform votes: N` slice end line (shown only when above 0).
- `panel.decide` already needed two accepts for a yes. The gap was the reserve tie break (`_tiebreak`), which could turn a split into a majority. It now skips same platform roles. A split goes on to the existing recheck and wait path.
- Amendment votes (`amendvote._fallback_roles`) already refuse a same platform pair, so they are not touched.
- Ask 6 needed no code change: `failcause.classify` only gives not signed in when the text has a sign in word. The test reads every real `not_signed_in` row of `tests/fixtures/failcause_texts.json` through `signin_assist.state_of`, `container.signin_probe` and `container.signin_marks`.

## Decisions log

1. Quorum rule. Source (fetched): https://etcd.io/docs/v3.5/faq/ , "An etcd cluster needs a majority of nodes, a quorum, to agree on updates to the cluster state." Emulated: no decision on a thin or even panel; with two voters a majority is both, so a split is not a yes. Not emulated: a third voter for same platform pairs (the reserve), because a third voice from the same family adds no independence.
2. Provider limit versus local stop. Source (fetched): https://docs.aws.amazon.com/bedrock/latest/userguide/quotas.html , "Model inference in Amazon Bedrock is controlled by quotas on token usage." The provider quota is the upstream's own refusal. The 5 percent stop is ours and ends the run first, so no cap was added (open budget mode).
3. The stop level is `total * 5 // 100`, the largest whole UU at which `bedrockgate.check` refuses.
4. Shadow mode only: the same platform seating exists only in the shadow fallback.
5. Local CLI runs were not done. They need no CLI: the tests use fakes and the real fixture texts.

## Open questions

- A vote that stays split after the rechecks of a same platform pair follows the old path (replan or wait). A stronger rule (always defer the vote) is not built.
- The slice end line counts same platform lines seen in the driver output. A vote run by the review lane subprocess is counted only if its line reaches the driver output.
