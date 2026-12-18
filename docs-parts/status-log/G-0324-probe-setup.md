date: 2026-12-18
pr: none
what: the probe user has a real home and a reachable scratch folder, the image has libsecret, kimi and amp get the flags their CLIs have, and a failed route prints why
tests: python3 -m unittest tests.test_g0324_probe_setup tests.test_g0315_probe_routes tests.test_g0304_routes tests.test_g0304_switch

The first probe on Modal that printed the reason for each failure showed that all six route CLIs died within two seconds, and that the causes were in our setup, not in the sign ins. Copilot and Antigravity could not make a folder in the probe user's home, because the user was made with no home. Droid could not reach its folder, because the scratch folder around it was closed to everyone but root. Amp and Droid could not load a native keyring module, because the image had no libsecret. Kimi and Amp were given flags their CLIs do not have: Kimi has no print flag, and the short model flag of Amp means its mode. This change fixes each of those, and a failed route now prints each try and one masked line of what the CLI said.

Think of a new tenant who is given a key to a room inside a locked corridor, in a building with no mailbox. The key works, and the tenant still cannot reach the door or receive anything. The fix gives the tenant a mailbox and opens the corridor to walking, not to looking inside.

This is UNVERIFIED on Modal. Nothing here proves a CLI answers until the owner runs the probe again. Vibe failed with a permission error on its app server. The most likely cause is the closed scratch folder, because a program that cannot enter its working folder reports permission denied when it starts a child. I did not change how Vibe is installed, because `tests/test_g0304_logins.py` pins every install line of the image and I do not edit that guard. If Vibe still fails after the run, its install modes are the next thing to read. The tests ran against fakes: the probe tests check the commands, the modes and the printed lines, and no CLI ran.
