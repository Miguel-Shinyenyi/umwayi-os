# The Seatbelt check on a Mac

## Purpose

This page is what the owner (or Claude Code, with the owner's permission) runs on a Mac to see whether the Seatbelt confinement of `umwayi/seatbelt.py` works there. Nothing here starts a helper through Seatbelt, reads a key or signs in. `sandbox-exec`, which does the confining, is marked deprecated by Apple and Apple does not document its profile language, so a macOS update can change what these steps show.

## Current state

`umwayi/seatbelt.py` is built and, since 2026-12-08, allowed: `CHECKED_ON_MAC` is True (the decisions log below says why) and `agents.py` asks `start_allowed` first and builds a Seatbelt start only when it says yes (G-0050), so a run with `confine: true` under `enforced` on a Mac starts under Seatbelt. The self test and the `run` command are for this check. No real enforced run is recorded yet (`REAL_ENFORCED_RUN_DONE` is False): cooperative today, nothing here is called enforced.

The steps, from a fresh checkout of main (`git pull` in the umwayi-os folder):
1. `python3 -m umwayi.seatbelt selftest`. Expect, in the `with_network` and `no_network` blocks: `write_inside: ok`, `write_outside: refused`, `read_unlisted: refused`; and `network: refused` in the `no_network` block (`error 61` or `ok` in the `with_network` block, which only says nobody listens on that port).
2. `python3 -m unittest tests.test_seatbelt -v`. Expect every test to pass, including `RealMacTests`.
3. In a scratch folder with a throwaway git repo (never your own repo), run the claude version command under the profile. Add the folder of the claude install to the read list (`python3 -c "import os,shutil;print(os.path.dirname(os.path.realpath(shutil.which('claude'))))"`):
   `python3 /PATH/TO/umwayi-os/umwayi/seatbelt.py run --read /usr --read /bin --read /System --read /Library --read /private/etc --read /dev --read /opt --read "$HOME/.claude" --read CLAUDE_INSTALL_FOLDER --write "$PWD" --i-am-testing -- "$(which claude)" --version`. Expect a version line. Do not start a Claude Code session, do not touch the Keychain, and do not paste any token, key or sign-in.

Sign-in under Seatbelt (G-0059, not built yet): the design is in [the sign-in note](seatbelt-signin-design.md). When it is built, you create the token yourself, with `claude setup-token` in your own terminal, and set `CLAUDE_CODE_OAUTH_TOKEN` in the shell you run the check from. Never paste it anywhere; nobody asks for the value.

What to send back: the exact output lines of steps 1 and 2 (shorten any path that holds a user name), pass or fail for each expectation, the macOS version (`sw_vers -productVersion`), and whether step 3 needed any read path beyond the list above.

## Decisions log

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-11-23 | `run` refuses while `CHECKED_ON_MAC` is False; `--i-am-testing` is the owner's typed switch | Fixes item F3a: a hand test must be a deliberate act, not the default. |
| 2026-11-25 | `agents.py` builds a Seatbelt start through `seatbelt.confined_argv`, and only when `start_allowed` says yes; the constant stays False | G-0050: Seatbelt behind a refusal that fails closed. What is left for the owner on the Mac is a real Claude Code session, not `--version`. |
| 2026-11-23 | One check on the owner's Mac (macOS 27.0.1, Python 3.13): steps 1 to 3 passed, step 3 needed the folder of the claude install in the read list | Item S1 of the fixes file, in the Round 6 feedback. |
| 2026-12-08 | The profile lets every process open `/dev/null`, `/dev/zero` and `/dev/tty`, and lets the Xcode git shim write its `xcrun_db` cache in the user's own temp folder; a confined start sets `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`. | The first enforced run: the builder's git could not start under the profile. A worktree's git folder is still inside the root, which a confined helper may not read; that is the next decision (Q-r4 of the run note). |
| 2026-12-08 | `CHECKED_ON_MAC = True`. Token test two PASSED on the owner's Mac, run by the owner in the owner's own terminal: under the profile umwayi builds (`confine.run_paths`, `seatbelt.argv`, with `CLAUDE_CODE_TMPDIR`), the owner's token from the owner's Keychain signed Claude Code in (`oauth_token`, umwayi's login check ok, plan word `owner token`) and `claude -p` answered; the control without the token was refused | Open question 1 answered: a real Claude Code session under the profile was tried by the owner. This turns on Seatbelt starts on a Mac for agents with `confine: true` under `enforced`. It is not the real enforced run: `REAL_ENFORCED_RUN_DONE` stays False until one is recorded and the owner signs it off. |

## Open questions

2. Does a real session need `mach-lookup` and the Keychain? Not checked. Recommendation: the owner tries one session in a scratch folder and sends back the first refusal line.
