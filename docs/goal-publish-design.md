# Goal publish: umwayi-os pushes its own task branch and opens the pull request

## Purpose

On 2026-11-26 the owner built Project A (a public repo, `mpesa-statement-analyzer`) through `umwayi goal`. The builder's branch exists only on the owner's Mac. The owner said umwayi-os should push such a branch and open the pull request by itself, without the owner or the builder asking. Today it cannot: the supervisor never pushes. This note says what exists, gives options, and recommends one. Docs only: nothing is built.

## Current state

- **The supervisor never pushes.** `umwayi/goalrun.py` says in its first lines that it never runs `git push`, `merge`, `rebase`, `pull`, `fetch`, `reset`, `clean`, `checkout`, `switch` or `branch` (the builder's worktree and branch are made by `goalgit.py` through a fixed list of git questions). A finished task stays on a local branch `umwayi/G-T`, with a report that says what waits for the owner.
- **`umwayi pr queue` never pushes or merges** either; it lists and says what to do next.
- **A helper's `git push` is already refused:** the starter rule `cc-no-push-main` is No for a push to main, and the builder rules allow only `git status`, `git diff`, `git add`, `git commit` and the tests.
- **What the owner saw:** after a recorded build of Project A task T-01, no branch and no pull request on GitHub, and no CI, because the repo has no workflow file (a workflow is its own task).
- **What has been done by hand instead** is the builder (a Claude Code session) pushing and opening the pull request. That is the thing the owner does not want: a person or a chat in the middle.

### Sign-in for a real push (found 2026-12-08)

The first goal to reach review on a real GitHub remote (G-0016) showed that `goal publish` could not sign in. Every test used a bare repo on this computer, so nobody saw it.

- **The push had no credential.** `umwayi/goalgit.py` starts git with a clean environment: `GIT_CONFIG_GLOBAL=/dev/null`, no `HOME` and no prompt, so the owner's credential helper was never read.
- **The `gh` account matters.** `goalpr.py` starts `gh` with the owner's login. On the owner's Mac two GitHub accounts are signed in to `gh`, and the active one is not the owner of the umwayi-os repo; that account was refused a push to it on 2026-12-08.
- **Built (owner, in chat, 2026-12-08: create the credential helper):** the push gets one fixed credential route and nothing else: `-c credential.helper=` (clears any other) then `-c credential.helper=!GH auth git-credential`, where GH is the absolute path of `gh`, and the git environment gains only `HOME` (so `gh` finds its own config). umwayi still never reads, copies or logs a token: `gh` hands it to git directly. Which account `gh` uses is the owner's setting (Q-p4).

### The task's tests after main is merged (G-0087)

When `goal publish` merges main into the task branch, it runs the task's own tests on the merged tree before it pushes (`umwayi/goalpush.py`). A branch that already holds `origin/main`, or a repo with no merge tool, gets no merge and no run.

- **What runs:** each `test*.py` file under `tests/` that the approved packet lists, once, as `python3 -B -m unittest MODULE` in the task's worktree. A listed folder stands for every test file in it. A file that the conflict check already ran is not run again. Other listed files run nothing.
- **Pass, or no test file listed:** the merged tip is pushed as before.
- **Fail:** nothing is pushed, no pull request is opened or reopened, and publish exits 2. The task goes from `in review` to `failed` under the fix try mark, with one failed `fix_try` event and the merged tip as its tip. `umwayi goal fix G T --run` starts the next try. When it is the third failed try, the task goes to `needs owner` (`fix_cap`) and publish exits 3.
- **What is kept:** the `Failure:` line of the fix packet reads `Publish tests failed: tests.test_x.Class.test_y, ...`, at most 10 ids. Only ids from unittest failure headers are kept, or the module name when none is named. No other test output is stored or printed.
- **Kill switch:** looked at before and after each test file. On means no further run, no push and no change of the task.
- **Task file:** one that cannot be read, or does not fit its hash, pushes nothing. On a conflict the conflict step answers (`conflict_no_check`) and the branch does not move. After a clean merge publish says `tests_record`, and the merge stays on the local branch.

Test: `tests/test_goalpublish_tests.py`.

### Options

1. **The supervisor publishes after the guide accepts.** When a task reaches `in review` (builder done, tester passed, guide check `accept`), umwayi pushes the branch `umwayi/G-T` (never `main`) and opens a draft pull request whose text is built from the goal report and the story files (counts only, no helper output). A new rules action `goal_publish` (with `goal`, `task`, `repo`, `branch`) is asked first; no rule means Ask me first, so nothing is published until the owner writes a Yes rule for that repo. Credentials: umwayi uses the owner's own `gh` login and never reads or stores a token.
   For: it is what the owner asked for, and the gate, the logbook and the owner's rule stay in the loop. Against: it is the first time umwayi pushes, so it is an owner stop, a new rules action, a change to a guard file (the never list in `goalrun.py`) and mutation tests; a push to a public repo publishes the content, so the rule must name the repo and the check that the repo is public.
2. **An owner command.** `umwayi goal publish G T` on the owner's terminal pushes and opens the draft pull request. For: smaller; the owner types one line. Against: it is still the owner or a chat in the middle, which is what the owner said they do not want.
3. **Status quo.** The builder session pushes. Against: it is the thing to remove.

### Recommendation

Option 1, as a small chain of pull requests, each an owner stop: (a) the `goal_publish` action and its test (no push yet), (b) the push of a branch other than `main`, behind the action, (c) the draft pull request text from the report. CI for the target repo stays its own task, built through a goal like any other change.

## Decisions log

- 2026-12-08 (owner, in chat): umwayi-os publishes on its own, not by command every time. Built: `auto_publish` in `umwayi/goal.py`, called after `goal run`; the supervisor still never pushes.
- 2026-12-08 (owner, at the terminal, Q-p4): `gh auth switch --user Miguel-Shinyenyi`, so the publish of umwayi-os signs in as the repo owner's account.
- 2026-12-08 (G-0016, the first goal in review on a real remote): a real push cannot sign in under the clean git environment; the fix is designed above (Sign-in for a real push) and waits for Q-p4. G-0016 was landed by hand meanwhile.
- 2026-11-26 (owner, in chat): umwayi-os should push and open the pull request on its own. Not yet decided: which option, and the rule that allows it.
- 2026-12-08 (owner, G-0149, blocker B4): umwayi-os opens the pull request itself after goal publish, with the three part text and the built-by header and trailer; the owner keeps the merge word. Built: option 1 part (c), `umwayi/goalpr.py`, as a draft, behind the same `goal_publish` rule, only for an `origin` on GitHub, with the owner's `gh` login (Q-p2: yes, through `gh` only). Q-p3 stays: the task must be in review, so the guide has accepted it.

## Open questions

- **Q-p4.** Answered 2026-12-08: the repo owner's account, made active by the owner in `gh`. Which GitHub account does umwayi push and open pull requests as? Recommendation: the owner makes the repo owner's account the active `gh` account (`gh auth switch --user OWNER`) once, at the owner's terminal; or, per Q-g2 of the GitHub access note, a fine grained token limited to the repos that opt in. umwayi never chooses or switches the account.
- **Q-p1.** Option 1 or 2? Recommendation: option 1 with a Yes rule per repo that the owner writes by hand.
- **Q-p2.** May umwayi use the owner's `gh` login for the push? Recommendation: yes, through the `gh` command only; umwayi never reads, copies or logs a token.
- **Q-p3.** Should a task be published before the guide's check says accept? Recommendation: no, only after accept, so an unreviewed build is not public.
