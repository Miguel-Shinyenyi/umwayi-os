# Research: options before cannot (G-0716m)

## Purpose

Owner order 2026-12-27: agents weigh the available options before they report that they cannot do a step, and are not over restricted.
Pages fetched on 2026-12-27 (WebFetch). Each quote is cut to the length the fetch tool allows.

## Current state

### Fetched
- Google SRE book, Managing Incidents. https://sre.google/sre-book/managing-incidents/ . Quote: "If the load on a given member becomes excessive, that person needs to ask the planning lead for more staff." Emulated: asking is the normal path and a named lead answers it (the `NEED:` line, answered by the panel). Not emulated: the full incident role set.
- Google Cloud, temporary elevated access. https://docs.cloud.google.com/iam/docs/temporary-elevated-access . Quote: "You can use Privileged Access Manager (PAM) to manage just-in-time temporary privilege elevation for select principals". Emulated: narrow, time boxed, logged access on request (one file, read only, one run, `.umwayi/needs/` record). Not emulated: a human approver per grant (in shadow mode the panel answers; writes, secrets, owner files, push, publish and money become open questions).
- Anthropic, Building effective agents. https://www.anthropic.com/engineering/building-effective-agents . Quote: "Agents can then pause for human feedback at checkpoints or when encountering blockers." and "...stopping conditions (such as a maximum number of iterations) to maintain control." Emulated: a blocker is a defined stop with a defined asker, and the re-ask is capped at one per try.

### Unfetched (hints only, not relied on)
ReAct (arXiv 2210.03629) and Reflexion (arXiv 2303.11366), the idea of a written reasoning note before an action report (the `Tried:` line); AWS IAM Access Analyzer; Kubernetes RBAC escalation prevention.

### What was built
`umwayi/giveup.py`: the `Tried:`/`Need:` check, `NEED:` parser, the ladder (grant one file, route, open question), repeat drop, `brief_ok`. The re-ask copies `source_reask` (goalrun). Gap cause `self_limit` in `gapfeed`. Lane D route needs a named agent; the builder run names none, so a non read NEED is filed as a question today.

## Decisions log

2026-12-27: one NEED per task per try, repeats dropped; secrets, owner file writes, push, publish and money are never granted.

## Open questions

Should the CLAUDE.md of the hub carry the line "A restriction you give a helper needs an exit path; read it yourself if the helper cannot"? Recommended: yes, it covers a supervisor outside umwayi-os (source: the SRE book quote above).
