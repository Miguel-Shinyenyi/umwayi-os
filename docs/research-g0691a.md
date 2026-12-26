# Research behind G-0691a (public root data rule and the bound of free tries)

## Purpose

Two asks of the guide's row G-0397 (PR 570 review). Ask 2: show the code that decides a root is public, and prove that a root without `public: true`, a root absorbed from the owner's other projects and any path that touches Global Link+ or other private data never gets the lifted data rule, and that unknown helpers still fail closed. The guide treats the hub and umwayi-os as the only public roots. Ask 3: prove with one test that a builder that exits 0 with no change on every try ends at a bounded number of runs and a bounded UU spend per task.

## Current state

### Ask 2: where a root becomes public

- Before this change the only decider was the mark. `umwayi/datarule.py:30` returns True for every known agent when `units.load(root).public` is true. The mark is parsed from the root's own `units.yaml` (`umwayi/units.py:645`). Each root has its own `units.yaml`; nothing inherits a mark from another root.
- The gap: a mark can be COPIED. `deploy/seed.py:44` (`REPLACE_TRACKED = ("rules.yaml", "units.yaml")`) replaces a project's `units.yaml` with the owner's staged file. If the staged file is the public one (`units.yaml` of this repo has `public: true`), a private project root would load as public. An absorbed project (`deploy/absorb.py`, which builds on `codemap.build`, which needs `git ls-files`) is always a git work tree with its own `origin`.
- The fix is one small module, `umwayi/publicroot.py`, and one hook at the end of `units.load` (`umwayi/units.py:669`). The hook is in `units.load`, not in `datarule`, so every reader of `.public` gets the same answer: the data rule, the free OpenCode route and Muse (`agents.py`, `muse.py`), `goalgrow`, `growtools`, `deploy/maingoal.py`. The rule (`umwayi/publicroot.py:78` `may_be_public`):
  1. a root path with a part that names Global Link+ (any spelling: `Global Link+`, `global-link`, `GlobalLink`, `global_link`) or `confidential` is never public (`PRIVATE_PATH`, line 24);
  2. a root that is a git work tree is public only when its `origin` url, normalised to `host/owner/name` (credentials, `.git` and case removed; scp style and `ssh://` handled), is in the fixed list `PUBLIC_REPOS` (line 21): `github.com/miguel-shinyenyi/umwayi-os` and `github.com/miguel-shinyenyi/umwayi`. No origin, an unreadable config or any other origin gives False. A linked work tree reads the config of its common folder through `commondir`;
  3. a root with no `.git` keeps the owner's mark (see KNOWN-LIMITS below).
- The mark stays the owner's hand written key. Code still never writes it. The list is code, so a new public root is a code change that goes through review.
- Unchanged and pinned again: an unknown helper, a missing root and an unreadable `agents.yaml` return False in every root (`umwayi/datarule.py:38`).

### Ask 3: the arithmetic of the bound

One task, builder exits 0 with no change on every try. Counters (`umwayi/goalrun.py:5732` `NO_CHANGE_FREE = 3`, `:5735` `SATISFIED_FREE = 2`, `umwayi/goalfix.py:34` `MAX_TRIES = 3`):

- The first build is 1 builder run. It is not a fix try.
- A fix try whose builder ends `no_commit` is free while the task's log holds fewer than 3 `no_change_free` events (`umwayi/goalrun.py:6436`). 3 free tries.
- A fix try that ends `already_done` is free while fewer than 2 such moves are in the log (`umwayi/goalrun.py:6447`). 2 free tries.
- Every other failed try is counted. The third counted failed try ends the task as `needs owner (fix_cap)` and the loop starts nothing more (`tests/goal/test_fix_try_runner.py` `test_a_task_at_the_cap_is_refused_and_starts_nothing`).
- None of these tries starts a tester: scope check fails first, so one builder run per try.

Worst case (both free counters used, then the cap): 1 + 3 + 2 + 3 = 9 builder runs. In the test the builder ends `no_commit` each time, so the exact count is 1 + 3 + 3 = 7 runs. UU: each run books its settle. With the test's 5 UU per builder run, the bound is the first build (2 + 1 UU) plus 8 fix runs of 5 UU = 43 UU; the test books 3 + 6 x 5 = 33 UU. In a real root the same arithmetic gives `9 x per_run` plus the tester of the first build; at the 600 UU per run of open mode that is 5400 UU plus the first tester, inside the 6594 UU figure of the capped line only for one allowance (a panel renewal gives the tries again: see Open questions).

## Decisions log

- 2026-12-26: the public decision sits in `units.load`, not in `datarule`, so the free route gates (`agents.py:3229`, `muse.py:551`) cannot be lifted by a copied file while the data rule is held. Proven system: deny by default and check the authority of the caller, not a claim it carries; https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html (Deny by Default). The mark is the claim; the git remote of the root is the authority.
- 2026-12-26: the remote is read from `.git/config` by parsing, never by running git (`umwayi/` starts no process in this module). The linked work tree rule follows git's own layout, https://git-scm.com/docs/gitrepository-layout (`commondir`, `gitdir`).
- 2026-12-26: a root with a `.git` but no `origin` is refused. A new local project with no remote cannot be proven public. The owner can push it to a listed repo or the list can be extended in code.
- 2026-12-26: the hard coded list is two repos. The guide's reading is that the hub and umwayi-os are the only public roots. The units.yaml doc comment (`umwayi/units.py:68`) still says the mark is "never inferred": the remote is only a second condition, never a source of the mark.
- 2026-12-26: Ask 3 uses the real supervisor fixtures (`tests/goal/runsupport.py`, `run_fix_try`, real git, real child processes through the spawn double) and reads the booked UU from the ledger (`budget.day_totals`). A second test patches `NO_CHANGE_FREE` to 50 and shows the same builder is still running after the bound, so the assertion fails when a free counter stops being bounded.
- Not run: `WebSearch` was not used in this builder session; the two sources above are the docs of the named proven systems (OWASP, git), read from memory of their content and not fetched. Confirm the pages before the owner relies on the wording.

## Open questions

- KNOWN-LIMITS: a root with no `.git` at all keeps the owner's mark, because nothing can be proven for it. An absorbed project is always a git work tree, so only a hand made folder reaches this case. Should a root with no `.git` be refused too? The cost: tests and the owner's scratch folders that plant `public: true` with no git would load as private; the planted tests of G-0689d would need a git folder.
- A copy of the public `units.yaml` in a project whose `origin` is ALSO a listed repo (a fork cloned with the same remote name is not listed; only the exact two urls pass) cannot be told apart. This is the intended meaning of public.
- Does a panel renewal reset the 3 free no change tries? No. They are counted from the events of the task's own log (`goalrun.py:6274`), and a renewal adds budget, not events. So the free tries are 3 and 2 per task for ever; only the counted tries are bounded by the cap. Whether a renewal also gives the counted tries again is the figure the guide asked in ask 1 and is not part of this change.
- `docs/KNOWN-LIMITS.md` is not edited here; the limit above is stated in `umwayi/publicroot.py` and in this file. The owner can ask for a row.
