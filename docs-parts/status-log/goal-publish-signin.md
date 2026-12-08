date: 2026-12-08
pr: none
what: `goal publish` can sign in to a real GitHub push. The push names one credential helper itself, the owner's `gh` (`-c credential.helper=` clears any other, then `!GH auth git-credential` with GH an absolute path of plain characters), and only the push gets `HOME` so `gh` finds its config. umwayi never reads, copies or logs a token. Found by G-0016, the first goal in review on a real remote. Which account signs in is the owner's `gh` setting (Q-p4). Code: owner stop.
tests: `tests/test_goalpush.py` (argument list with the helper, none without gh, HOME only for the push, unsafe paths refused) and the publish, pull request and guard tests.
