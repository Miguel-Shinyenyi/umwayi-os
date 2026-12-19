section: Goal runs on Modal (G-0361)
title: a refused agent gate names the failed check in one Gate line, and the exit and the cause stay the same
number: 563

These are facts of the code of this change. No real helper ran with it.

- The start of a goal step that is refused with `agent_cannot_be_gated` now prints one line first: `Gate: agent NAME refused at check "CHECK": DETAIL`. CHECK and DETAIL are the first failed line of `umwayi agent check NAME`.
- The detail is the first line of the check text, passed through the feedback filter (secrets, emails and home paths replaced) and cut at 200 characters. A check that carries a long or private value shows a shortened, scrubbed text.
- A gate that cannot run at all (an agents file that cannot be read, a name that is not in it) prints `Gate: ... could not be checked: REASON` or `Gate: agent NAME is not in agents.yaml ...`.
- A result with no failed line gives the code and says to run `umwayi agent check NAME`.
- The exit code, the cause word and the records are unchanged. Only the printed text is new.
