# Research for G-0672 (p, r, o)

## Purpose

Three builder commits of 2026-12-25 were designed without stored research. This note checks each against outside sources, found with the free search tool (`python3 -m deploy.websearch`) and stored with `umwayi/research.py` `append` (items R-0001 to R-0009 in a temporary store, 2026-12-25, who `g0673t-researcher`). Rule: [the research rule](panel.md).

## Current state

| Commit | Topic | Sources (https) | Verdict |
| --- | --- | --- | --- |
| G-0672p | Unbuffered child output (`PYTHONUNBUFFERED=1` in `deploy/driver.py`) | https://stackoverflow.com/questions/37123805/unbuffered-python-subrocess-pipe | Confirms. A Python child set to a non-empty `PYTHONUNBUFFERED` is read on time by its parent. |
| G-0672p | Quiet repeated lines with a total | https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands and https://www.mdmhost.com/guides/journald-rate-limit-suppressed-messages-fix | Confirms. GitHub Actions folds output into groups. journald writes one `Suppressed N messages` line for a chatty service. |
| G-0672p | Bounded parallel probes (`SIGNIN_PROBE_THREADS = 4`) | https://wakemetrics.com/blog/api-health-check-timeout-best-practices | Confirms. Probes need a bounded timeout and a bound on how many run at once. |
| G-0672r | A tester runs one named command (`--allow-tool=shell(CMD)`, `--deny-tool=write`) | https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/allowing-tools and https://agentatlas.dev/guides/github-copilot-cli-permissions/ | Confirms. `shell(git commit)` allows that command, `shell(git:*)` allows a prefix, `--deny-tool` beats `--allow-tool`. The builder's plain pattern has no `:*`, so it is the exact form. |
| G-0672r | Exit nonzero with no output marks a judge as not ready | none found | Not confirmed and not contradicted. No outside source names this rule. It stays as a local rule. |
| G-0672o | Topological build order, a cycle holds nothing | https://en.wikipedia.org/wiki/Topological_sorting and https://www.geeksforgeeks.org/dsa/topological-sorting/ | Confirms. An order exists only without a cycle, and Kahn's method finds a cycle when nodes remain. |
| G-0672o | Billing meter that splits measured and declared use | https://docs.datadoghq.com/account_management/billing/usage_metrics/ | Confirms the split. Datadog keeps estimated usage apart from billed usage and says the two differ by 10 to 20 percent. |

No contradiction was found, so no code was changed for Job 1.

## Decisions log

- 2026-12-25 (G-0673t): the three commits stand as built. The only open item is the readiness mark on a silent nonzero exit (no source).
- 2026-12-25 (G-0673t): a search for the Kubernetes exec probe rule returned nothing, so no claim is made from it.

## Open questions

- Find an outside source for a readiness mark from a silent nonzero exit, or keep it as a local rule.
- The store lives in a temporary folder. Copy the items into a project research store when a run needs them.
