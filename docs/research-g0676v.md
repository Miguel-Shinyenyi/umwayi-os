# Research for G-0676v (worst case of panel renewals, unknown runs in the day cap)

## Purpose

Two asks of the guide review G-0393: (1) a panel retry in open mode renews a task allowance, so say the worst case in UU and print it at the slice start; (2) a run with no measured reading (unknown) must be charged at its declared price in the day cap, so unmetered helpers cannot run without bound. Sources were found with `python3 -m deploy.websearch` and stored with `umwayi/research.py` `append` in a temp store (R-0001, R-0002).

## Current state

| Ask | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| 1 | The slice start `Budget mode: open` line states the worst case: `needsyou.MAX_RECHECKS` renewals times `limits.per_run` for one task, times `gapfeed.MAX_OPEN` for a slice with that many open gap rows (3000 and 15000 UU at 600 UU and 5; G-0684b: that figure left the task budget out, the line now prints 6594 and 32970 for a 500 UU task, see [research-g0684b.md](research-g0684b.md)). The Bedrock 5 percent stop and the proxy call caps are not read from renewals, so they end work at any count. | https://docs.temporal.io/design-patterns/fixed-count-retries ; https://typescript.temporal.io/api/interfaces/common.RetryPolicy | Confirms. A retry policy needs a maximum attempt count, because unlimited retries mean unlimited cost; we keep 5 and now print what the count costs. |
| 2 | `budget.metered` is measured plus unknown plus in flight. Unknown runs settle at `limits.unknown_worst_case`, so that price is charged. Declared estimates stay out. | https://docs.temporal.io/design-patterns/fixed-count-retries | Same idea: a spend that cannot be read is bounded by a fixed worst case, never by zero. |

## Decisions log

- 2026-12-25 (G-0676v, guide G-0393 ask 1): `print_budget_mode` (deploy/driver.py, once per slice) adds the worst case to the open line. Capped mode has no renewals and prints no number. Pin changed on purpose: `tests/test_deploy_driver.py` (`test_the_budget_mode_is_printed_once_open_and_capped`). The first allowance is the task budget itself, up to `CEILING_UU` (600); the number counts the renewals only, as the guide asked.
- 2026-12-25 (G-0676v, ask 2): `budget.metered` did NOT charge a settled unknown run (it was in `spent` only), so a helper with no reading ran without bound under the G-0675 cap. Now `metered` adds the unknown part. The cap line says `counts measured, unknown and in flight work`. Pins changed on purpose: `tests/test_g0674c_store.py`, `tests/test_g0672o_order.py` (words only; their figures have unknown 0).
- 2026-12-25 (G-0676v): `tests/test_g0676v_worst.py` holds the worst case numbers, the credit stop at any number of renewals (ledger fake, real `bedrockgate.check`), the proxy caps (real `Proxy.reserve_call`) and the unknown charge.

## Open questions

- The worst case is renewals times the per run cap. A run may also end over its allowance by one run, and the goal budget no longer holds a panel retry (G-0666a). Whether to cap renewals per goal in UU is the owner's choice.
- Not run live on Modal.

## Links

- https://docs.temporal.io/design-patterns/fixed-count-retries
- https://typescript.temporal.io/api/interfaces/common.RetryPolicy
- research-g0675.md
