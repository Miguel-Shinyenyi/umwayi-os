# Starting Muse through umwayi: the touch points and the order (M2 part 2)

## Purpose

`umwayi/muse.py` builds the command line and the checks of a Muse run. This note says how that run is started through `umwayi/agents.py`, which has about
two dozen branches for the platforms it knows, so the change was made as a few small pull requests and not one large one. The current hook and read
only behavior is described in [the trust note](muse-trust-and-hook.md).

## Current state

A Muse run goes through these places of `umwayi/agents.py`:

- **`PLATFORMS`** has a `muse` row: `command` `muse`, transport `cli`, the hook script `adapters/stdio/hook.py`, no minimum version.
- **`build_argv`** calls `muse.exec_argv`: `muse exec` with the prompt as the last argument. Every run starts read only (`--disable-shell
  --disable-write --disable-web-tools`) unless the agent has `writes: true`. Then it starts with `--trust-workspace --disable-web-tools`. A chat, a
  login, `--model` and `--effort` are refused. `--yolo` and `--disable-sandbox` are never built.
- **`agent check`** of a Muse agent checks the command and the version and shows the key variable names (names only). It asks for no
  `.muse/hooks.json`. For an agent with `writes: true` it also checks that the gate hook script of umwayi is a regular file. It does not check the
  sign-in.
- **Before a run** the gates check the owner's `public: true` mark, the acceptance of the provider `muse` and the stop line. For an agent with
  `writes: true` umwayi then writes `.muse/hooks.json` into the run folder itself.
- **The environment** is umwayi's own, minus the Muse and Meta key variables and the other credential names that umwayi drops.
- **The budget**: umwayi reads no cost of a Muse run, so a worst case is booked.
- **`_start`** is the one place a process is made, so a Muse run adds no process start to the guard test `tests/agents/test_agents_gate.py`.

### The order of the pull requests

1. **A row and the checks, starting nothing.** The `muse` row in `PLATFORMS`, the agents.yaml check and `agent check` for a Muse agent.
2. **The start, tested with a fake `muse` script.** The run goes through `_start` with the key variables removed and the worst case booked.
3. **The gates before a run.** The public mark, the acceptance and the stop line.
4. **The real check**, with the owner's yes: see [the real check note](muse-real-check.md).

The label of a Muse run stays cooperative, plus Muse's own sandbox.

## Decisions log

- 2026-11-25 (this note): four small steps in the order above; the start goes through `_start`, so no new process start and no new entry in the guard test
  of process starts.
- 2026-11-25 (G-0046, earlier): the `public: true` mark is a key on the `muse` provider in `units.yaml`, written by the owner.

- 2026-11-25 (step 2 built): a run is `muse exec` with the prompt as the LAST argument (Q-m1, as recommended), the step cap is the agent's `max_turns` (a Muse agent without one is not started, `step_cap_missing`), the child environment is the whole environment minus the Muse and Meta key variables (names only are logged), and a chat, a login, `--model` and `--effort` are refused. `--yolo` and `--disable-sandbox` stay out of `FORBIDDEN_FLAGS` for now: `muse.exec_argv` never builds them and nine tests loop over that tuple.
- 2026-11-25 (step 3 built, G-0079): before anything is reserved or started, a Muse run passes three gates in this order: the owner's `public: true` mark of `units.yaml` (the same key as the OpenCode free route, `private_repo_named`, exit 2), the acceptance of the provider `muse` (`provider_unknown` or `no_acceptance`, Ask me first, exit 3), and the stop line with the reading of `credits.yaml` (`credits_low`, exit 2; a missing reading, or one dated in the future, is `use_unknown`, exit 3). The key is NOT on the muse provider as G-0046 first said: the owner's merge word of 261 made it one top level key for both routes.
- 2026-12-12 (the owner): the credit reading is a weekly notice that only informs. A reading that is a week old or more is told to the owner once a week (`deploy/notify.py`, `credit_notes`) and shown as due in `umwayi budget status`; the old figure is still used and no run stops by its age. Before this a reading older than two days stopped every Muse run with Ask me first. Building stops when the credits end: a panel run of Muse that fails and whose event stream names the credits (`muse.no_credits`) writes the day down (`.umwayi/muse-no-credits`), every Muse run is then refused that day (`no_credits`, exit 2), and the owner is told that no usage credits are left. A new reading in `credits.yaml`, or a new day, tries again. Limits: the stop line of 5 percent acts only on the figure of the last reading, so with an old reading it no longer keeps a run from starting near the end of the free credits; whether Muse then refuses the run or charges the saved card is the provider's behaviour and was not checked. The words Muse Code prints when the credits end were not seen for real, and only a panel run is read for them, not a builder's run.
- 2026-12-15 (G-0210): the same panel run also keeps the words of the event that named the credits, in `.umwayi/muse-no-credits-words` (`muse.keep_no_credits_words`): at most 600 characters, without the text of a run started event, and only the first capture. Nothing is written when `.umwayi` is missing or is a link. The phrases of `muse.no_credits` are still guesses. Once one real answer is kept, its real words are pinned in a test in `tests/test_muse_route.py`.
- 2026-11-25 (the owner said yes to the real check, G-0085): step 4, the real check, is planned in [the real check note](muse-real-check.md); nothing has been run.
- 2026-11-26 (the real run showed the hook did not load in an untrusted workspace): the trust and hook finding, with three options and a recommendation, is in [the trust note](muse-trust-and-hook.md); nothing is built.

## Open questions

- **Q-m1.** How does the prompt reach `muse exec`: as an argument, or from a file in a private folder (`--prompt-file`)? An argument is visible to other
  processes of the same user; a file needs a temporary folder, which the guard test of `agents.py` counts. Recommendation: the argument, as for
  Claude Code, in step 2 with the fake, and revisit it in step 4 when a real run shows whether `--prompt-file` is worth a folder.
- **Q-m2.** Does a Muse agent need `confine: true` before it may run? Recommendation: no, not in step 2: Muse brings its own sandbox, and umwayi's confinement
  is Landlock or Seatbelt for Claude Code; say so in the label and decide after step 4.
