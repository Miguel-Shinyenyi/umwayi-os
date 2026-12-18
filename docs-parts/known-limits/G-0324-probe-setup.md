section: Helpers
title: The probe fixes are tested against fakes only, and Vibe's app server permission is unexplained (G-0324)
number: 533

The probe user now has a real home, its scratch folder is mode 0711, the image has `libsecret-1-0`, Kimi runs with `-p` and Amp takes the model with `--model`. None of it ran on Modal. The owner's next probe is the only proof.

- Vibe failed with `failed to spawn /usr/local/bin/vibe-app-server: Permission denied`. The closed scratch folder is the likely cause, but it is a guess. The image installs Vibe with `pip`, and no test here can read the file modes of the built image.
- The flags were checked against the local `--help` text of Kimi 2.10.1 and Amp 0.0.1797508834-gd564a8, the versions the image pins. Copilot, Vibe, Droid and Antigravity (local 1.5.32, image 1.6.0) matched their routes by the same read; the run on Modal still decides.
- The probe user's home is emptied after the run, including the state a CLI wrote there. A probe runs in a fresh container, so nothing is kept either way.
- `libsecret-1-0` lets Amp, Droid and Vibe load their keyring module. There is no keyring service in the container, so each falls back to a file. Whether each does is unverified.
- Who can run in the container during a probe (G-0327). The code starts the Modal function as root and runs each CLI as the probe user through `runuser`, and nothing else. What I verified: `deploy/container.py` has no other process start in `probe_routes`. What I could not verify: the processes of Modal's own runtime in the container, which this repo does not start and cannot list from here.
- Mode 0711 on the scratch folder lets any user that knows a name inside it enter the folder, and does not let anyone list it. The login folders themselves stay mode 0700 and their files 0600 (`deploy/logins.py`), so another user cannot walk into them.
- The probe home is emptied only when it is the folder `/home/umwayi-probe`, is not a symlink and is not the home of another user in the passwd database; otherwise nothing is deleted (`_empty_folder`, G-0327).
- This part may need a new number when the open pull requests merge: the numbers must have no gap.
