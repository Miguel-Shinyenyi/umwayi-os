section: The panel
title: The panel has never run a real judge, and its merge step cannot merge until the owner allows it
number: 405

- No real judge was run. The tests give made up answers. A read only judge run of Claude Code, Muse Code or OpenCode is not proven.
- The merge step (`deploy/panelstep.py merge`) was never run against GitHub. It needs 20 matching shadow rows of the class and the owner's Yes rule for `goal_merge`; neither exists.
- Only shadow mode runs by itself, for a project that names a panel, and each judged pull request costs two helper runs from the project's daily cap. Nothing draws roles or asks for a merge by itself.
- The judges' votes on a plan and on an answer only print the command: `goal approve` and `goal answer` still need a person at a terminal.
- The never list is path patterns. A file that decides something and has an ordinary name is not caught by it.
- The class of a pull request is read from its paths: a change that is all docs by path counts as docs whatever it says.
- The veto is a file in the root or the kill switch. An owner who cannot reach the root in 30 minutes cannot stop a merge of a class they turned on.
- A fix try after two rejects is given the task's own fix packet. The judges' codes are in the line the step prints, not in the builder's prompt.
- The draw is not read by `goal approve`: a person types the names the draw printed.
