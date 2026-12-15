date: 2026-12-15
pr: none
what: Muse Code try 7, step 19: the tree status view, leaf counts and the status line
tests: python3 -m unittest tests.test_muse_try_07_view

New umwayi/goalview.py counts the leaves by state, prints the one fixed status line with the module and the leaf counts, and prints the indented view lines with the state beside each node plus each claimed area with its file count from the code map. New read only `umwayi tree status` prints the view lines then the status line, or No tree yet with none. driver_line reads the record file for the later driver step. Docs part 464 and this status part added; cli map and ui rebuilt with the project commands.

It is like putting the shop work list on the wall with a tick per aisle and a total at the bottom.
