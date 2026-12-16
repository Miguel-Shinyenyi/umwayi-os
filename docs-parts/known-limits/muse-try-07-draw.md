section: Goal loop
title: What drawing the queue from the vetted leaves does not cover
number: 473

Step 17 (2026-12-16): goaldraw draws the next queue rows from the vetted leaves of the current module in forecast order, and reads the node area and checks a plan must keep.

- Only vetted leaves of the named module are drawn. Draft, back, queued, building and done leaves are never rows, and neither is any node with children; a tree of another module draws nothing, since the whole tree is that module work.
- The forecast order decides. A plan order dict reads wave by wave and a forecast dict reads in id number order; rows skip the ids already queued and stop at the limit, while every vetted leaf in that order whose depends are not all done is held back with the word depends.
- The row carries the node id. The row holds id, title, a one line text of at most 200 characters with no queue separator, and node; queue_line renders the queue text with the fixed tail [node NODE-ID] and node_of reads it back, with None when a row drawn by hand carries no tail.
- The node area limits the plan files. plan_limits returns copies of the node area and checks; refuse_plan names the first file outside every area path with a fixed line, using the same inside rule the code map slices match areas with, and refuses a plan that drops a node check with a second fixed line.
- The parser wiring is left to the owner. The committed purity test pins the plan parser imports to five standard modules, so the parser cannot use refuse_plan without breaking that older test; the exact change sits in the step report, and the two refusal shapes are pinned by tests for it.
