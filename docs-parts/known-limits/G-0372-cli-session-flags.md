section: Modal deploy
title: The session probe gives each CLI its real session words, and reads the id of a CLI that cannot be given one (G-0372)
number: 571

- The session words were read from each CLI's own `--help` on 2026-12-20 and are in `umwayi/clisession.py`. Confirmed by the help text: copilot `--session-id`, vibe `--session-id` and `--resume`, opencode `run -s`, codex `exec resume ID`, droid `exec -s`, kimi `-S`, agy `--conversation`. No run has used them on Modal.
- Not confirmed, and stated here instead of guessed: that opencode accepts a UUID as a session id, where codex, droid and amp print the id of a new session (the probe looks for a JSON value named session_id, thread_id or conversation_id, a line `session id: UUID`, and for amp the `T-` id in the thread URL), and that `amp threads continue ID -x` takes a prompt. Kimi and Agy print no id the probe searches for, so their sessions are never resumed: the line says `session id not readable from its output`. Kiro is not a helper of the container. Cursor and Grok are not installed where the help was read and stay in the no-flag line.
- An id read from an output is kept only when the whole value is a UUID (amp: `T-` and a UUID). A stored id that is not one is ignored.
- On Modal only Claude's history folder is kept in the snapshot (Q-1016), so a CLI that keeps its sessions in its own folder may not find its session in the next slice. A resume that does not answer is created again and the line says `resume failed, created again`. A session word the CLI refuses is probed in a fresh turn, so a wrong flag never takes a working helper out of the shuffle.
- A turn whose output is JSON is accepted when the word `ready` is anywhere in it, a weaker test than the line alone that the plain turns need.
- Every probe and orientation turn uses the owner's subscription requests, which the budget governor does not count.
