section: Free CLI routes
title: What the route table and the probe command do not cover
number: 511

- The table in `umwayi/routetable.py` is a claim, not a fact. None of the eleven routes is marked verified: the non-interactive flags, the limit messages, the reset rules and the data use of each CLI were written from the guide's plan and were not checked against that CLI's own `--help`. On this machine only a GitHub Copilot shim was found, and it reported that the real CLI is not installed. A probe on a real install is the check, and a wrong flag shows up there.
- A route is disabled until two things exist: a recorded probe in `.umwayi/probes.json` and the owner's line `accept NAME` in `.umwayi/routes-accepted.txt`. A probe never enables a route. Nothing in this change starts a route for real work: there is no switch, no `routes.json` and no hand-over of notes yet.
- The probe sends one fixed read-only prompt in an empty scratch folder with a 60 second limit and a 64 KiB output cap. There is no step cap flag that every CLI shares, so the time limit and the output cap are the step cap. The child gets only PATH, HOME, LANG, TERM and TMPDIR, so a key in this process does not reach it. A CLI that keeps its own key in HOME is a sign-in the owner typed, and the probe uses it as the CLI does.
- The probe stores the output's shape and length, never its text. The sign-in and terminal verdicts come from word patterns over the output, so a CLI that words its message in a way the patterns miss reads as "yes" or "no terminal" wrongly. The record is evidence for the owner's yes, not proof.
- Route data use is `unverified` for ten routes and `local` for the laptop Ollama. A route with an `unverified` data use must not touch a private root. That refusal is built with the switch in a later change.
- Ollama on Modal is in the table and is not probed. It waits for the Modal step, which waits for the owner's word to deploy.
- A route name is not an agent platform. `agents.yaml` with `platform: codex` is refused with the same line as any unknown platform, which names the four real platforms. Existing tests use `codex` as their unknown platform, so no new line was added for it.
