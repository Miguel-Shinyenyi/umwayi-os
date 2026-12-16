section: Goal loop
title: What the --tree flag of the talk command does not cover
number: 485

- The flag only routes. With `--tree` the command runs the goal tree talk about the owner idea; without it the plain talk about main-goal.md runs unchanged. The flag carries no other meaning and changes no default.
- One extra word only. `--tree` is the only word allowed after `--panel A,B,C`; any other extra word, or `--tree` twice, is the usage error (exit 64) and starts nothing.
- The tree talk still needs a terminal. With no terminal the command refuses before reading the draft and starts no helper; the owner agree is never a file or a helper.
- No tree names the grow command. The refusal is one line and carries the fixed text `python3 -m deploy.maingoal grow --guide NAME --judges A,B`.
- The idea rides whole. The draft is read under the 60,000 character bound of the main goal file and the prompt carries the idea uncut, so an idea of 8,000 characters is never cut or refused.
