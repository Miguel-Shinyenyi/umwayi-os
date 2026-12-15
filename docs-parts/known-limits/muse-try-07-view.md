section: Goal loop
title: What the tree status view does not check
number: 464

Step 19 (2026-12-15): goalview counts the leaves by state, prints the one fixed status line and the indented view lines with the state beside each node, and `umwayi tree status` prints the view lines then the status line.

- The counts cover leaves only. A parent in any state never counts, so a tree of one root with no children counts that root as its one leaf.
- The status line names the module and the leaf counts for vetted, queued, building, done and back, but never the draft count: draft is the leaves minus the rest. The draft count is still in the counts record.
- Each view line is cut at 200 characters. A node with many claimed areas can lose the later areas and their file counts off the end of its line.
- The file count of a claimed area counts only the files of the code map built in the same run. Skipped files and files added after the build are not counted, and a code map the command cannot build refuses the whole command.
- The driver line is read only. `driver_line` reads the record file and returns None when there is none; the later step that wires it into the driver decides what the driver shows then.
