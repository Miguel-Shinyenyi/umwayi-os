# Research for G-0675 (the cap judges metered spend, umwayi commits Aider work)

## Purpose

Two owner decisions of 2026-12-25 ("I accept all of your recommendations"): the day cap in `Driver.over_cap` judges measured spend plus work in flight, and umwayi commits the work of `u-bedrock-aider-*` builders. Each is checked against outside sources found with `python3 -m deploy.websearch` and stored with `umwayi/research.py` `append` in a temp store (items R-0001 to R-0003).

## Current state

| Decision | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| 1 | The cap counts `metered` (measured plus open reservations); declared estimates stay printed apart. | https://docs.stripe.com/api/billing/meter-event ; https://stripe.com/resources/more/usage-metering | Confirms. A billing meter bills measured events, not estimates. See also research-g0672.md. |
| 2 | Aider is run with `--no-auto-commits --no-dirty-commits`, so no commit exists unless umwayi makes it. | https://aider.chat/docs/git.html | Confirms. The flag stops aider from committing its changes, so the commit is missing by design. |

## Decisions log

- 2026-12-25 (G-0675, owner): `Driver.over_cap` ends the loops only when `budget.metered` (measured plus in flight) reaches the project cap. The spend read still gates the check (an unreadable spend still closes after two reads) and the meter read is a second step: an unreadable meter keeps the old `spent` verdict. Open mode and test mode are unchanged. The 'Ask me first' line and capped mode are unchanged in text. Pins changed on purpose: `tests/test_g0593_daily_cap.py` fakes the meter.
- 2026-12-25 (G-0675, owner): `goalrun.cannot_commit_itself` is true for `bedrock-aider` with `writes: true`, as for `codex`. A commit is really missing: `umwayi/aiderbedrock.py` passes `--no-auto-commits --no-dirty-commits`, so every Aider task ended `no_commit`. Umwayi now commits through `commit_for_builder`; scope and shadow checks still read that commit.

## Open questions

- Not run live: a real Aider run on Modal has not shown the commit yet.
- A capped project whose declared spend is large now runs on until measured plus in flight reaches the cap. Watch the next run line.

## Links

- https://docs.stripe.com/api/billing/meter-event
- https://stripe.com/resources/more/usage-metering
- https://aider.chat/docs/git.html
- research-g0672.md
