date: 2026-12-15
pr: none
what: Muse Code try 7, step 16: a later talk on a tree that exists changes only the nodes it names
tests: python3 -m unittest tests.test_muse_try_07_edit

New umwayi/goaledit.py changes named nodes in place: a changed leaf in draft, vetted or back goes back to draft and keeps its id while siblings stay byte equal, a queued leaf changes only with queued_ok, a building node is never pulled and the change waits in waiting for release_waiting, and done, unknown and invalid change nothing. goaltalk.run_talk grows existing=True and a named record key: on agree only named proposals change, the rest are dropped and counted, and the vetting loop is skipped so a changed leaf stays in draft. Docs part 466 and this status part added; cli map and ui rebuilt with the project commands.

It is like revising a work plan line by line: only the lines named are rewritten and marked for review, the lines being built are left alone until they land, and the untouched lines keep their ink.
