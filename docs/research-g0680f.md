# Research for G-0680f (a 27 s run and a 100 UU drop, e2e32 item 18)

## Purpose

In the e2e32 log a 27 s builder run settled at "measured 1 UU 1462 micros", and the goal budget fell from 146 to 46 UU soon after. The question: double charge, a reserve not released, or a legitimate floor.

## Current state

The finding below is merged and tested (`tests/test_g0680f_close.py`).

### Finding

Not a double charge and not a lost release. The log itself shows the 27 s run took 1 UU: the task budget had 147 UU left at 17:30:53 and the goal budget 146 UU left at 17:31:33, from 169 UU. The next 100 UU fell between 17:31:33 and 17:35:11, and a later run (fix try 1 of the same task, 3.5 minutes, before the merge_main line at 17:35:09) is the cause. A run settled `declared` (or `unknown`) is counted at the declared per run figure of 100 UU, as the other runs in the same log show (`settled, declared 100 UU`). That is the legitimate per run floor of units.yaml, not a charge on the 27 s run.

Code read: `goalbudget.spent_micros` counts the settle micros when a settle exists and the full reservation only while there is none. `Account.record` adds that figure once per run in `goalrun.collect_child`. The settle row carries `released = reserved - measured`.

## Source and idea copied

| Question | Choice | Source (https) | Verdict |
| --- | --- | --- | --- |
| How is a hold released when the real amount is lower? | Count the reserve until settle, then the measured figure only, and say the three figures in one line | https://docs.stripe.com/payments/place-a-hold-on-a-payment-method | "A partial capture automatically releases the remaining amount." Same as our settle row. The new line `Budget: run R reserved N UU, measured M UU (micros), released X UU (micros).` makes the release readable |

`python3 -m deploy.websearch` returned nothing here (the `ddgs` library is not installed, cause `no_library`), so the page was read with WebFetch.

## Decisions log

- 2026-12-25 (G-0680f): no accounting code changes. `budget.settle_note` adds one line before the `settled` line, which stays the last line (the "last line:" text of the builder log and the pinned tests keep working). Check: `tests/test_g0680f_close.py`.

## Open questions

- A `declared 100 UU` settle for a helper with no token report (agy, aider) is a floor by design; whether the floor should be lower is an owner choice in units.yaml.
