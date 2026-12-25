# Research for G-0674c (session store facts, shard seconds, role line, cap meter)

## Purpose

Four last rows of the e2e31 ledger needed a design choice: the session store facts (Q-1342), measured shard seconds (G6, Q-1350), the role seat line (G7) and the cap meaning (F6, B14). Each choice is checked against outside sources found with `python3 -m deploy.websearch` and stored with `umwayi/research.py` `append` (items R-0001 to R-0005 in a temporary store, 2026-12-25, who `g0674c-researcher`). Rule: [the research rule](panel.md).

## Current state

| Row | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| Q-1342 | The slice process, which owns the store, counts its size and files and prints them with the real path (`sessionstore.facts`, `LINE_WHERE`). | https://manpages.debian.org/testing/restic/restic-stats.1.en.html | Confirms the two numbers: restic stats reports the unique files and their sizes. |
| Q-1342 | A shell as another user cannot list a 0700 folder of another owner, so a `find` with errors hidden reads 0. | https://www.linux.recipes/guides/fix-permission-denied-on-linux-common-causes-and-solutions/ | Confirms the mechanism in general. It is not proven on the live Volume (no Volume content was read). |
| Q-1342 | Copies of SQLite files stay `VACUUM INTO` (unchanged). | https://sqlite.org/lang_vacuum.html | Confirms. The output is a consistent snapshot of the original. |
| G6, Q-1350 | Shard seconds come from the reports of a finished run, then `balance`. | https://circleci.com/docs/guides/optimize/parallelism-faster-jobs/ | Confirms. Timing based splitting uses the timing data of the previous run. |
| G6, Q-1350 | A file with no measured time keeps its old number. | https://pypi.org/project/pytest-split/ | Partly confirms. pytest-split gives an unmeasured test the average. Here the old 7.0 stays for files no finished run has, and `assign-missing` already uses the average for a new file. |
| G7 | The seat line stays the table of drawn seats (`rolerotation.use_line`). | none new | No source needed: it is a pin of an existing line. |
| F6, B14 | The cap line splits measured and declared (`budget.cap_split_words`). | https://docs.datadoghq.com/account_management/billing/usage_metrics/ (see research-g0672.md) | Confirms the split. |

## Decisions log

- 2026-12-25 (G-0674c, Q-1342): the store path is `<store>/sessions`, on Modal `/vol/self/sessions`, as the test script read it. The code cannot tell why that read gave 0. The likely cause is the 0700 and 0600 modes the store writes, read from a project user shell. New: the restore prints `Session store: kept at PATH, N KB in M files.` from the owning process, so the next run shows the real figures.
- 2026-12-25 (G-0674c, G6): `tools/ci_shards.json` was rebalanced with the mean seconds of the 3.12 shard reports of main run 51788807092 and the 3.13 reports of PR run 51797642230 (14 reports, each about 0.3 MB). The g0660 to g0666d and g0667 files are measured. g0668 to g0673 are in no finished run and keep 7.0.
- 2026-12-25 (G-0674c, G7): `tests/test_g0674c_store.py` pins the role seat line. The rotation table of ten rows named by the guide is in no log and needs a run.
- 2026-12-25 (G-0674c, F6, B14): the cap line and `budget.metered` are pinned. The day cap check in `Driver.over_cap` still reads `spent` (measured plus declared plus in flight). Whether it should read `metered` is the owner's choice (a guard), so it is unchanged.

## Open questions

- Is the store unreadable to the project user because of the modes? The next run line settles it.
- After the next main run, repeat `ci_shards times` and `balance` to measure the g0668 to g0673 files.
- Should `over_cap` judge `metered`? Owner choice.
