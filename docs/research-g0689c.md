# Research G-0689c: the module talk for a person at the terminal

## Purpose

Q-1375. Owner flow, step 2: a person and the panel agree a main goal in a chat; the panel then breaks the main goal into modules the same way (research, suggest, agree with the person); modules are built core up and become goals. Before this change only the shadow mode stand-in wrote the module list. The new command is `python3 -m deploy.maingoal modules ROOT --guide NAME [--replace]` (`deploy/modulechat.py`). Check: `tests/test_g0689c_modulechat.py`. Owner stop: yes (a new command that writes `main-goal.md`).

## Current state

- A person could run `python3 -m deploy.maingoal ROOT --talk DRAFT --panel A,B,C` (`deploy/maingoal.py` `talk`): three views on a whole draft and `agree`. The person writes the modules by hand in the draft. The web chat (`deploy/chatwire.py`) walks the main goal, not the modules. `umwayi goal start` splits one goal into packets, not a main goal into modules.
- The stand-in (`deploy/maingoal.py` `_Standin.revise`) asks the guide to rewrite the whole draft with modules as headings, core first, and types `agree` itself. `standin_talk` never rewrites a `main-goal.md` that is there.
- The order that counts is `maingoal.module_order` (the `Depends on:` lines and Python imports). `advance_module` follows it and writes the backup first, reads it back, then `atomic_write`.
- The core `umwayi/` starts no helper, so the command lives in `deploy/`, reached through `deploy.maingoal` like `grow` and `keep`. `umwayi/cli.py` and the ui command map are not touched.

## Decisions log

- One suggestion at a time, the person answers each (`agree`, `edit NAME | line`, `no REASON`, a remark, `done`, `stop`), then one final `agree` on the list in build order. Source: Aider and Claude Code plan mode both propose a plan and wait for the user's approval before any edit: https://aider.chat/docs/usage/modes.html and https://academy.claude.com/courses/ai-native-sdlc-playbook/plan-mode
- The guide prompt asks for modules around one part that can be built and checked alone, each resting only on modules already agreed (core up). Source: Parnas, decompose by design decisions, not by steps: https://www.cse.sc.edu/~mgv/csce590f20/ParnasCriteria.pdf
- Every suggestion needs a `Sources:` line of stored research (`research.ask_checked`, one re-ask). Two unreadable answers in a row end the talk with nothing written. The bounds are `MAX_MODULES` 12 and `MAX_ASKS` 30.
- The list is written through the same shape as the stand-in: fixed parts kept, modules as `## NAME` headings with a `Depends on:` line, `## Current module` set to the first of `module_order`. The file is written like `advance_module`: backup in `.umwayi/backup/<stamp>-main-goal.md`, read back, equal, then `atomic_write`; old backups pruned by the same function. A goal tree of the old modules, or modules already in the file without `--replace`, refuse before any guide runs.
- No person, no talk: without a terminal (`tty`) it prints one line and starts nothing. Nothing answers for the person; shadow mode keeps its stand-in unchanged.

## Open questions

- Should the stand-in (shadow mode) later use the same one-at-a-time guide steps, with the panel as the person? Not done: it works today and the owner said shadow mode stays as it is.
- The command writes the file without three panel views (`talk` does that for a whole draft). Say if the module list should also go through a panel verdict.
- `--replace` keeps no goal tree. A person with a tree must move it first. Say if the command should call the `advance_module` tree backup instead.
