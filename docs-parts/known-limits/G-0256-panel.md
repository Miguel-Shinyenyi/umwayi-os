section: The panel
title: The panel has never run a real judge, and its merge step cannot merge until the owner allows it
number: 405

- The panel is two to ten agents of at least two of the panel helpers (Claude Code, OpenCode, Copilot, Droid, Codex, Vibe, Antigravity, Cursor, Grok and the others of `panel.PANEL_PLATFORMS`). On a panel of two helpers one of the two judges is of the author's own helper: it is a different agent, but it shares that helper's blind spots, so two accepts say less than on a panel of three helpers. The vote is marked (`same_helper`); nothing else is held back for it.
- No real judge was run. The tests give made up answers. A read only judge run of Claude Code, Muse Code or OpenCode is not proven.
- The merge step (`deploy/panelstep.py merge`) was never run against GitHub. It needs 20 matching shadow rows of the class and the owner's Yes rule for `goal_merge`; neither exists.
- Only shadow mode runs by itself, for a project that names a panel, and each judged pull request costs two helper runs from the project's daily cap. Nothing draws roles or asks for a merge by itself.
- `goal approve` and `goal answer` take the panel's way on the caller's word that it is the panel plus the owner's Yes rule. The commands cannot see that two judges really voted: whoever can run them with that claim in a root whose rules say Yes can approve. The Yes rule is the control.
- A plan the panel approves gets the roles, models and task budget of the newest approved goal. A plan that needs another builder or a larger budget is approved with the wrong ones; the owner can stop the goal.
- The panel answers only `busy` and `stale`. Every other reason waits for the owner, also when both judges agree.
- A vote row is settled by reading the goal later: a plan that timed out counts as the owner's no.
- The never list is path patterns. A file that decides something and has an ordinary name is not caught by it.
- The class of a pull request is read from its paths: a change that is all docs by path counts as docs whatever it says.
- The veto is a file in the root or the kill switch. An owner who cannot reach the root in 30 minutes cannot stop a merge of a class they turned on.
- A fix try after two rejects is given the task's own fix packet. The judges' codes are in the line the step prints, not in the builder's prompt.
- The draw is not read by `goal approve`: a person types the names the draw printed.
- G-0669: the self panel holds nine names of the cap of ten (`panel.MAX_PANEL`, also the fallback of `maingoal` and `projects.py`; G-0672n, owner 2026-12-25). `u-agy`, `u-cursor` and `u-grok` sit and are skipped while out of usage or not ready; `u-hermes` has no reader row (hermes has no read only word), so it builds only. A stand-in seat is a reserve more often than a judge seat: the rotation gives two judge seats per vote.

- G-0682d (2026-12-25): a project with a `main-goal.md` and no `pr_per_goal` setting in `autonomy.yaml` now publishes one pull request per goal (an explicit `false` stays false). Unrelated goal pull requests are NOT published in parallel: the gate proves ordered merging of the tasks of one goal only. `umwayi/mainwatch.py` reads the CI of `main` once per slice (`Driver.watch_main`) and queues one gap row for the oldest red commit of a red main, after two reads; it never reverts. Research: [research-g0682d.md](research-g0682d.md). Test: `tests/test_g0682d_goalpr.py`.
