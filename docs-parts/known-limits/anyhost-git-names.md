section: Muse try 7, step Opt-9: any host
title: Outside four git helpers the goal loop still names main, origin and gh
number: 508

Found while building Opt-9 items 1 to 4. Only `umwayi/goalgit.py`, `umwayi/goalworktree.py`, `umwayi/goalpush.py` and
`umwayi/goalpr.py` build the project's own branch, remote, prefix and host names from `umwayi.json`. Every other file
in the map in `docs/any-host-map.md` still names this repository's setup.

- The branch a task file records still comes from the supervisor and the run, which still write `umwayi/` names.
- The goal branch cut and the goal worktree in `umwayi/goalcombine.py`, and the CI, conflict and loop steps that read
GitHub, still assume `origin/main` and the `umwayi/` prefix.
- The tools under `tools/` and the drivers under `deploy/` still pass `origin/main` and call `gh` directly.
- The kept branch prefix stays `umwayi/kept/`, the push refusal words stay `origin`, and the stale sentence still says
main, so a planted project sees today's words in those corners.
- A planted remote that GitHub does not serve still refuses at the rules and the URL checks, which is today's
behaviour for a non-GitHub origin.
