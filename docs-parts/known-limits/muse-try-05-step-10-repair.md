section: Goal loop
title: What the single line repair for two waiting tasks does not cover
number: 446

- The repair only trims the pass that waits on two finished tasks. That pass keeps its single line and names no queued wait there.
- The merge wait pass still names each queued task. It names the holder fix try, the owner, a busy lock, or the publish backlog once per task and state.
- A pass that cannot read its records still says only that the view cannot be read. The naming adds nothing there.
- No real helper ran for this repair. The fakes stood in for the wait.
