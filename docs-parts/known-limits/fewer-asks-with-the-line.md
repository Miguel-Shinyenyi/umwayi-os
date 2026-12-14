section: The panel
title: What fewer asks and the line in the notice do not cover
number: 434

- A notice is one way: the owner pastes the line in a terminal in the root. Nothing can be answered from the phone, on purpose: who knows the topic could then approve and answer.
- The line is the short form. A notice may hold no slash, so it has no `cd` and no path, and it works only where `umwayi` runs as a command or the owner adds `python3 -m` before it.
- A notice holds 300 characters. With many tasks or plans waiting, only the first lines fit; the rest are in the log.
- The approve line has NAME twice: the owner still chooses the builder and the tester.
- The panel answers a `leftover` wait only once for a task, only with nothing but the task's own branch in the way, and only with the owner's Yes rule for `panel_answer` and two judges that agree. Every other reason is as before.
- A conflict row is closed when a guide next starts, not at the moment its pull request merges. Until then it is still listed.
- Decision rows of other kinds (a platform that asks first, a start that failed for a cause that does not pass) are not closed by this.
- A job of the CI that was cut off (cancelled or timed out) is rerun once. Cut off again, or a job outside the test shards that failed, is still for the owner. A whole run that GitHub marks cancelled is not looked at.
- The stand-in of a silent judge is of the same helper. When that helper is down (not signed in, out of budget), the stand-in is silent too and the head waits a day, as before. Asking it costs one more run of the judge that did answer.
- What umwayi reads in the tree for a plan's judges is evidence, not a gate: no plan is refused by code for its files. Measured on sixteen real plans, the line about a name defined elsewhere came up for three of five tasks known to list the wrong files and for six sound ones, so a judge has to weigh it. It reads Python names only (a function, a class, a constant in capitals), outside tests; a task about a doc, a json file or a shell script gets no such line, and neither does a plan whose words name no function. The owner's own approval of a plan does not show these lines yet.
- `docs/goals.md` has room for about 19 more lines after the move of one section. It fills again; nothing moves a section out by itself.
- None of this ran with a real helper, a real ntfy server or the real GitHub.
