# umwayi-os

An AI operating system for one person and their AI helpers.

It keeps memory, enforces rules before an AI helper acts, tracks a queue of tasks and decisions, archives moved text with a fingerprint, and writes a logbook of every change. It is built in layers, and each layer works alone and is tested before the next starts.

Start with [PROJECT.md](PROJECT.md): what to read first, and where everything is.

## Status

| part | state | doc |
| --- | --- | --- |
| Layers 1 to 8 (memory, rules, queue, archive, logbook, automation, helpers, workflows) | built | [architecture](docs/architecture.md) |
| Layer 9 adapters (Claude Code, Kiro, stdin and stdout) and the OpenCode plugin (layer 10 part 8) | built | [adapters](docs/adapters.md) |
| Layer 10 front door for agents | built, with Claude Code, Kiro (paused by the owner) and OpenCode (part 8: a chat and, since W9.13, a run for a goal role; tested with a fake `opencode acp` and the 10.51 check; no real goal run with an OpenCode role); the owner's real runs (10.21, 10.31, and 10.51 for OpenCode) not done | [agent front door](docs/agent-front-door.md) |
| Layer 11 scheduled runs | built; the owner's real check (11.6) not done | [scheduled runs](docs/scheduled-runs.md) |
| Logbook crash safety and hash chain | built | [logbook](docs/logbook.md) |
| Budget governor | built; the owner's capture (B.10) not done | [budget governor](docs/budget-governor.md) |
| Whole-system test (S.1) | built | [testing](docs/testing.md) |
| Layer 12 web interface (the view) | `umwayi view snapshot` built (UI.2, PR 41); the Kenyan highlands scene and home page with List and Standard tiers built (UI.1 and UI.1b, PR 39, merged); the shared scene module and the public site in `site/` with List and Standard built (UI.6, its own pull request); UI.3 (the page reads the snapshot, live view and site) built (its own pull request); the owner checks panel built (UI.4, its own pull request); UI.5 half done (the docs, access, contrast and fault map in its first slice; the scan, the scene polish and the owner's check wait); High, tier 3, on the public site built (UI.7, its own pull request) | [interface](docs/interface.md) |
| Security scan (S.2) | done 2026-11-10; Python 3.10 end of life, for the owner to decide | [security](docs/security.md), [scan record](docs/SECURITY-SCAN.md) |
| Layer 13 correction and graded autonomy | all five slices built (elections, reversal, courts and the rules change log, honest tension, graded autonomy off by default) | [corrections](docs/corrections.md), [autonomy](docs/autonomy.md) |
| Local backend (W6), `umwayi serve` | W6.1 to W6.6 built Nov 12 (the gate, the token, the server, the pipeline and the first routes) and the page client (W6.9); the docs, scenarios and planted-fault pass are W6.10; the browser pass is the owner's and was not run; the chat and intake routes are not built | [serve](docs/serve.md) |
| Goal orchestration (W9), `umwayi goal` | built: start, show, approve, run, status, report, the failed-task report, proposed budgets, a worktree for each task, the scope check after a run and while it runs (checked, not enforced), and the docs builder. Tested with fake helpers, and one small real Claude Code goal run end to end on 2026-11-22 (the first two real goals failed on two supervisor faults, since fixed); no real goal with an OpenCode or Kiro role; cooperative today, enforced where built | [goals](docs/goals.md) |

Every pull request and its test count: [docs/status-log.md](docs/status-log.md). The schedule to Dec 3: [docs/schedule.md](docs/schedule.md).

## What this is and is not

umwayi-os is a governing layer for AI coding agents: a Python package and the `umwayi` command line that decide what an agent may do (Yes, No or Ask me first), record each decision in a tamper-evident logbook, cap spend with a budget, run a goal as supervised tasks in separate git worktrees, and stop everything with a kill switch, all on your own machine. It is not a full operating system, not a model or an agent, not a sandbox (enforcement is cooperative: a process that never asks is not checked), not a security product, and not a hosted service. It is early and experimental. The full page: [What it is and is not](docs/what-it-is.md).

Enforcement is cooperative today and enforced where built. The design for making enforcement the default, with a switch back to cooperative for the owner, is in [the W78 design note](docs/enforced-default-design.md) (W78, step 1A built: the setting and `umwayi enforce check`, nothing enforced yet).

## Install and test

Python 3.10 or newer, no third party packages.

```
pip install -e .          # optional, gives the `umwayi` command
python -m unittest discover -s tests -t .
```

Without installing, use `python -m umwayi` from the repo root.

New here? Start with the [tester quickstart](docs/quickstart.md): install, a first safe run on a scratch folder, the kill switch and the defaults.

## Exit codes

- 0: Yes, or done.
- 1: refused, something was checked and found wrong, nothing was changed (never from `agent`, `schedule` or `budget`).
- 2: No, or an unexpected error (a crash is treated like No, never like Yes).
- 3: Ask me first. 64: a usage or config error.
- The full table and which command gives which: [docs/exit-codes.md](docs/exit-codes.md).

## Layers

| layer | what it does | doc |
| --- | --- | --- |
| 1 memory | one context bundle for an AI helper, private paths left out | [memory.md](docs/memory.md) |
| 2 rules | Yes, No or Ask me first before any action | [rules.md](docs/rules.md) |
| 3 queue | tasks and decisions in `queue.md` | [queue.md](docs/queue.md) |
| 4 archive | moved text with a fingerprint | [archive.md](docs/archive.md) |
| 5 logbook | the append only record, crash safety, the hash chain | [logbook.md](docs/logbook.md) |
| 6 automation | jobs, the progress report, publish a draft | [automation.md](docs/automation.md) |
| 7 AI helpers | Steward and the social helper, drafts only | [helpers.md](docs/helpers.md) |
| 8 workflows | steps in order, the kill switch, one run at a time | [workflows.md](docs/workflows.md) |
| 9 adapters | hooks for Claude Code, Kiro and any stdin and stdout tool, and the OpenCode plugin | [adapters.md](docs/adapters.md) |
| 10 front door | `umwayi agent`: check, run, chat, login | [agent-front-door.md](docs/agent-front-door.md) |
| 11 scheduled runs | systemd user timers for jobs and workflows | [scheduled-runs.md](docs/scheduled-runs.md) |
| budget governor | a budget per run and per day, the telemetry receiver | [budget-governor.md](docs/budget-governor.md) |
| feedback channel | the folder the guide and the builder both write and read: the entry format and the rules; `umwayi feedback inbox` and `ack` read and acknowledge it (read only, one logbook line) | [feedback-channel.md](docs/feedback-channel.md) |
| bypass resistance | design note and a planted-bypass test of the six paths from inside a confined run (the kernel parts run where Landlock exists, today the CI runner); the network path is open and said so | [bypass-resistance-design.md](docs/bypass-resistance-design.md) |
| stories in the GUI | design note and four story files; `umwayi stories list` and `export` (read only) print them for a page; `python -m tools.story_video ID` writes the script of a concept video from one; no panel yet | [stories-in-the-gui.md](docs/stories-in-the-gui.md) |
| PR queue | built, read only: `pr-queue.md`, `umwayi pr queue list` and `next` (what to push, or to wait, and when the queue is low; `next --check` exits 3 when the queue is low and a free task is pending); not built: `add`, the conflict table and the watch | [pr-queue-design.md](docs/pr-queue-design.md) |
| 12 view | a calm, realistic 3D scene of eleven natural features and the home page, that will show counts from a read only snapshot (the snapshot command, the scene, the home page and the public site are built) | [interface.md](docs/interface.md) |
| environment | every `UMWAYI_` environment name the code reads, who sets it and its default (a test keeps the list whole) | [environment.md](docs/environment.md) |

How they fit together: [docs/architecture.md](docs/architecture.md). Requirements, design and tasks: `.kiro/specs/umwayi-os/`. Product rules: `.kiro/steering/product.md`.

## Security and known limits

- What umwayi protects, what it only makes visible, and how it is checked: [docs/security.md](docs/security.md). The dated scan, its tools and findings: [docs/SECURITY-SCAN.md](docs/SECURITY-SCAN.md).
- Every limit that is known and not fixed, numbered: [docs/KNOWN-LIMITS.md](docs/KNOWN-LIMITS.md).
- Tried umwayi and something went wrong, or you have a thought: [docs/feedback.md](docs/feedback.md) (how to report it, and what to leave out).
- Writing an article or making a video about umwayi: the [story guide](docs/story-guide.md) ties every claim to a command you can run.

## Contributing

- One branch and one pull request per task; nothing is pushed to `main` directly.
- Tests first, as real child processes; the full suite passes on Python 3.10 to 3.13 before a merge.
- A behaviour change and its doc update ship in the same pull request: [docs/DOCS_MAINTENANCE.md](docs/DOCS_MAINTENANCE.md).
- Standard library only in `umwayi/`; no em dashes in docs.

## Licence

See [LICENSE](LICENSE). What umwayi-os uses from other people, and that it ships and hosts no model: [third-party.md](docs/third-party.md).
