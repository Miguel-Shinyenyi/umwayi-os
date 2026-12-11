# The panel: one builds, two judge

## Purpose

The owner asked (2026-12-11, plan part B, queue row Q-0080) for a panel of three AI helpers: one builds, the other two judge, the roles are drawn at random, and only a split or an error reaches the owner. This page says what is built, what it may never decide, and what is not proven. Nothing here merges or approves anything today.

## Current state

### What is built

- `umwayi/panel.py`: the rules of the panel as pure functions. It starts no process and names no merge command.
- `deploy/shadow.py`: shadow mode. The owner runs it later with real helpers; the judges vote and nothing is merged.
- `tests/test_panel.py`: made up judge answers only. No real helper was run.

### The protocol

1. **The draw.** `panel.draw(seed, three names, task)` gives one builder and two judges. The same seed gives the same roles, the order of the names changes nothing, and the builder is never a judge. `panel.role_entry` is the logbook entry (source `umwayi panel`) with the seed, the builder and the judges, written before the task starts.
2. **A verdict.** A judge ends with one line: `UMWAYI-VERDICT NONCE {"verdict": "accept" or "reject", "codes": [...], "line": "..."}`. The codes are a fixed list. An accept has exactly the code `ok`. Anything else (no line, two lines, another nonce, an unknown code, a long line) is no verdict, and no verdict is never an accept.
3. **The vote.** Both accept: `merge`. Both reject: `fix`, a fix try for the builder with both judges' codes (the cap of three tries holds). A split: one more round in which each judge sees the other's codes, then `owner`.
4. **What no vote waives** (`panel.merge_problem`): CI green, no conflict, the task's checks passed, the logbook chain whole, three different agents. Each must be exactly true.
5. **The gate.** `panel.ask_merge` asks the rules about the action type `goal_merge` with the pull request's class (`docs`, `tests` or `code`) and writes one logbook entry. With no Yes rule of the owner the answer is Ask me first.
6. **Plans and Ask me first answers** use the same vote (`panel.decide_plan`): approve, refuse, one more round, or the owner.

### Never delegated

`panel.never_delegated` reads the changed paths of a pull request. One hit sends the pull request to the owner, whatever the judges say, and it is looked at before the vote:

- `rules.yaml`, `autonomy.yaml`, `guidance.yaml`, `units.yaml`, `agents.yaml`, `credits.yaml`, `jobs.yaml`, and any other rules file;
- every file of the guard list (`umwayi/watched.py`): the mode file, the steering folder, `tools/`;
- workflows (`.github/`), the spec (`.kiro/specs/`), anything under `.umwayi/`;
- the modules that guard: `watched`, `guidance`, `rules`, `kill`, `enforce`, `confine`, `scope`, `autonomy`, `panel`; the budget modules;
- the safety files of `deploy/`: the push scan, the container steps, the Modal apps, the projects file;
- anything that looks like a secret (`.env`, a key file, a name with secret, token or credential);
- a path that is not a plain relative path;
- these actions, by name: a budget or spend cap raise, a secret change, the enforced flag, anything that publishes or submits outside the repo.

A file of the owner's employer is not on this list as a path, because its name must not be written here. The push scan's blocklist refuses it.

### Shadow mode

`python3 -m deploy.shadow judge ROOT NUMBER --builder NAME --panel A B C` asks GitHub (read only) for the pull request's files, state and checks, takes the two names that are not the builder as judges, runs each once through `umwayi agent run`, and writes one row to `panel-shadow.jsonl`: what the panel would have done next to whether the owner merged. `python3 -m deploy.shadow report` prints, per class, how many rows match. A class can be turned on only after 20 pull requests of that class where every row matches and none that the panel would have merged needed a fix afterwards. Turning it on is the owner's Yes rule.

A pull request that goes to the owner for a reason outside the vote (the never list, a failed condition) sends one message over ntfy.

### Not built, not proven

- **No merge step.** Nothing calls a merge command. When a class is turned on, the step that merges is a separate change with its own owner stop.
- **No real judge run.** OpenCode has no `agent run` that was verified, Muse's gate was not confirmed, and a read only judge run of any of the three is not proven.
- **The veto window** (30 minutes for the owner to say stop after two accepts) is a number in `panel.py` and a rule on this page; nothing waits yet because nothing merges.
- **The draw is not wired into `goal approve`.** Roles are still named by the owner at approval.
- **Shared blind spots.** Two judges that agree are not proof. Shadow mode is how that is measured before anything is turned on.

## Decisions log

- 2026-12-11 (owner, Q-0080): build the panel. `goal_merge` stays Ask me first until the owner writes a Yes rule per class, and only after 20 matching pull requests in shadow mode.
- 2026-12-11 (this page): the rules are pure functions in `umwayi/panel.py`; the harness that runs judges is outside the package, in `deploy/shadow.py`; no merge command is written anywhere.

## Open questions

- **Q-p1.** Which three agent names form the panel, and which of them may build? Recommendation: decide after each has one recorded read only judge run.
- **Q-p2.** Is the veto window kept after the first 20 merges of a class? Recommendation: keep it for `code`, drop it for `docs` and `tests`.
