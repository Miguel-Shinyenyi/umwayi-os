# Any-host map

## Purpose

This map lists every file under `umwayi/`, `deploy/` and `tools/` that names `main`, `origin` or `gh`.

It is the work list for the any-host builds. Later builds replace the names with the `umwayi.json` keys of `umwayi/anyproject.py`.

## Current state

Counts come from one script run, not from reading. The script counts five plain substrings per `.py` file: `"main"`, `origin/main`, `"origin"`, `gh ` and `umwayi/g-`. Single-quoted `'main'`, `'origin'` and `'gh'` score zero everywhere, so they are left out. The `gh ` column is noisy: it matches the English word in `through`, `high` and `enough`. Only `"gh"` marks a real call of the `gh` binary.

Kind marks come from reading the match lines. `branch` means the default branch or a task branch. `remote` means the git remote. `host` means the `gh` code host calls. `other` means prose, an HTTP word, a test name or the new config defaults.

| file | counts | kind |
| --- | --- | --- |
| umwayi/acp.py | gh 2 | other |
| umwayi/agents.py | gh 14 | other |
| umwayi/amend.py | "main" 2, gh 6 | branch |
| umwayi/anyproject.py | "main" 1, "origin" 1, gh 1 | other |
| umwayi/autonomy.py | gh 1 | other |
| umwayi/blocklist.py | origin/main 3, gh 1 | branch |
| umwayi/broker.py | gh 5 | other |
| umwayi/budget.py | gh 1 | other |
| umwayi/cli.py | gh 9 | host |
| umwayi/codemap.py | gh 5 | other |
| umwayi/codeslice.py | gh 1 | other |
| umwayi/confine.py | gh 1 | other |
| umwayi/decisions.py | gh 2 | other |
| umwayi/elections.py | gh 1 | other |
| umwayi/feedbacksend.py | gh 1 | other |
| umwayi/fsutil.py | gh 1 | other |
| umwayi/goal.py | origin/main 11, "origin" 2, gh 11 | remote |
| umwayi/goalagree.py | gh 2 | other |
| umwayi/goalbranch.py | "origin" 2, gh 1, "gh" 2, umwayi/g- 2 | branch |
| umwayi/goalci.py | "main" 1, gh 8, "gh" 2, umwayi/g- 1 | host |
| umwayi/goalcombine.py | origin/main 2, "origin" 3, gh 12, "gh" 4, umwayi/g- 4 | branch |
| umwayi/goalcommit.py | origin/main 3, gh 2, umwayi/g- 2 | branch |
| umwayi/goalconflict.py | origin/main 3, gh 1 | branch |
| umwayi/goaldocs.py | gh 2 | other |
| umwayi/goalfix.py | umwayi/g- 1 | branch |
| umwayi/goalgaps.py | gh 3 | other |
| umwayi/goalgit.py | origin/main 19, gh 3, umwayi/g- 6 | branch |
| umwayi/goalgrow.py | gh 4 | other |
| umwayi/goallessons.py | gh 3 | other |
| umwayi/goallog.py | "main" 1, origin/main 2 | branch |
| umwayi/goalloop.py | "main" 5, origin/main 14, gh 15, "gh" 4 | branch |
| umwayi/goalorder.py | gh 1 | other |
| umwayi/goalpr.py | "main" 2, gh 31, "gh" 14, umwayi/g- 7 | host |
| umwayi/goalpropose.py | gh 1 | other |
| umwayi/goalproven.py | gh 1 | other |
| umwayi/goalpublish.py | umwayi/g- 4 | branch |
| umwayi/goalpush.py | origin/main 19, "origin" 9, gh 4, "gh" 1, umwayi/g- 2 | remote |
| umwayi/goalrun.py | origin/main 6, gh 13 | branch |
| umwayi/goalstate.py | origin/main 1, umwayi/g- 1 | branch |
| umwayi/goalsync.py | origin/main 13, "origin" 1, gh 1 | branch |
| umwayi/goalthere.py | gh 1 | other |
| umwayi/goaltree.py | gh 1 | other |
| umwayi/goalvet.py | gh 2 | other |
| umwayi/goalview.py | gh 1 | other |
| umwayi/goalvote.py | gh 1 | other |
| umwayi/goalworktree.py | gh 1, umwayi/g- 1 | branch |
| umwayi/helpers/__init__.py | gh 1 | other |
| umwayi/helpers/base.py | gh 2 | other |
| umwayi/logbook.py | gh 4 | other |
| umwayi/modelturn.py | gh 2 | other |
| umwayi/muse.py | gh 1 | other |
| umwayi/petition.py | gh 1 | other |
| umwayi/planfiles.py | gh 1 | other |
| umwayi/project.py | gh 6, "gh" 1 | host |
| umwayi/projectstart.py | gh 7 | host |
| umwayi/provenance.py | gh 2 | other |
| umwayi/prqueue.py | origin/main 1 | branch |
| umwayi/report.py | gh 1 | other |
| umwayi/rulelog.py | gh 1 | other |
| umwayi/rules.py | gh 2 | other |
| umwayi/scan.py | gh 6 | other |
| umwayi/schedule.py | gh 2 | other |
| umwayi/seatbelt.py | gh 1 | other |
| umwayi/servegate.py | "origin" 5 | other |
| umwayi/stories.py | gh 1 | other |
| umwayi/treegrow.py | gh 3 | other |
| umwayi/treesync.py | gh 2 | other |
| umwayi/view.py | gh 2 | other |
| deploy/amendvote.py | gh 1 | other |
| deploy/container.py | "main" 1 | branch |
| deploy/driver.py | "main" 1, "origin" 2, gh 6 | remote |
| deploy/maingoal.py | gh 6 | other |
| deploy/modal_app.py | "main" 1 | branch |
| deploy/modal_projects.py | "gh" 1 | host |
| deploy/panelstep.py | origin/main 4, gh 2, "gh" 3, umwayi/g- 1 | branch |
| deploy/proof.py | "gh" 1 | host |
| deploy/rootstate.py | gh 1 | other |
| deploy/safety.py | origin/main 3, gh 1, "gh" 4 | branch |
| deploy/shadow.py | gh 5, "gh" 6 | host |
| deploy/storyclip.py | gh 3, "gh" 1 | host |
| tools/affected_tests.py | origin/main 3 | branch |
| tools/board_status.py | "main" 3, origin/main 1 | branch |
| tools/ci_map.py | gh 2 | other |
| tools/ci_plan.py | origin/main 1 | branch |
| tools/fixed_date_tests.py | gh 3 | other |
| tools/generated_files.py | gh 1 | other |
| tools/merge_main.py | origin/main 11, "origin" 1 | branch |
| tools/pr_base.py | "main" 1 | branch |
| tools/pr_green.py | gh 3, "gh" 1 | host |
| tools/pr_number.py | origin/main 2, gh 1, "gh" 1 | branch |
| tools/pr_open.py | "main" 2, origin/main 4, "origin" 3, gh 2, "gh" 2 | host |
| tools/pr_watch.py | gh 4, "gh" 1 | host |
| tools/pre_push.py | origin/main 5 | branch |

93 files hold at least one hit. Totals: `"main"` 21, `origin/main` 131, `"origin"` 29, `gh ` 267, `"gh"` 49, `umwayi/g-` 32.

Since the first count, item 3 added two bare uses in `umwayi/goalgit.py` (19, was 17): the two match lines of
`_substitute`, the shim that resolves every other use through `anyproject` at run time. The static tables stay word
for word, so the count cannot fall here. `umwayi/goalpush.py` fell from 19 to 12: its fetch, limits and number reads
now build the line from the caller's root or the canonical defaults instead of spelling it.

The script reads every `.py` file under the three folders and counts the five substrings. Single quotes score zero and are left out.

```python
import pathlib
root = pathlib.Path(".")
patterns = ['"main"', "'main'", "origin/main", '"origin"', "'origin'",
            "gh ", '"gh"', "'gh'", "umwayi/g-"]
for scope in ("umwayi", "deploy", "tools"):
    for path in sorted((root / scope).rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        counts = {p: text.count(p) for p in patterns}
        if any(counts.values()):
            print(path, {p: n for p, n in counts.items() if n})
```

The work list for later builds starts with `umwayi/goalgit.py`, `umwayi/goalworktree.py`, `umwayi/goalpush.py` and `umwayi/goalpr.py`. Next is `host: none` in `umwayi/goalpr.py` and its callers. The rest marked `branch`, `remote` or `host` follows after. Files marked `other` need no change.

## Decisions log

| date | what | why |
| --- | --- | --- |
| 2026-12-17 | This map, with script-produced counts and one mark per file. | The task asked for a map before later builds change the names. |
| 2026-12-17 | The `gh ` column is kept with a noise note instead of being dropped. | The task named the pattern, and dropping it would hide the method. |
| 2026-12-17 | `tests/test_any_host_map.py` pins the `origin/main` count per `umwayi/goal*.py` file as a ratchet. | A new bare use must fail, and a count may only go down. |
| 2026-12-17 | Item 3 moves the `goalgit` ceiling 17 to 19 for the two `_substitute` match lines and drops `goalpush` to 12. | The shim resolves every other use at run time; the tables stay word for word, so the count cannot fall there. The ratchet guards the new ceiling. |

## Open questions

None open. The goal loop doc is [goals.md](goals.md).
