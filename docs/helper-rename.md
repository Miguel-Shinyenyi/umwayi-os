# Renaming the helpers by their CLI

## Purpose

The owner asked on 2026-12-18 that each helper carry the name of its CLI: a Claude Code helper has `claude` in its name, a Muse helper `muse`, an OpenCode helper `opencode`. The live `agents.yaml` still uses names with a `u-` prefix, and the three Claude Code agents do not say `claude` at all.

A rename must not break what already names the old agent: goal files, queue rows, votes, rules and the environment of the driver. The logbook is a hash chain, so its old rows keep the old names and are never edited. This page says how the rename is made safe, and gives the exact edits of the live root in the order that cannot break a run. It follows the design of Linux, which keeps a stable identity and lets a name change (`usermod -l`): here the agent's `name` is the new label and `aliases` hold the old ones.

## Current state

The code (G-0321, `umwayi/agents.py`) takes an optional key `aliases` on an agent: one to four old names, each of the shape of a name. `agents.find` and `agents.canonical` resolve an alias to its agent. These readers of old names resolve it: the goal run (`agent_of`), the plan run, the fix builder rotation, the guide rotation of `goalloop`, and `enforce set --agent`. A rule list that names only the old name, only the new name or both keeps matching. A run requested by an old name is recorded and ruled on under the new name.

What the rename changes in the live root, nine agents:

| Old name | New name | Command |
| --- | --- | --- |
| `u-guide` | `claude-guide` | claude |
| `u-guide2` | `claude-guide2` | claude |
| `u-builder` | `claude-builder` | claude |
| `u-tester` | `claude-tester` | claude |
| `u-muse` | `muse` | muse |
| `u-muse2` | `muse2` | muse |
| `u-muse-build` | `muse-build` | muse |
| `u-opencode` | `opencode` | opencode |
| `u-opencode-build` | `opencode-build` | opencode |

Where the old names stand now, by a read only count of names:

- `agents.yaml`: the nine `name:` lines.
- `rules.yaml`: two rules, `goal-agents-run` and `goal-agents-start`, each with a `text:` line and an `agent:` list that name eight of the agents (not `u-guide`).
- `units.yaml`, `autonomy.yaml`, `guidance.yaml`, `credits.yaml` and `jobs.yaml`: no line names a helper.
- Outside the files: the environment variables `UMWAYI_GUIDES` (agent names with commas between them) and `UMWAYI_PANEL_AGENT` name agents, and so may a script or a `projects.json` entry (`guides`, `panel`, `builders`, `testers`). The owner checks these by hand. An alias also resolves there, but a name in a list is only found if the list is read through `find`.
- Existing goal files and queue rows in the live root keep the old names. They run through the alias.

The order of the owner's edits (the rename is made only after the code of G-0321 is merged and deployed to the live root, because an older code does not know the key `aliases` and would refuse the file):

1. Take a backup: copy `agents.yaml` and `rules.yaml` to a dated file outside the root.
2. `agents.yaml`: for each row of the table, change `name:` to the new name and add an `aliases:` line with the old name in the same agent, for example:

```
  - name: claude-builder
    aliases: [u-builder]
    platform: claude-code
```

3. Run `python3 -m umwayi agent validate` and then `python3 -m umwayi agent list`. Both must say valid and show the new names. Stop here if they do not.
4. `rules.yaml`: in the two rules `goal-agents-run` and `goal-agents-start`, replace the `agent:` list with the new names followed by the old ones, so that both match for one release:

```
agent: [claude-guide, claude-guide2, claude-builder, claude-tester, muse, muse2, opencode, muse-build, opencode-build, u-guide, u-guide2, u-builder, u-tester, u-muse, u-muse2, u-opencode, u-muse-build, u-opencode-build]
```

   `claude-guide` and `u-guide` are in the list on purpose. The first goal the driver starts on Modal (`deploy/boot.py`, `pick_guide`) takes the first `claude-code` agent of `agents.yaml` as its guide, which is `u-guide` today and `claude-guide` after the rename. Neither name was in the `goal-agents-start` list, so the planning run of the first Modal goal, G-0001 on 2026-12-19, ended with `rules_said_ask` and nothing was planned.

   The `text:` lines of the two rules list the same eight names in words, now ten with the guide. Change them to the new names and add "(the old names with the u- prefix still match)". Run `python3 -m umwayi rules validate` if it exists (else the rule check of `umwayi agent check NAME`).
5. Run `python3 -m umwayi agent check claude-builder` and the same for one agent of each CLI. They must be gated as before.
6. After one release with no goal naming an old name, remove the old names from the two `agent:` lists. The `aliases:` lines stay as long as any goal file, queue row or environment names an old name.

Rollback: restore the two backup files. The code accepts a file with or without `aliases`.

## Decisions log

- 2026-12-18: the owner said yes to the rename with an alias table for the old names (queue row Q-0877).
- 2026-12-18: the logbook, queue rows and goal files are never rewritten. The code resolves an old name, as Linux keeps the uid when a user is renamed.
- 2026-12-18: the rename is made in the live root only after this code is merged, so the file with `aliases` is never read by code that refuses the key.

## Open questions

- A running goal reads its agent names when it starts a step, so the rename is best made when no goal is running. Do you want the rename made at a quiet moment, or at once?
- `u-guide` is in no rule list today, so a goal that names it is not ruled on by `goal-agents-run`. Do you want `claude-guide` added to the lists?
- `UMWAYI_GUIDES`, `UMWAYI_PANEL_AGENT` and the `projects.json` lists name agents. Does the owner set any of them to an old name, here or on Modal?
