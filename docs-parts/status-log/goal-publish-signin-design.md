date: 2026-12-08
pr: none
what: The goal publish note says why `goal publish` cannot sign in to a real GitHub push yet (git runs with no global config, no HOME and no prompt; the active `gh` account is not the repo owner's) and designs the fix: one fixed `gh` credential route for the push, HOME passed, no token read by umwayi. The account is the owner's choice (Q-p4). Docs only, nothing built.
tests: none new; the docs, link and status part checks.
