date: 2026-12-08
pr: none
what: `CHECKED_ON_MAC` is True. On a Mac with `sandbox-exec`, an agent with `confine: true` under a mode file that says `enforced` now starts under Seatbelt instead of being refused, and a token agent gets its token variable (build 4). Set after token test two PASSED on the owner's Mac, run by the owner in the owner's own terminal (2026-12-08). Planted-fault tests show a False flag and a non-Mac still refuse. This is not the real enforced run: the network stays open (limit 344), `REAL_ENFORCED_RUN_DONE` stays False. Code: owner stop.
tests: test_seatbelt, test_seatbelt_wiring and test_token_pass (flag on; a False flag and Linux refuse); test_confined_run (on a Mac a confined run starts under Seatbelt).
